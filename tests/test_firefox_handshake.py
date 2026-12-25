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


def test_handles_ignore_rows_that_are_not_a_window_and_a_handle():
    rows = [dict(window_id="7", window_handle="h"), dict(window_id=7, window_handle=7), "row", None]
    assert handshake.handles(rows) == {}
    assert handshake.handles(None) == {}


def desktop(tmp_path, monkeypatch, *listings):
    """Serve each of LISTINGS to one `windows` query, the last one from then on.

    Returns a function that runs a coroutine beside the server, then gives the
    attribute writes it received.
    """
    monkeypatch.setenv("ORRERY_SOCKET", str(tmp_path / "orrery.sock"))
    queue, writes = list(listings), []

    async def handle(reader, writer):
        request = json.loads(await reader.readline())
        reply = True
        if request["cmd"] == "windows":
            reply = queue.pop(0) if len(queue) > 1 else queue[0]
        else:
            writes.append(request)
        writer.write(json.dumps(dict(ok=reply)).encode() + b"\n")
        await writer.drain()
        writer.close()

    async def beside(coroutine):
        async with await asyncio.start_unix_server(handle, path=tmp_path / "orrery.sock"):
            await coroutine
        return writes

    return lambda coroutine: asyncio.run(beside(coroutine))


SELECTION = dict(window_id=7, window_handle="h7")
WRITE = dict(cmd="set-window-attributes", args=["@a", json.dumps({handshake.KEY: "h7"})])


def test_link_writes_the_attribute_by_window_id(tmp_path, monkeypatch):
    run = desktop(tmp_path, monkeypatch, [window("a", "[ff:7] Page")])
    assert run(handshake.link(SELECTION, PID)) == [WRITE]


def test_a_window_that_holds_its_handle_is_not_written_again(tmp_path, monkeypatch):
    held = [window("a", "[ff:7] Page", **{handshake.KEY: "h7"})]
    assert desktop(tmp_path, monkeypatch, held)(handshake.link(SELECTION, PID)) == []
    stale = [window("a", "[ff:7] Page", **{handshake.KEY: "old"})]
    assert desktop(tmp_path, monkeypatch, stale)(handshake.link(SELECTION, PID)) == [WRITE]


def test_link_waits_for_a_marker_that_orrery_has_yet_to_see(tmp_path, monkeypatch):
    run = desktop(tmp_path, monkeypatch, [window("a", "Page")], [window("a", "[ff:7] Page")])
    assert run(handshake.link(SELECTION, PID, attempts=3, pause=0)) == [WRITE]


def test_link_gives_up_on_a_marker_that_never_comes(tmp_path, monkeypatch):
    run = desktop(tmp_path, monkeypatch, [window("a", "Page")])
    assert run(handshake.link(SELECTION, PID, attempts=3, pause=0)) == []


def test_link_is_silent_without_orrery(tmp_path, monkeypatch):
    monkeypatch.setenv("ORRERY_SOCKET", str(tmp_path / "absent.sock"))
    asyncio.run(handshake.link(dict(window_id=7, window_handle="h7"), PID))
    monkeypatch.delenv("ORRERY_SOCKET")
    asyncio.run(handshake.link(dict(window_id=7, window_handle="h7"), PID))
