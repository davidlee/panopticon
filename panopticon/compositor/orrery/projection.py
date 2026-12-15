"""Pure: orrery's events to the focused window and its context.

The contract is orrery's ``docs/control-socket.md`` § The event stream. Its
vocabulary is provisional, so an unknown or malformed event changes nothing.

While the session is locked, or a layer surface such as a launcher has the
keyboard, ``focus`` names no window; neither counts as use of the last one.
Orrery reports no pid and no output.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from panopticon.compositor.model import DesktopState, WindowRef


@dataclass(frozen=True, slots=True)
class OrreryProjection:
    """The window that has the keyboard, and the context orrery's focus is in."""

    window: WindowRef | None = None
    context_id: str | None = None
    workspace: str | None = None

    def apply(self, event: Any) -> OrreryProjection:
        """Fold one event in. Total: never raises."""
        match event:
            case (
                {"event": "snapshot", "focus": {"window": window, "context": context}}
                | {"event": "focus", "window": window, "context": context}
            ) if _is_record(window) and _is_record(context):
                return OrreryProjection(
                    window=_window(window),
                    context_id=context["id"] if context else None,
                    workspace=_label(context),
                )
            case {"event": "window_title" | "window_changed", "window": {"id": id_} as window} if (
                self.window and self.window.window_id == id_
            ):
                return replace(self, window=_window(window))
            case {"event": "context_renamed", "context": {"id": id_} as context} if (
                self.context_id == id_
            ):
                return replace(self, workspace=_label(context))
        return self

    def to_state(self) -> DesktopState:
        return DesktopState(window=self.window, workspace=self.workspace)


def _is_record(value: Any) -> bool:
    """Null, or an object with an id."""
    return value is None or (isinstance(value, dict) and value.get("id") is not None)


def _window(window: dict[str, Any] | None) -> WindowRef | None:
    if window is None:
        return None
    return WindowRef(window["id"], window.get("app_id"), title=window.get("title"))


def _label(context: dict[str, Any] | None) -> str | None:
    """A context's name, else its place in the sequence, else its role (pinned, pad)."""
    if context is None:
        return None
    if name := context.get("name"):
        return name
    position = context.get("position")
    return str(position) if position is not None else context.get("role")
