# Plan: orrery adapter (IMP-007)

Informal. The item body has the reasons and the accepted limits; this has the
detail to build from. Contract: `~/dev/orrery/docs/control-socket.md`, § The
event stream. Nothing is deployed by these tasks.

## Progress

| task | state |
|---|---|
| 0 stale focus (ISS-005) | done, `284212f` |
| 0b backoff resets on the first observation | done |
| 1 shared line stream | done |
| 2 projection | done |
| 3 protocol, session, client | done |
| 4 detection, CLI, docs | done |
| 5 golden capture | done |
| 6 live check | done; three cases not seen live (§ Notes) |

After each task: gate (`just check`), commit `feat(IMP-007): …`, then update
this table and § Notes.

## Wire, as seen live (2026-12-16, orrery e9d11fa3)

The first line is the snapshot (6 KB for 21 contexts and 31 windows, unfiltered).

```
{"event":"snapshot","ts":…,"contexts":[…],"windows":[…],"current":CONTEXT,
 "focus":{"window":WINDOW|null,"context":CONTEXT|null,"layer":false,"locked":false}, …}
{"event":"focus","ts":…,"window":WINDOW|null,"context":CONTEXT|null,"layer":false,"locked":false}
{"event":"window_title","ts":…,"window":WINDOW}
{"event":"window_changed","ts":…,"window":WINDOW}
{"event":"context_renamed","ts":…,"context":CONTEXT}
{"event":"stopping","ts":…}                       always sent, asked for or not

WINDOW  = {"id":"jfm8zjq","app_id":str|null,"title":str|null,"contexts":[id…],"attributes":{}}
CONTEXT = {"id":"vc6n4qk","name":str|null,"position":int|null,"role":"sequence"|"pinned"|"pad"}
error   = {"ok":false,"err":"unknown-command","message":…}   then the connection closes
```

`focus` is last among the events of one change, so on a context switch or a
window closing it arrives after the events that explain it.

## 0b. Backoff: `panopticon/compositor/runner.py`

Found by the review; affects niri and umbriel today. `run_watcher` resets the
backoff and writes `compositor_reconnected` on entering `client.session()`, but
those clients connect only when `observations()` is read. So a compositor that
refuses is retried every 0.5 s for ever, with two false rows each time. Do both
on the first observation instead. For orrery it also matters because each
abandoned subscriber holds one of 16 places until orrery next writes.

Tests: sessions that fail before any observation back off 0.5, 1.0, 2.0 and write
no `compositor_reconnected`. The existing runner tests stay green unchanged.

## 1. Shared line stream: `panopticon/compositor/ndjson.py`

```python
LINE_LIMIT = 16 * 1024 * 1024   # asyncio's default is 64 KiB; a snapshot lists every window

async def frames(sock_path, request, *, connect_timeout=2.0):
    """Send request; yield one decoded event per line."""
    # open_unix_connection(sock_path, limit=LINE_LIMIT)
    # connect and the first line are each bounded by connect_timeout
    line = first line
    while line.endswith(b"\n"):          # a last line cut short is an end of file
        if line.strip():
            yield _event(line)
        line = await reader.readline()
    # finally: writer.close(); await writer.wait_closed()

def _event(line):                        # not an object with "event": raise
    ConnectionError(f"not an event: {first 200 bytes}")

async def probe(sock_path, request, *, connect_timeout=2.0) -> bool:
    # take one event from frames(), aclose() it; no event -> ConnectionError
```

- `umbriel/protocol.py` keeps `frames`, `probe` and `resolve_socket` with their
  signatures; the first two become calls into `ndjson` with its request.
- `tests/test_compositor_umbriel_{protocol,session}.py` stay green **unchanged**.
  Behaviour they rely on: `frames` on an immediate end of file yields nothing,
  `probe` raises.
- Niri is left alone: its first line is an acknowledgement.

Tests, `tests/test_compositor_ndjson.py`, over a fake Unix server:

- an error reply raises, from `frames` and `probe`, and the message has its `err`
- a last line without a newline is dropped and the stream ends cleanly
- a first line over 64 KiB is read
- a socket that accepts and says nothing times out

## 2. Projection: `panopticon/compositor/orrery/projection.py`

Pure and total. No window table: each event carries the whole window or context.

```python
@dataclass(frozen=True, slots=True)
class OrreryProjection:
    window: WindowRef | None = None     # pid is never set
    context_id: str | None = None       # to match context_renamed
    workspace: str | None = None

    def apply(self, event) -> OrreryProjection: ...
    def to_state(self) -> DesktopState: ...      # output is never set
```

| event | effect |
|---|---|
| `snapshot` | replace all three from its `focus` |
| `focus` | replace all three |
| `window_title`, `window_changed` | replace `window` if the id is the focused window's |
| `context_renamed` | replace `workspace` if the id is `context_id` |
| anything else, or malformed | unchanged |

Label: `name`, else `str(position)`, else `role`; null context, `None`.

Tests, `tests/test_compositor_orrery_projection.py`, with builders in
`tests/orrery_wire.py` (as `umbriel_wire.py`): each row above; title, app id and
name changes to an unfocused window or context are ignored; locked and layer
give no window but keep the workspace; the four label cases.

## 3. Protocol, session, client: `panopticon/compositor/orrery/{protocol,session}.py`

`protocol.py`: `ORRERY_SOCKET_ENV`, and `frames`/`probe` over `ndjson` with

