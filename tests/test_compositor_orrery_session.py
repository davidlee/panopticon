"""OrrerySession: snapshot first, then one neutral observation per change (IMP-007)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from panopticon.compositor.model import DesktopObservation, DesktopState
from panopticon.compositor.orrery.session import OrreryClient, OrrerySession
from panopticon.schema import make_event
from panopticon.segmentizer.derive import derive_segments
from tests.orrery_wire import (
    context_renamed,
    ctx,
    focus,
    snapshot,
    stopping,
    win,
    window_changed,
    window_title,
)
from tests.test_compositor_niri_session import _frames_from

_WEB = ctx("c1", 1, "web")
_CODE = ctx("c2", 2, "code")
_CAPTURE = Path(__file__).parent / "fixtures" / "orrery" / "capture-0.ndjson"


async def _observe(*events) -> list[DesktopObservation]:
    return [o async for o in OrrerySession(_frames_from(events)).observations()]


async def _second(*events) -> DesktopObservation:
    """The one observation that follows the snapshot."""
    first, second = await _observe(*events)
    assert first.event == "snapshot"
    return second


async def test_snapshot_comes_first_and_carries_only_what_is_known():
    (obs,) = await _observe(snapshot(win("a", title="~"), _WEB))
    assert obs.event == "snapshot"
    assert obs.fields == {
        "window_id": "a",
        "app_id": "com.mitchellh.ghostty",
        "title": "~",
        "workspace": "web",
    }


async def test_a_snapshot_without_focus_is_a_snapshot():
    (obs,) = await _observe(snapshot())
    assert (obs.event, obs.state) == ("snapshot", DesktopState())


async def test_another_window_is_window_focus():
    obs = await _second(snapshot(win("a"), _WEB), focus(win("b"), _CODE))
    assert (obs.event, obs.state.workspace) == ("window_focus", "code")


async def test_lock_is_window_focus_without_a_window():
    obs = await _second(snapshot(win("a"), _WEB), focus(None, _WEB, locked=True))
    assert (obs.event, obs.fields) == ("window_focus", {"workspace": "web"})


async def test_the_same_window_in_another_context_is_workspace_focus():
    obs = await _second(snapshot(win("a"), _WEB), focus(win("a"), _CODE))
    assert (obs.event, obs.fields["workspace"]) == ("workspace_focus", "code")


async def test_a_rename_of_the_focused_context_is_workspace_focus():
    obs = await _second(snapshot(win("a"), ctx("c1", 1)), context_renamed(_WEB))
    assert (obs.event, obs.fields["workspace"]) == ("workspace_focus", "web")


async def test_a_title_is_window_title():
    obs = await _second(snapshot(win("a"), _WEB), window_title(win("a", title="new")))
    assert (obs.event, obs.fields["title"]) == ("window_title", "new")


async def test_a_new_app_id_is_window_focus():
    obs = await _second(snapshot(win("a"), _WEB), window_changed(win("a", app_id="emacs")))
    assert (obs.event, obs.fields["app_id"]) == ("window_focus", "emacs")


async def test_events_that_change_no_focus_are_silent():
    seen = await _observe(snapshot(win("a"), _WEB), window_title(win("b")), stopping())
    assert [o.event for o in seen] == ["snapshot"]


async def test_a_stream_that_stops_before_its_snapshot_observes_nothing():
    assert await _observe(stopping()) == []


async def test_locked_time_belongs_to_no_segment():
    seen = await _observe(
        snapshot(win("a"), _WEB), focus(None, _WEB, locked=True), focus(win("a"), _WEB)
    )
    events = [
        make_event(
            "desktop",
            o.event,
            ts=f"2026-12-16T09:0{minute}:00.000+11:00",
            producer="orrery",
            **o.fields,
        )
        for minute, o in enumerate(seen)
    ]
    segments = list(
        derive_segments(events, source="desktop", close_at="2026-12-16T09:05:00.000+11:00")
    )
    assert [s.fields["duration_s"] for s in segments] == [60.0, 180.0]


async def test_client_subscribes_to_what_the_projection_reads(tmp_path):
    requests: list[dict] = []

    async def handler(reader, writer):
        requests.append(json.loads(await reader.readline()))
        writer.write(json.dumps(snapshot(win("a"), _WEB)).encode() + b"\n")
        await writer.drain()
        writer.close()

    sock = str(tmp_path / "orrery.sock")
    client = OrreryClient(sock)
    async with await asyncio.start_unix_server(handler, path=sock), client.session() as session:
        seen = [o.event async for o in session.observations()]
    assert client.producer == "orrery"
    assert seen == ["snapshot"]
    assert requests == [
        {
            "cmd": "subscribe",
            "events": ["focus", "window_title", "window_changed", "context_renamed"],
        }
    ]


async def test_a_real_stream_gives_what_its_script_did():
    """The script is in ``fixtures/orrery/PROVENANCE.md``."""
    lines = _CAPTURE.read_text().splitlines()
    seen = await _observe(*map(json.loads, lines))
    assert [
        (o.event, o.state.window.title if o.state.window else None, o.state.workspace)
        for o in seen
    ] == [
        ("snapshot", None, "1"),
        ("window_focus", "red", "1"),
        ("workspace_focus", "red", "alpha"),
        ("window_focus", None, "beta"),
        ("window_focus", "blue", "beta"),
        ("window_focus", "green", "beta"),
        ("window_title", "lime", "beta"),
        ("window_focus", "red", "alpha"),
        ("workspace_focus", "red", "beta"),
        ("window_focus", "lime", "beta"),
    ]
