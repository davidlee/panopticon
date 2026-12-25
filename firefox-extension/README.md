# Panopticon Firefox capture

A minimal Firefox WebExtension (MV3) that records active-tab attention
signals — which URL was active, for how long, in which window — and
forwards them through a native messaging host into the panopticon
behavioural event pipeline.

The extension is the dumb producer; the segmentizer downstream owns the
meaning (segments, joins with Sway focus, histograms). See
`../browser.local.md` for the full design.

## What it captures

- `browser_snapshot` on startup
- `browser_tab_active` on tab switch / window focus
- `browser_tab_updated` for title / status / audible changes on the active tab
- `browser_navigation` (kind `committed` or `history_state_updated`) for real and SPA navigation
- `browser_window_focus` when Firefox itself gains or loses focus
- `browser_idle_state` when the system idle state changes

## What it never captures

- Page bodies, form contents, typed input, password fields
- Cookies, headers, request/response bodies
- Full history; no DOM scraping; no screenshots
- Private (incognito) windows or tabs — dropped before emission
- `about:`, `moz-extension:`, `chrome:`, `resource:`, `view-source:`,
  `data:`, `blob:`, `javascript:`, and `file:` URLs
- Query strings and fragments — stripped before emission, again at the host
  (except per-host identity params: HN `id`, YouTube `v`)

## Install

### 1. Install the native messaging host

The Python host ships in the panopticon package. From the repo root:

```bash
uv pip install -e .
panopticon-firefox-host install-manifest
```

This writes `~/.mozilla/native-messaging-hosts/panopticon_firefox.json`
pointing at the absolute path of `panopticon-firefox-host` on your
`PATH`. Symlinks are kept, so a Nix profile path
(`~/.nix-profile/bin/…`) follows rebuilds. A path inside `/nix/store` is
refused — garbage collection would delete it and silently stop capture —
so run this outside `nix shell`/`nix develop`, or pass `--binary`. The manifest allowlists this extension's ID
(`panopticon-firefox@panopticon.local`).

To preview without writing:

```bash
panopticon-firefox-host install-manifest --print
```

### 2. Load the extension into Firefox

Until the extension is signed, load it as a temporary add-on:

1. Open `about:debugging#/runtime/this-firefox`.
2. Click **Load Temporary Add-on**.
3. Pick `firefox-extension/manifest.json` from this repo.

The temporary add-on persists only until Firefox restarts; reload after
every restart, or sign the extension for permanent install.

### Install unsigned through Nix

The flake's `firefox-extension` package holds the unsigned `.xpi`, for
home-manager's `programs.firefox.globalExtensions`. Firefox must be a build
that honours `xpinstall.signatures.required = false` (Developer Edition,
Nightly, ESR). Bump `version` in `manifest.json` with each change: Firefox
checks at startup and installs only a higher version than the one it has.

### Sign for permanent install

```bash
just sign-extension    # → web-ext-artifacts/<id>-<version>.xpi
```

Uploads the extension to addons.mozilla.org (AMO) on the **unlisted**
channel via `web-ext sign`, waits for automatic signing, and downloads the
signed `.xpi`. Install it from `about:addons` → gear → **Install Add-on
From File**.

- Credentials: an AMO API key pair (JWT issuer + secret) from
  <https://addons.mozilla.org/developers/addon/api/key/>, exported as
  `WEB_EXT_API_KEY` / `WEB_EXT_API_SECRET` (see `.envrc.example`).
- Bump `version` in `manifest.json` first — AMO rejects a version it has
  already seen.

If `sign` gives up before AMO signs the version, don't re-run it (AMO now
holds that version). Check on it instead:

```bash
just fetch-extension          # manifest's version
just fetch-extension 0.2.2    # or an earlier submission
```

One-shot: downloads the signed `.xpi` into `web-ext-artifacts/` (exit 0),
or reports it is still pending (exit 2) or rejected / unknown (exit 1).

### 3. Confirm events are flowing

After browsing for a minute or two:

```bash
tail -F ~/.local/state/behaviour/raw/firefox-$(date +%F).jsonl
```

Each line is one event in the panopticon schema (`v`, `ts`, `source`,
`event`, plus fields).

## Manual test procedure

Mirrors `../browser.local.md`:

1. Start Firefox with the extension loaded.
2. Visit URL A, wait >30 s, switch to URL B.
3. Switch to another desktop app, then back to Firefox.
4. Open a GitHub SPA route (e.g. `/repo` → `/repo/pulls`).
5. Play and pause an audible tab.
6. Open a private window — confirm nothing is recorded.
7. Close Firefox.

Then run the segmentizer:

```bash
panopticon-segmentize -v
```

Expected:

- `~/.local/state/behaviour/segments/browser-$(date +%F).jsonl`
  contains a `browser_tab_segment` per visited URL.
- `~/.local/state/behaviour/histograms/daily-$(date +%F).json` contains
  a `per_domain_seconds` bucket.

## Manual capture: the path comes back

The context-menu item "Extract page content for Panopticon" sends the
page with `trigger: "manual"` and a random `id`; the 30 s dwell timer
sends `trigger: "dwell"`. The port is two-way: after a manual send the
host writes one reply, and nothing for dwell.

```json
{"type": "content_path", "id": "<echoed>", "ok": true, "path": "/…/content/ab/ab12….md", "hash": "ab12…"}
{"type": "content_path", "id": "<echoed>", "ok": false, "reason": "extraction_error | empty_content | store_failed"}
```

On success the extension copies `path` to the clipboard and notifies
"Markdown path copied to clipboard". A failure, a refused clipboard
write, or no reply within 10 s (or the port dropping) each produce one
notification. Notifications carry fixed text only. Host→extension
messages are keyed by `type`; unknown types are ignored, so later kinds
(IDE-003's settings push) fit the same envelope.

Permissions this needs: `clipboardWrite` (the reply arrives after the
click's user gesture has ended) and `notifications`.

Manual check: extract a page → notification and a pasteable path that
exists; extract it again → the same path; wait out a dwell → no
notification; stop the host and extract → "No reply" notification.

## Notes

- The host name is `panopticon_firefox` (the underscore is required by
  Firefox's native-messaging naming rules).
- The extension reconnects to the host on disconnect with exponential
  backoff (1 s → 30 s).
- Firefox keeps the host process alive while the port is open, so
  upgrading the host binary does nothing until that process exits: kill
  it (the extension respawns it) or reload the extension. A stale host
  from before 0.3.0 never replies, so manual sends end in "No reply".
- Active-tab state is mirrored to `browser.storage.session` so suspend
  cycles don't drop the active tab.

## History picker

Grant Firefox's history permission. Every local process with access to the tab
socket can also search retained browsing history and open results.

```sh
panopticon history-search --json --start-time 0 --max-results 200 -- "wayland protocol"
panopticon history-select ID --json
panopticon history-select ID --new-window --json
```

Text defaults to empty (recent pages), with at most 4096 characters. Start time
is Unix milliseconds, default 0. Firefox searches up to 200 candidates per
profile by default (1–1000). Filtering may yield fewer. The CLI merges by
descending lastVisitTime and caps the combined list at the requested limit.
Rows contain id, title, url and available lastVisitTime (Unix ms), visitCount
and typedCount. Group by url like live tabs, keeping the first history row.
Each profile retains the last 10,000 returned handles until disconnect.

Selection prefers an active eligible tab with the same redacted URL in that
profile, then any eligible match. Otherwise it opens the original URL including
query and fragment in a new window. --new-window always opens the original.
Both return the focus-tab response. The same size and timeout limits apply.
Search traffic bypasses capture. Activation follows normal capture rules.

## Live tab picker

Pair extension 0.3.4 with a host built from this checkout. The host opens the
socket when the extension sends `picker-ready`. The CLI and host must share
a private, user-owned `XDG_RUNTIME_DIR`. Other processes running as that user
can list eligible tab titles and redacted URLs and activate listed tabs.
The bridge keeps its inventory in memory. Normal capture rules apply to activation.

Run `panopticon tabs --json`, then `panopticon focus-tab ID --json` with
an opaque id from the list. Refresh after reconnect. Private, hidden and
non-HTTP(S) tabs are excluded. Each profile has a 512 KiB listing limit,
with 4 MiB total and a two-second CLI deadline. Errors exit nonzero.
A timed-out focus may already have taken effect.

Firefox selection and a focus request are separate from compositor focus.
Under orrery (`ORRERY_SOCKET` set), the host names each window: it writes the
window's `window_handle` to the orrery window as the attribute
`panopticon/window`. Name the compositor window by that attribute, for example
`orrery focus-window panopticon/window=HANDLE`, then verify seat focus. Do not
parse the title.

The host finds the window once by a leading `[ff:<window_id>] ` in its title,
among the windows of its own Firefox process. It writes nothing when no
window or more than one carries the marker. A handle is new on each connection
of the extension.

From 0.3.4 the extension sets that marker as a title prefix on each normal,
non-private window that lacks it, when it connects and when a window opens,
and reports the window to the host (`picker-windows`). Foxmacs writes the same
text, so the two coexist and neither clears the other's. The host also names
windows before each `tabs`, `focus-tab` and `history-select` reply, which is
all that extension 0.3.3 gets. The prefix stays in the title. Older hosts
continue capture only.