```
{"cmd":"subscribe","events":["focus","window_title","window_changed","context_renamed"]}
```

`session.py`: `OrrerySession(frames)` and `OrreryClient(sock_path)`,
`producer = "orrery"`, in the shape of niri's.

```python
async with aclosing(self._frames()) as events:
    async for event in events:
        if state is None and event["event"] != "snapshot":
            return                       # orrery stopped before it had any state
        proj = proj.apply(event)
        new = proj.to_state()
        obs = DesktopObservation("snapshot", compact(new.to_dict()), new) if state is None \
            else diff_state(state, new)
        if obs is not None:
            state = new
            yield obs
```

What the shared `diff_state` gives:

| in orrery | observation |
|---|---|
| another window | `window_focus` |
| lock, launcher, empty context | `window_focus` without a window: the segment closes |
| same window, another context that also holds it | `workspace_focus` |
| focused context renamed | `workspace_focus`: the segment splits at the new name |
| title | `window_title` |
| app id of the same window | `window_focus` |

Tests: `tests/test_compositor_orrery_session.py` for each row, snapshot first,
an empty focus is a valid snapshot, `stopping` first gives nothing, `stopping`
later is inert; through `derive_segments`, a lock ends a segment and an unlock
starts one. `tests/test_compositor_orrery_protocol.py` for the exact request.
In `tests/test_compositor_equivalence.py`, orrery lands the same switch as
`["snapshot", "window_focus"]`, workspaces `["1", "2"]`, window B, `output` None.

## 4. Detection, CLI, docs

- `detect.py`: `ORRERY`, `_orrery_client()` (a `RuntimeError` naming
  `$ORRERY_SOCKET` when unset), the fourth `auto` step after umbriel, and the
  error text. The niri and umbriel probes are copies but for the module: extract
  `_reachable(probe, sock)` rather than write a third.
- One tuple of choices in `detect.py`, used by `--compositor`.
- `tests/test_compositor_detect.py`: clear `ORRERY_SOCKET` in the autouse
  fixture; explicit, unset, auto reaches it, auto prefers the other three.
- `docs/schema.md`: the producer, string ids, no `pid`/`output`, what `workspace`
  is, lock and launcher close a segment. `README.md`: the lists of compositors
  and the probe order.

## 5. Golden capture: `tests/fixtures/orrery/`

Synthetic titles, so nothing private is committed. From `~/dev/orrery` at `main`:
a small Lisp driver in the scratchpad loads `orrery/tests` and uses the fixtures
of `t/events-headless.lisp` (`with-session`, `with-control-socket`, `exchange`)
on a headless river. A Python subscriber sends this adapter's exact request and
writes the bytes, while the driver opens windows, switches and renames contexts,
and closes a window. `PROVENANCE.md` as umbriel's. A replay test asserts the
whole observation sequence.

If the driver is not working after a fair try: capture live, replace titles and
context names, and say so in `PROVENANCE.md`.

## 6. Live check

`uv run panopticon-desktop --compositor auto --state-dir <scratchpad> -vv`
against the running session: snapshot, focus changes, titles. Read-only towards
orrery; the real state directory is not touched. Lock, launcher and an orrery
restart are the user's to try once it is deployed.

## Deployment (the user)

Push this repository, `nix flake update panopticon` in `~/flakes`, switch.
Carries ISS-005 too.

## Review (pi, 2026-12-16)

Taken: task 0b; `limit=` made explicit; the limits on labels and on a focused
window without a context, in the item body.

Declined:
- *Drop the segment when the focused window loses its context* (change
  `derive.py`): the app's time is still real, and the change would reach every
  adapter. The stated limit was wrong and is corrected.
- *`probe` should reject `stopping`*: the watcher then connects, sees the end of
  the stream and reconnects. Nothing is lost.
- *A longer first-line timeout for orrery's startup*: with 0b the retries back
  off, and the places are freed by the first snapshot.

## Notes
- **0b** `process_session` takes `on_connected`, called before the first observation is written.
- **1** `ndjson.frames` raises `ConnectionError` for any line without `event`, not only the first. `umbriel/protocol.py` is now its socket, its request and two thin calls.
- **2** Matches on the two focus shapes with one `case`; the locked and layer flags are not read, since a null `window` already says it.
- **3** No separate protocol test: the client test checks the exact request, and `test_compositor_ndjson.py` the stream. Equivalence test goes with task 4.
- **4** `_reachable` replaces the niri and umbriel probe bodies; the three `_probe_*` names stay because the tests stub them.
- **5** Driver and recorder are kept beside the fixture. Run orrery's fixtures from a clean export, not the working checkout.
- **6** `auto` finds the running orrery, from the checkout and from `nix build .#panopticon`: snapshot with the right context, state cleared at shutdown. No live focus change was seen (nobody switched windows meanwhile); the golden capture covers those. Left for after deployment: focus and titles live, lock, launcher, an orrery restart.
- **6, deployed** 2026-12-16 10:39. Ten minutes of `raw/desktop-2026-12-16.jsonl`: one snapshot, 56 focus and 38 title changes from orrery, over five app ids and two contexts (`postal`, `config`); no service restarts; focus segments derived. Keyrate credits keys to the focused window again. Resolved without having seen a lock, a launcher or an orrery restart live: tests cover the null window and the reconnect. Raise an issue if one is recorded wrongly.
