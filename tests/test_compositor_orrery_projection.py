"""OrreryProjection: orrery's events to the neutral focus state (IMP-007)."""

from __future__ import annotations

import pytest

from panopticon.compositor.model import DesktopState, WindowRef
from panopticon.compositor.orrery.projection import OrreryProjection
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

_WEB = ctx("c1", 1, "web")


def _state(*events) -> DesktopState:
    proj = OrreryProjection()
    for event in events:
        proj = proj.apply(event)
    return proj.to_state()


def test_snapshot_gives_the_focused_window_and_its_context():
    assert _state(snapshot(win("a", title="~"), _WEB)) == DesktopState(
        WindowRef("a", "com.mitchellh.ghostty", None, "~"), "web", None
    )


def test_focus_replaces_window_and_workspace():
    state = _state(snapshot(win("a"), _WEB), focus(win("b", app_id="emacs"), ctx("c2", 2, "code")))
    assert (state.window.window_id, state.window.app_id) == ("b", "emacs")
    assert state.workspace == "code"


@pytest.mark.parametrize("why", [{"locked": True}, {"layer": True}, {}])
def test_without_a_focused_window_the_workspace_stays(why):
    assert _state(snapshot(win("a"), _WEB), focus(None, _WEB, **why)) == DesktopState(
        None, "web", None
    )


@pytest.mark.parametrize(
    ("context", "label"),
    [
        (ctx("c1", 1, "web"), "web"),
        (ctx("c2", 2), "2"),
        (ctx("p", None, role="pinned"), "pinned"),
        (ctx("q", None, role="pad"), "pad"),
        (ctx("q", None, "notes", role="pad"), "notes"),
        (None, None),
    ],
)
def test_workspace_is_the_contexts_name_else_position_else_role(context, label):
    assert _state(snapshot(win("a"), context)).workspace == label


@pytest.mark.parametrize("event", [window_title, window_changed])
def test_a_change_to_the_focused_window_is_taken(event):
    state = _state(snapshot(win("a"), _WEB), event(win("a", app_id="foot", title="new")))
    assert state.window == WindowRef("a", "foot", None, "new")
    assert state.workspace == "web"


def test_a_rename_of_the_focused_context_is_taken():
    assert _state(snapshot(win("a"), ctx("c1", 1)), context_renamed(_WEB)).workspace == "web"


@pytest.mark.parametrize(
    "event",
    [
        window_title(win("b")),
        window_changed(win("b")),
        context_renamed(ctx("c2", 2, "code")),
        stopping(),
        {"event": "from_the_future", "window": win("a", title="new")},
        {"event": "window_title"},
        {"event": "focus"},
        {"event": "focus", "window": "a", "context": 3},
        {},
        None,
    ],
)
def test_anything_else_changes_nothing(event):
    before = snapshot(win("a"), _WEB)
    assert _state(before, event) == _state(before)


def test_changes_with_nothing_focused_are_ignored():
    assert _state(snapshot(), window_title(win("a")), context_renamed(_WEB)) == DesktopState()
