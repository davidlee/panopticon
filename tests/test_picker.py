"""Run the console entry points with a framed Firefox stand-in."""

import json
import select
import subprocess
import sys
import time

from panopticon.firefox_host import protocol


def test_picker(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.delenv("PANOPTICON_TABS", raising=False)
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
        token = tabs[0]["id"]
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
        host.stdin.close()
        host.wait(timeout=3)
    assert cli("focus-tab", token).wait(timeout=3) != 0
    assert all(
        b"distinctive-picker-title" not in p.read_bytes()
        for p in tmp_path.rglob("*")
        if p.is_file()
    )
