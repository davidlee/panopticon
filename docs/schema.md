# panopticon event schema

**Schema version:** 1.

Each event is one JSON object on one line of a `.jsonl` file:

```json
{
  "v": 1,
  "ts": "<ISO 8601 with timezone offset>",
  "source": "<producer name>",
  "event": "<event name>",
  ...event-specific fields...
}
```

Consumers must skip lines whose `v` they don't understand.

## Sources

- `desktop` — compositor events from the neutral desktop watcher
  (`panopticon-desktop`). Every event also carries a `producer` field naming
  the live compositor — `sway`, `niri`, `umbriel`, or `orrery`. Running any of them writes
  `source:"desktop"` (`raw/desktop-*.jsonl`).
- `firefox` — active-tab attention events from the Firefox WebExtension
  via `panopticon-firefox-host`.
- `keyrate` — per-minute key and pointer counts from `panopticon-keyrate`.
- `sway` — **retired historical source.** Pre-migration builds wrote
  `source:"sway"` / `raw/sway-*.jsonl`; running Sway now writes `desktop`
  (with `producer:"sway"`). Existing `sway` raws are frozen and age out of
  the retention window; no new ones are produced.
- (future) `ghostty`, `emacs`, `idle`.

## Desktop events

Emitted by the neutral watcher (`panopticon-desktop`) over any compositor
adapter. Every event carries `source:"desktop"` plus a `producer` (`sway`,
`niri`, `umbriel`, or `orrery`) and, where a window is involved, `window_id`, `app_id`,
`pid`, `title`, `workspace`, and `output` (null-valued keys are omitted).
`window_id` is the compositor's window handle — an integer for sway/niri, or an
opaque string for umbriel and orrery (which identify windows by string id). Consumers
must treat it as an opaque token, not an integer.

Common to both adapters:

- `snapshot` — full focused-window state, emitted on init and after reconnect.
- `window_focus` — focused window changed.
- `window_title` — the focused window's title changed. Carries `old_title` and
  `title`.
- `workspace_focus` — active workspace changed. Carries `old_workspace`,
  `workspace`, and `output`.

