from __future__ import annotations

import json
from pathlib import Path

import pytest

from panopticon.compositor.model import DesktopState, WindowRef
from panopticon.desktop_watcher.__main__ import main, parse_args
from panopticon.store import RawStore

# ---- parse_args ----


def test_parse_args_defaults():
    args = parse_args([])
    assert args.compositor == "auto"
    assert args.state_dir is None
    assert args.verbose == 0


def test_parse_args_compositor_sway():
    assert parse_args(["--compositor", "sway"]).compositor == "sway"


@pytest.mark.parametrize("name", ["umbriel", "orrery"])
def test_parse_args_compositor(name):
    assert parse_args(["--compositor", name]).compositor == name


def test_parse_args_rejects_unknown_compositor():
    with pytest.raises(SystemExit):
        parse_args(["--compositor", "wlroots"])


def test_parse_args_state_dir():
    assert parse_args(["--state-dir", "/tmp/behaviour"]).state_dir == Path("/tmp/behaviour")


def test_parse_args_help_exits():
    with pytest.raises(SystemExit) as exc:
        parse_args(["--help"])
    assert exc.value.code == 0


# ---- compositor selection (VT-1) ----


def test_main_niri_wires_niri_client_from_socket(monkeypatch, tmp_path):
    """--compositor niri (with $NIRI_SOCKET) hands a niri client to the watcher."""
    monkeypatch.setenv("NIRI_SOCKET", str(tmp_path / "niri.sock"))
    captured = {}

    def fake_run(client, store):
        captured["producer"] = client.producer
        captured["source"] = store.source

    monkeypatch.setattr("panopticon.desktop_watcher.__main__._run", fake_run)
    rc = main(["--compositor", "niri", "--state-dir", str(tmp_path)])
    assert rc == 0
    assert captured == {"producer": "niri", "source": "desktop"}


def test_main_sway_wires_store_no_compat_alias(monkeypatch, tmp_path):
    """--compositor sway still selects the Sway adapter (source='desktop'), but the
    current/sway.json compat side-write is retired (SL-004 PHASE-03) — no aliases.

    VT-3: proves Sway support is intact (DEC-001) after the storage-bridge drop.
    """
    captured = {}

    def fake_run(client, store):
        captured["producer"] = client.producer
        captured["source"] = store.source

    monkeypatch.setattr("panopticon.desktop_watcher.__main__._run", fake_run)
    rc = main(["--compositor", "sway", "--state-dir", str(tmp_path)])
    assert rc == 0
    assert captured == {"producer": "sway", "source": "desktop"}
    assert not (tmp_path / "current" / "sway.json").exists()


# ---- current state while no compositor is watched (ISS-005) ----

_FOCUSED = DesktopState(WindowRef(1, "firefox", 2, "MDN"), "web", "DP-1").to_dict()


def _current(root: Path) -> dict:
    return json.loads(RawStore("desktop", root).current_path.read_text())


def test_main_clears_stale_current_state_when_no_compositor_is_found(monkeypatch, tmp_path):
    RawStore("desktop", tmp_path).write_current(_FOCUSED)
    monkeypatch.delenv("NIRI_SOCKET", raising=False)
    with pytest.raises(RuntimeError, match="NIRI_SOCKET"):
        main(["--compositor", "niri", "--state-dir", str(tmp_path)])
    assert _current(tmp_path) == DesktopState().to_dict()


def test_main_clears_current_state_on_shutdown(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "panopticon.desktop_watcher.__main__._run",
        lambda _client, store: store.write_current(_FOCUSED),
    )
    assert main(["--compositor", "sway", "--state-dir", str(tmp_path)]) == 0
    assert _current(tmp_path) == DesktopState().to_dict()
