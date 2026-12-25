"""Live tab bridge. Only the native host reads Firefox stdin."""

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

from . import handshake, protocol
from .validate import redact_url


def search_options(text, start, limit):
    if not isinstance(text, str) or len(text) > 4096:
        raise ValueError
    if type(start) is not int or not 0 <= start <= 8640000000000000:
        raise ValueError
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError
    return dict(text=text, startTime=start, maxResults=limit)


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
        elif self.loop is None or self.loop.is_closed():
            return
        elif msg.get("type") == "picker-windows":
            # The extension has just marked these windows: wait for orrery to see it.
            naming = handshake.link(msg.get("windows"), os.getppid(), attempts=10)
            asyncio.run_coroutine_threadsafe(naming, self.loop)
        elif isinstance(msg.get("request"), str):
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
                if not isinstance(token, str) or len(token) > 64:
                    return
                if len(self.pending) >= 4:
                    return
                options = {}
                if op == "history-search":
                    options = search_options(req["text"], req["startTime"], req["maxResults"])
                elif op == "history-select":
                    if type(req["newWindow"]) is not bool:
                        return
                    options = dict(newWindow=req["newWindow"])
                elif op not in ("tabs", "focus-tab"):
                    return
                future = self.loop.create_future()
                self.pending[request_id] = future
                payload = dict(type="picker", request=request_id, op=op, token=token, **options)
                with self.lock:
                    protocol.write_message(self.output, payload)
                result = await future
                if result.get("ok") is True:
                    await handshake.link(result.get("data"), os.getppid())
                writer.write(json.dumps(result, ensure_ascii=False).encode())
                await writer.drain()
        except (ValueError, KeyError, TypeError, OSError):
            pass
        finally:
            self.pending.pop(request_id, None)
            writer.close()


async def request(path, op, token, **options):
    reader, writer = await asyncio.open_unix_connection(path)
    try:
        writer.write(json.dumps(dict(op=op, token=token, **options)).encode() + b"\n")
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
    if args.command in ("focus-tab", "history-select"):
        session, token = args.id.split(".")
        if len(session) != 32 or any(c not in "0123456789abcdef" for c in session):
            raise ValueError
        options = {}
        if args.command == "history-select":
            options = dict(newWindow=args.new_window)
        result = await request(folder / session, args.command, token, **options)
        if result["selected"] is not True:
            raise ValueError
        return result

    history = args.command == "history-search"
    options = search_options(args.text, args.start_time, args.max_results) if history else {}
    paths = list(folder.iterdir())
    if not paths:
        raise ValueError
    rows = []
    total = 0
    for path in paths:
        try:
            tabs = await request(path, args.command, "", **options)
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
                if history:
                    rows.append(
                        dict(
                            id=path.name + "." + tab["id"],
                            title=tab["title"],
                            url=url,
                            **{
                                key: tab[key]
                                for key in ("lastVisitTime", "visitCount", "typedCount")
                                if key in tab
                            },
                        )
                    )
                    continue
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
    if history:
        rows.sort(key=lambda row: row.get("lastVisitTime", 0), reverse=True)
        return rows[: args.max_results]
    return rows


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("tabs").add_argument("--json", action="store_true", required=True)
    focus = commands.add_parser("focus-tab")
    focus.add_argument("id")
    focus.add_argument("--json", action="store_true", required=True)
    search = commands.add_parser("history-search")
    search.add_argument("text", nargs="?", default="")
    search.add_argument("--start-time", type=int, default=0)
    search.add_argument("--max-results", type=int, default=200)
    search.add_argument("--json", action="store_true", required=True)
    selection = commands.add_parser("history-select")
    selection.add_argument("id")
    selection.add_argument("--new-window", action="store_true")
    selection.add_argument("--json", action="store_true", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(asyncio.run(run(args)), ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, TimeoutError):
        print("Firefox picker unavailable or target stale", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
