# IMP-008: List and focus live Firefox tabs for Orrery

Orrery SL-052 needs a live tab picker that can distinguish identical window titles across contexts. Scope covers the Python package and Firefox extension. Orrery owns compositor focus and picker UI. Deployment needs separate authorization.

## Interface

Add a panopticon console script to pyproject.toml.

- `panopticon tabs --json` returns an array of objects with opaque string id, string title (empty if missing), redacted string url, boolean active (per window), and integer Firefox window_id and opaque string window_handle. Query all connected profiles and normal windows on demand, including inactive tabs. Empty success means all responders returned zero eligible tabs.
- `panopticon focus-tab ID --json` returns selected and focus_requested booleans, current browser window_id and window_handle and marker (string or null). A successful focus request means Firefox accepted the request. Orrery verifies actual focus. Null signals unavailable correlation. Return nonzero on stale ID, unavailable bridge, incomplete listing, timeout, malformed response or failed selection. Keep diagnostics free of tab data. Never retry a timed-out selection automatically.
- Return marker null and foxmacs_tagged true only when the selected owner’s title starts with the exact Foxmacs prefix `[ff:<window_id>] ` including the space. Never write titles. Orrery requires a unique Firefox match and verifies seat focus. Duplicate IDs across processes can be ambiguous.

## Design and review

Reuse background.js connectNative and onHostMessage. Extend firefox_host.run_loop with a bounded local request path and a single serialized native stdout writer shared with content replies. Give each connected host a random session name and private Unix socket under an owner-checked 0700 XDG_RUNTIME_DIR subdirectory, mode 0600, same-UID peers only. Discover endpoints per call, reject unsafe paths, remove owned endpoints on exit and skip refused sockets. Negotiate protocol readiness before advertising. Bound clients, frames, aggregate output and elapsed time (proposed 2 seconds per command, 512 KiB per native frame, 4 MiB aggregate across profiles). Reject overflow explicitly. Correlate replies by request ID and discard late replies.

Assign a random window_handle per browser window per native connection. Keep it stable across tab changes, retire it on window close and rotate on reconnect. Return the current owner’s handle after a tab move. Orrery can reuse a verified pairing. Spawn claims cannot identify existing windows. Investigate direct foreign-toplevel identity before modifying titles.

Use in-memory random tab tokens scoped to the native connection, routed by session name. Invalidate on close or disconnect. Resolve by tab identity across moves. Check incognito, normal window and HTTP(S) eligibility again before activation. Recheck active state and owner after selection and before reporting success. Fail on concurrent closure or movement during activation. Navigation can race selection. Never fall back to title or URL.

Use extension redact and host redact_url with file URLs disabled, reject credentials and preserve only approved identity parameters. Route picker replies before event validation or storage. No inventory persistence, payload logging, page extraction or general browser command channel. Ordinary activation can still trigger existing capture. Check desktop capture for transient prefix retention.

## Isolated probe on 2026-12-24

Firefox 163.0b1 with a disposable web-ext profile on headless River accepted successive existing, picker and replacement prefixes. After each update, windows.get returned the prefixed title but no titlePreface property. This rules out saving the old prefix directly through that field. The probe simulated competing writes in one extension. Independent writers, compositor matching and safe restoration remain unverified. Keep the marker disabled pending a safe pairing method.

## Proposed sequence and acceptance

1. Preserve Foxmacs ownership. Clearing a disposable prefix also erased the pre-existing Foxmacs label. Orrery independently demonstrated read-only targeting with duplicate titles using a stand-in CLI.
2. Test the socket advertised on picker-ready through real framed messages, including redaction, failed focus, disconnect and storage isolation. Reject oversized listings instead of truncating them. Ignore refused stale endpoints.
3. Verify the paired CLI and extension on disposable Firefox and headless River, including duplicate titles and seat focus through Orrery. Run just check. Keep live rollout separate.
