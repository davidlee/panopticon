# ISS-005: current/desktop.json goes stale when the desktop watcher is down; keyrate credits every key to the last window

<!-- Backlog item body — context, detail, links. The structured, queried fields
     live in the sister `backlog-NNN.toml`; this prose is free-form and is never
     structurally parsed (the storage rule). -->

Found 2026-12-16 while scoping IMP-007.

`current/desktop.json` is rewritten only on an observation. When the watcher
cannot start or loses its compositor, the file keeps the last focused window,
and keyrate credits keys to it.

Evidence: the file dates from 2026-12-06 01:22. Every `keyrate_window` row from
2026-12-09 to 2026-12-16 (the raw files kept) names one window, about 354,000
keys. `keyrate_minute` is unaffected.

## Fix

Publish the empty state (all fields null) when the watcher starts, before it
picks a compositor; on disconnect; and on shutdown. Keyrate already leaves keys
unattributed when `app_id` is null.

## Open

The rows already written, and `typing_per_app` in the histograms derived from
them, are wrong. Dropping the `keyrate_window` rows from the affected days and
deriving again would remove them; that edits raw data, so it is the user's call.

## Landed (2026-12-16)

- `publish_current(store, state)` in `panopticon/compositor/runner.py`, used for
  each observation and, with an empty state, on disconnect.
- `panopticon/desktop_watcher/__main__.py` clears the file at start, before
  `select_client` can raise, and at shutdown. A watcher that is killed clears it
  when systemd restarts it.
- Not deployed: the installed build needs this repository pushed and the
  `panopticon` input updated in `~/flakes`. Until then the file stays as the
  repair left it, cleared, because the installed watcher never gets far enough
  to write it.

## Data repair (2026-12-16)

The stale window was one ghostty title.

| days | done |
|---|---|
| 12-09 to 12-16 | dropped every `keyrate_window` row (5,166, all the stale window); histograms regenerated |
| 12-07, 12-08 | raw already gone (7-day retention); `typing_per_app` emptied by hand |
| 12-06 | raw gone; only the stale title removed. Keys of 00:00 to 01:22 under that title went with it |

`keyrate_minute` rows are identical to the backup, and nothing in the histograms
but `typing_per_app` changed. Originals:
`~/.local/state/behaviour-backup-iss005/` (delete when satisfied).

Seen, not explained: today's 09:16 and 09:17 `keyrate_minute` rows have the same
four counts. Keyrate wrote them so; no other repeat on the three other days
checked (12-09, 12-12, 12-15).
