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
    finally:
        host.stdin.close()
        host.wait(timeout=3)
    assert cli("focus-tab", token).wait(timeout=3) != 0
    assert all(
        b"distinctive-picker-title" not in p.read_bytes()
        for p in tmp_path.rglob("*")
        if p.is_file()
    )