Connection lifecycle (emitted by the watcher's reconnect loop):

- `compositor_disconnected` — the IPC connection dropped (carries a `reason`).
- `compositor_reconnected` — reconnected after a non-first connect (the session
  supplies a fresh `snapshot` immediately after).

The Sway adapter additionally passes through these i3ipc window/workspace change
events (the Niri adapter emits none of them):

- `window_new`
- `window_move`
- `window_fullscreen_mode`
- `window_urgent`
- `window_close`
- `workspace_urgent`

The Umbriel adapter emits only the common events above (like Niri, none of the
Sway passthrough events): umbriel streams a full window/workspace snapshot per
change, so window opens/moves/retitles surface as the next `snapshot`-shaped
recompute (`window_focus` / `window_title` / `workspace_focus`), not as
per-window events. Its `window_id` is an opaque string.

> **Known limitation (umbriel layer-surface focus).** Umbriel exposes seat
> keyboard focus via a per-window `active` flag; when focus rests on a layer
> surface (a launcher, overview, or persistent shell) `active` can be empty and
> the adapter falls back to the focused workspace's focused window. It is
> unconfirmed whether that tiled window keeps its focus flag while the layer
> surface holds focus — if it does, the focused-app segment over-counts for as
> long as focus stays on the layer surface (bounded for a transient launcher,
> potentially unbounded for a persistent layer shell). No downstream invariant
> depends on it; the over-count is the only effect.

The Orrery adapter also emits only the common events. Orrery is a window manager
on river whose windows belong to *contexts* rather than to outputs:

- `workspace` is the context's name; for an unnamed one its position, which can
  shift as contexts open, close and change places; for the unnamed pinned context
  or a pad, its role (`pinned`, `pad`).
- `pid` and `output` are never present: its event stream has neither.
- While the session is locked, or a layer surface such as a launcher has the
  keyboard, `window_focus` has no window. That closes the focus segment.

`current/desktop.json` holds the latest state in the same fields, with nulls. All
of them are null while no compositor is being watched.

## Firefox events

Emitted by the Firefox WebExtension and re-stamped to `source="firefox"`
by `panopticon-firefox-host`. URLs are redacted to `scheme://host/path`
(fragment and query stripped, except the host's identity params —
`news.ycombinator.com` `id`, YouTube `v`; see `IDENTITY_PARAMS`);
sensitive schemes are dropped at both the extension and the host.

- `browser_snapshot` — extension startup; carries the current active
  tab.
- `browser_tab_active` — active tab changed.
- `browser_tab_updated` — title / status / audible changed on the
  active tab. Carries a `change` map indicating which fields moved.
- `browser_navigation` — real (`kind="committed"`) or SPA
  (`kind="history_state_updated"`) navigation in the main frame of the
  active tab.
- `browser_window_focus` — Firefox itself gained or lost focus.
- `browser_idle_state` — system idle state changed (`active`, `idle`,
  `locked`).

URL-bearing events include `url`, `domain`, `window_id`, `tab_id`,
`incognito: false`. Incognito events are dropped before they reach the
host.

## Keyrate events

Emitted by `panopticon-keyrate` from every keyboard and pointer evdev device
(virtual-bus uinput devices excluded). One event per wall-clock minute that saw
any activity; quiet minutes are not written. `ts` is the minute's start.

- `keyrate_minute` — fields:
  - `keys` — key presses, excluding modifiers (ctrl, shift, alt, meta, caps
    lock), releases and autorepeat;
  - `key_seconds` — seconds of the minute with at least one key press;
  - `pointer_seconds` — seconds with any pointer motion, scroll, touch or
    button press;
  - `peak_5s_cpm` — the busiest five seconds within the minute, as keys per
    minute.
- `keyrate_window` — the minute's keys that landed in one focused window, one
  event per window, written after the minute's `keyrate_minute` with the same
  `ts`. The window is the desktop watcher's `current/desktop.json` at each key
  press; keys with no focused window appear only in `keyrate_minute`. Fields:
  - `app_id`;
  - `title` — the window title without leading symbols and whitespace
    (terminal spinners such as `⠋` or `◐`), or `null`;
  - `keys` — as `keyrate_minute`;
  - `key_seconds` — seconds of the minute with a key press in this window. A
    second can hold keys in two windows, so these do not sum to the minute's.

The live socket (`$XDG_RUNTIME_DIR/panopticon/keyrate.sock`) is not a raw
stream: one JSON object per line, once a second, with `cpm_5s`, `cpm_60s`,
`pointer_seconds_60s` and `devices` (watched device count).

## Segments

Derived by `panopticon-segmentize` and written to
`segments/<prefix>-YYYY-MM-DD.jsonl`.

- `focus_segment` (`focus-*.jsonl`) — contiguous focused-window interval.
  Source `desktop`. Its identity key is `(producer, output, app_id,
  workspace)` — `producer` and `output` keep same-named workspaces on
  different compositors/outputs from being conflated. Fields: `app_id`,
  `workspace`, `start_ts`, `end_ts`, `duration_s`, plus `producer` and
  `output` when present, and optional `last_title` — the most recent window
  title observed during the segment (from `window_focus`, `window_title`, or
  `snapshot` events). `last_title` is omitted when no title was observed;
  downstream consumers must treat absence as unknown. Legacy `sway` segments
  omit `producer`/`output` and stay byte-identical.
- `browser_tab_segment` (`browser-*.jsonl`) — contiguous in-browser
  attention on one URL. Fields: `start_ts`, `end_ts`, `duration_s`,
  `window_id`, `tab_id`, `url`, `domain`, `title_start`, `title_end`,
  `audible`. Source `firefox`.

## Histograms

`histograms/daily-YYYY-MM-DD.json` is a merged per-day aggregate:

```
{
  "day": "YYYY-MM-DD",
  "per_app_seconds":          {app_id: seconds, ...},
  "per_workspace_seconds":    {workspace: seconds, ...},
  "per_hour_seconds":         [s_0, ..., s_23],
  "per_domain_seconds":       {domain: seconds, ...},
  "per_browser_hour_seconds": [s_0, ..., s_23],
  "typing_per_app": {
    app_id: {"keys": n, "key_seconds": n, "wpm": w,
             "titles": {title: {"keys": n, "key_seconds": n, "wpm": w}, ...}},
    ...
  }
}
```

`typing_per_app` sums the day's `keyrate_window` rows. `wpm` is the rate while
typing: `keys / 5` per minute of `key_seconds`, not per minute focused. A
`null` title is keyed `"(untitled)"`. An app's `key_seconds` sum its titles'.

The `per_workspace_seconds` key is `"output/workspace"` when the segment
carries an `output` (niri — e.g. `"DP-1/3"`), disambiguating same-named
workspaces across monitors; legacy `sway` segments (no `output`) key on the
bare `workspace` name.
