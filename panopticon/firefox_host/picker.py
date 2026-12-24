"""Opt-in live tab bridge. Only the native host reads Firefox stdin."""

import argparse
import asyncio
import json
import os
import secrets
import stat
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

from . import protocol
from .validate import redact_url


def directory():
    root = Path(os.environ["XDG_RUNTIME_DIR"])
    path = root / "panopticon-tabs"
    for item in (root, path):
        if item == path:
            item.mkdir(mode=0o700, exist_ok=True)
        info = item.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError("unsafe runtime directory")
    return path


class Bridge:
    def __init__(self, output):
        self.output = output
        self.lock = threading.Lock()
        self.loop = None
        self.pending = {}
        self.ready = threading.Event()

    def receive(self, msg):
        if msg.get("type") == "picker-ready" and self.loop is None:
            self.path = directory() / secrets.token_hex(16)
            self.loop = asyncio.new_event_loop()
            self.worker = threading.Thread(target=self.serve, daemon=True)
            self.worker.start()
            self.ready.wait(timeout=1)
        elif self.loop and not self.loop.is_closed() and isinstance(msg.get("request"), str):
            self.loop.call_soon_threadsafe(self.resolve, msg)

    def resolve(self, msg):
        future = self.pending.get(msg["request"])
        if future and not future.done():
            future.set_result(msg)

    def close(self):
        if self.loop and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.worker.join(timeout=1)

    def serve(self):
        try:
            server = self.loop.run_until_complete(
                asyncio.start_unix_server(self.handle, path=self.path, backlog=4)
            )
            self.path.chmod(0o600)
        except OSError:
            self.loop.close()
            self.ready.set()
            return
        self.ready.set()
        try:
            self.loop.run_forever()
        finally:
            server.close()
            tasks = asyncio.all_tasks(self.loop)
            for task in tasks:
                task.cancel()
            if tasks:
                self.loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
            self.loop.close()
            self.path.unlink(missing_ok=True)

    async def handle(self, reader, writer):
        request_id = secrets.token_hex(16)
        try:
            async with asyncio.timeout(1.8):
                if len(self.pending) >= 4:
                    return
                req = json.loads(await reader.readline())
                op = req["op"]
                token = req["token"]
                if op not in ("tabs", "focus-tab") or not isinstance(token, str) or len(token) > 64:
                    return
                if len(self.pending) >= 4:
                    return
                future = self.loop.create_future()
                self.pending[request_id] = future
                payload = dict(type="picker", request=request_id, op=op, token=token)
                with self.lock:
                    protocol.write_message(self.output, payload)
                result = await future
                writer.write(json.dumps(result, ensure_ascii=False).encode())
                await writer.drain()
        except (ValueError, KeyError, TypeError, OSError):
            pass
        finally:
            self.pending.pop(request_id, None)
            writer.close()


async def request(path, op, token):
    reader, writer = await asyncio.open_unix_connection(path)
    try:
        writer.write(json.dumps(dict(op=op, token=token)).encode() + b"\n")
        await writer.drain()
        data = bytearray()
        while chunk := await reader.read(65536):
            data.extend(chunk)
            if len(data) > protocol.MAX_MESSAGE_BYTES:
                raise ValueError
        result = json.loads(data)
        if result["ok"] is not True:
            raise ValueError
        return result["data"]
    finally:
        writer.close()


async def run(args):
    async with asyncio.timeout(2):
        return await dispatch(args)


async def dispatch(args):
    folder = directory()
    if args.command == "focus-tab":
        session, token = args.id.split(".")
        if len(session) != 32 or any(c not in "0123456789abcdef" for c in session):
            raise ValueError
        result = await request(folder / session, args.command, token)
        if result["selected"] is not True:
            raise ValueError
        return result

    paths = list(folder.iterdir())
    if not paths:
        raise ValueError
    rows = []
    total = 0
    for path in paths:
        try:
            tabs = await request(path, "tabs", "")
        except ConnectionRefusedError:
            continue
        total += len(json.dumps(tabs).encode())
        if total > 4 << 20:
            raise ValueError
        for tab in tabs:
            url = redact_url(tab["url"], record_file_urls=False)
            if (
                url
                and urlsplit(url).scheme in ("https", "http")
                and "@" not in urlsplit(url).netloc
            ):
                rows.append(
                    dict(
                        id=path.name + "." + tab["id"],
                        title=tab["title"],
                        url=url,
                        active=tab["active"],
                        window_id=tab["window_id"],
                        window_handle=tab["window_handle"],
                    )
                )
    if not total:
        raise ValueError
    return rows


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("tabs").add_argument("--json", action="store_true", required=True)
    focus = commands.add_parser("focus-tab")
    focus.add_argument("id")
    focus.add_argument("--json", action="store_true", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(asyncio.run(run(args)), ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, TimeoutError):
        print("Firefox picker unavailable or target stale", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
