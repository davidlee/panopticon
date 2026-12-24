# IMP-008: List and focus live Firefox tabs for Orrery

Orrery SL-052 needs a live tab picker that can distinguish identical window titles across contexts. Scope covers the Python package and Firefox extension. Orrery owns compositor focus and picker UI. Deployment needs separate authorization.

## Interface

Add a panopticon console script to pyproject.toml.

- `panopticon tabs --json` returns an array of objects with opaque string id, string title (empty if missing), redacted string url, boolean active (per window), and integer Firefox window_id and opaque string window_handle. Query all connected profiles and normal windows on demand, including inactive tabs. Empty success means all responders returned zero eligible tabs.
- `panopticon focus-tab ID --json` returns selected and focus_requested booleans, current browser window_id and window_handle and marker (string or null). A successful focus request means Firefox accepted the request. Orrery verifies actual focus. Null signals unavailable correlation. Return nonzero on stale ID, unavailable bridge, incomplete listing, timeout, malformed response or failed selection. Keep diagnostics free of tab data. Never retry a timed-out selection automatically.
- Marker is the exact prefix `[panopticon:<32 lowercase hex digits>] ` including the trailing space, freshly generated from 128 random bits. Orrery subscribes before invocation and requires one Firefox match within 1.5 seconds of return.

## Design and review

Reuse background.js connectNative and onHostMessage. Extend firefox_host.run_loop with a bounded local request path and a single serialized native stdout writer shared with content replies. Give each connected host a random session name and private Unix socket under an owner-checked 0700 XDG_RUNTIME_DIR subdirectory, mode 0600, same-UID peers only. Discover endpoints per call, reject unsafe paths, remove owned endpoints on exit and reclaim confirmed dead sockets. Negotiate protocol readiness before advertising. Bound clients, frames, aggregate output and elapsed time (proposed 2 seconds per command, 512 KiB per native frame, 4 MiB aggregate with chunking). Reject overflow explicitly. Correlate replies by request ID and discard late replies.

Assign a random window_handle per browser window per native connection. Keep it stable across tab changes, retire it on window close and rotate on reconnect. Return the current owner’s handle after a tab move. Orrery can reuse a verified pairing. Spawn claims cannot identify existing windows. Investigate direct foreign-toplevel identity before modifying titles.

Use in-memory random tab tokens scoped to the native connection, routed by session name. Invalidate on close or disconnect. Resolve by tab identity across moves. Check incognito, normal window and HTTP(S) eligibility again before activation. Recheck active state and owner after selection and before reporting success. Fail on concurrent closure or movement during activation. Navigation can race selection. Never fall back to title or URL.

Use extension redact and host redact_url with file URLs disabled, reject credentials and preserve only approved identity parameters. Route picker replies before event validation or storage. No inventory persistence, payload logging, page extraction or general browser command channel. Ordinary activation can still trigger existing capture. Check desktop capture for transient prefix retention.

Firefox windows.update accepts titlePreface. windows.Window lacks documented prefix readback. Test existing prefixes in an isolated profile first. Require reliable ownership verification before replacement and conditional restoration. A title string alone cannot prove ownership. If unavailable, return null and revisit correlation with Orrery before claiming cross-context support. For a verified implementation, serialize leases per window, retain until two seconds after CLI output acknowledgement, and schedule bounded fallback cleanup on client loss. Extension termination can interrupt cleanup.

## Isolated probe on 2026-12-24

Firefox 163.0b1 with a disposable web-ext profile on headless River accepted successive existing, picker and replacement prefixes. After each update, windows.get returned the prefixed title but no titlePreface property. This rules out saving the old prefix directly through that field. The probe simulated competing writes in one extension. Independent writers, compositor matching and safe restoration remain unverified. Keep the marker disabled pending a safe pairing method.

## Proposed sequence and acceptance

1. Establish feasibility in disposable Firefox under nested River. Exercise duplicate titles, existing and externally changed prefixes, delayed title propagation, overlapping calls and disconnect. Require unique compositor match, verified focus and conditional cleanup. Stop for design revision if this fails.
2. Implement list through the real CLI and native frames. Test multiple hosts, private and sensitive exclusions, redaction, empty results, oversized replies, stalled peers and reconnect. Interleave existing capture and content replies. Inspect temporary stores and diagnostics for leaked picker data.
3. Implement focus and marker lifecycle. Test moved, closed, newly private or excluded tabs, old tokens after reconnect, partial failure and late replies. Repeat the duplicate-title test across contexts with real Firefox and Orrery. Run existing suites and just check. Document paired host and extension packaging, compatibility errors and rollback. Leave live installation and reload to a separately authorized rollout.

References — [Firefox windows.update](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/windows/update) and [Window fields](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/windows/Window).
