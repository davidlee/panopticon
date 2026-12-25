"""Run the console entry points with a framed Firefox stand-in."""

import json
import os
import select
import socketserver
import subprocess
import sys
import threading
import time

from panopticon.firefox_host import handshake, protocol


def orrery(path, windows, calls):
    """A stand-in for orrery's socket: serves WINDOWS and records each call."""

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            request = json.loads(self.rfile.readline())
            calls.append(request)
            reply = windows if request["cmd"] == "windows" else True
            self.wfile.write(json.dumps(dict(ok=reply)).encode() + b"\n")

    server = socketserver.UnixStreamServer(str(path), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_picker(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.delenv("PANOPTICON_TABS", raising=False)
    monkeypatch.setenv("ORRERY_SOCKET", str(tmp_path / "orrery.sock"))
    marked = dict(id="w", pid=os.getpid(), title="[ff:42] page", attributes={})
    written = []
    desktop = orrery(tmp_path / "orrery.sock", [marked], written)
    host = subprocess.Popen(
        [sys.executable, "-m", "panopticon.firefox_host", "--root", str(tmp_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )

    def cli(*args):
        return subprocess.Popen(
            [sys.executable, "-m", "panopticon.firefox_host.picker", *args, "--json"],
            stdout=subprocess.PIPE,
        )

    def exchange(data, *args):
        proc = cli(*args)

        assert select.select([host.stdout], [], [], 3)[0]
        msg = protocol.read_message(host.stdout)
        assert msg["op"] == args[0]
        if args[0] == "history-search":
            assert msg["text"] == "wayland protocol"
            assert msg["startTime"] == 0 and msg["maxResults"] == 1
        if args[0] == "history-select":
            assert msg["newWindow"] and msg["token"] == "history"
        if args[0] == "focus-tab":
            assert msg["token"] == "token"
        protocol.write_message(host.stdin, dict(type="picker-result", request="late", ok=False))
        protocol.write_message(
            host.stdin,
            dict(type="picker-result", request=msg["request"], ok=data is not None, data=data),
        )
        output = proc.communicate(timeout=4)[0]
        if data is None:
            assert proc.returncode and not output
            return
        assert proc.returncode == 0
        return json.loads(output)

    try:
        protocol.write_message(host.stdin, {"type": "picker-ready"})

        for _ in range(100):
            if list(tmp_path.glob("panopticon-tabs/*")):
                break
            time.sleep(0.01)
        row = dict(
            id="token",
            title="distinctive-picker-title",
            active=False,
            window_id=42,
            window_handle="owner",
            url="https://example.org/a?secret=1#x",
        )
        tabs = exchange([row, dict(row, url="file:///hidden")], "tabs")
        assert len(tabs) == 1 and tabs[0]["url"] == "https://example.org/a"
        assert written[1:] == [
            dict(cmd="set-window-attributes", args=["@w", json.dumps({handshake.KEY: "owner"})])
        ]
        token = tabs[0]["id"]
        marked.update(id="v", title="[ff:43] new window")
        opened = dict(window_id=43, window_handle="opened")
        protocol.write_message(host.stdin, dict(type="picker-windows", windows=[opened]))
        for _ in range(300):
            if len(written) > 3:
                break
            time.sleep(0.01)
        assert written[3:] == [
            dict(cmd="set-window-attributes", args=["@v", json.dumps({handshake.KEY: "opened"})])
        ]
        result = dict(selected=True, window_id=42, marker=None, foxmacs_tagged=True)
        assert exchange(result, "focus-tab", token) == result
        exchange(None, "focus-tab", token)
        hits = exchange(
            [dict(row, id="older", lastVisitTime=1), dict(row, id="history", lastVisitTime=2)],
            "history-search", "wayland protocol", "--max-results", "1",
        )
        assert len(hits) == 1 and hits[0]["url"] == tabs[0]["url"]
        assert hits[0]["id"] == token.split(".")[0] + ".history"
        assert exchange(result, "history-select", hits[0]["id"], "--new-window") == result
        assert cli("history-search", "--start-time", "-1").wait(timeout=3) != 0
        assert cli("history-search", "--max-results", "0").wait(timeout=3) != 0
    finally:
        desktop.shutdown()
        host.stdin.close()
        host.wait(timeout=3)
    assert cli("focus-tab", token).wait(timeout=3) != 0
    assert all(
        b"distinctive-picker-title" not in p.read_bytes()
        for p in tmp_path.rglob("*")
        if p.is_file()
    )
