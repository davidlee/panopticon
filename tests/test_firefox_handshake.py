"""The host names Firefox's windows in orrery by an attribute (orrery DEC-497)."""

import asyncio
import json

from panopticon.firefox_host import handshake

PID = 4242


def window(id, title, pid=PID, **attributes):
    return dict(id=id, title=title, pid=pid, attributes=attributes)


def test_handles_come_from_tab_rows_and_from_a_selection():
    row = dict(id="t", window_id=7, window_handle="h7")
    assert handshake.handles([row, dict(row, id="u")]) == {7: "h7"}
    assert handshake.handles(dict(selected=True, window_id=9, window_handle="h9")) == {9: "h9"}
    assert handshake.handles([dict(id="history", url="https://example.org/")]) == {}


def test_a_marked_window_of_this_browser_is_linked():
    windows = [window("a", "[ff:7] Page"), window("b", "[ff:70] Other")]
    assert handshake.links(windows, PID, {7: "h7"}) == {"a": "h7"}


def test_another_browser_with_the_same_marker_is_not_linked():
    windows = [window("a", "[ff:7] Page", pid=1), window("b", "[ff:7] Page")]
    assert handshake.links(windows, PID, {7: "h7"}) == {"b": "h7"}


def test_an_ambiguous_or_missing_marker_links_nothing():
    twice = [window("a", "[ff:7] Page"), window("b", "[ff:7] a page's own title")]
    assert handshake.links(twice, PID, {7: "h7"}) == {}
    assert handshake.links([window("a", "Page [ff:7] ")], PID, {7: "h7"}) == {}


def test_a_window_that_holds_its_handle_is_not_written_again():
    held = [window("a", "[ff:7] Page", **{handshake.KEY: "h7"})]
    assert handshake.links(held, PID, {7: "h7"}) == {}
    assert handshake.links(held, PID, {7: "new"}) == {"a": "new"}


def serve(tmp_path, windows, calls):
    async def handle(reader, writer):
        request = json.loads(await reader.readline())
        calls.append(request)
        reply = windows if request["cmd"] == "windows" else True
        writer.write(json.dumps(dict(ok=reply)).encode() + b"\n")
        await writer.drain()
        writer.close()

    return asyncio.start_unix_server(handle, path=tmp_path / "orrery.sock")


def test_link_writes_the_attribute_by_window_id(tmp_path, monkeypatch):
    monkeypatch.setenv("ORRERY_SOCKET", str(tmp_path / "orrery.sock"))
    calls = []

    async def run():
        async with await serve(tmp_path, [window("a", "[ff:7] Page")], calls):
            await handshake.link(dict(window_id=7, window_handle="h7"), PID)

    asyncio.run(run())
    assert calls[1:] == [
        dict(cmd="set-window-attributes", args=["@a", json.dumps({handshake.KEY: "h7"})])
    ]


def test_link_is_silent_without_orrery(tmp_path, monkeypatch):
    monkeypatch.setenv("ORRERY_SOCKET", str(tmp_path / "absent.sock"))
    asyncio.run(handshake.link(dict(window_id=7, window_handle="h7"), PID))
    monkeypatch.delenv("ORRERY_SOCKET")
    asyncio.run(handshake.link(dict(window_id=7, window_handle="h7"), PID))
