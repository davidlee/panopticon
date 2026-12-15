# IMP-007: orrery adapter: desktop focus from orrery's event stream

<!-- Backlog item body — context, detail, links. The structured, queried fields
     live in the sister `backlog-NNN.toml`; this prose is free-form and is never
     structurally parsed (the storage rule). -->

Raised 2026-12-16: orrery (window manager on the river compositor) is now the
daily session. Its SL-033 added an event stream to the control socket; the
contract is `~/dev/orrery/docs/control-socket.md` § The event stream. SL-033
names this adapter as a follow-up in this repository.

## Found

- `panopticon-desktop` crash-loops under orrery: `auto` finds no compositor it
  knows. Last desktop state: 2026-12-06 01:22.
- The running orrery (`stable`, 05b6d2d6) predates the stream and answers
  `subscribe` with `{"err":"unknown-command",…}`. A probe that accepts any
  first line would take that for a live stream.
- `focus` carries the whole window and its context, so no burst gate,
  coherence hold or window table is needed (contrast umbriel).

## Design

```
$ORRERY_SOCKET
   │ subscribe: focus, window_title, window_changed, context_renamed
   ▼
compositor/ndjson.py   connect, request, one dict per line   (shared with umbriel)
   ▼
orrery/projection.py   pure: the focused window and its context
   ▼
orrery/session.py      snapshot, then diff_state (shared) ──▶ run_watcher
```

| neutral field | orrery |
|---|---|
| `window_id`, `app_id`, `title` | the same fields of `focus.window`; the id is a string |
| `workspace` | `focus.context`: name, else position, else role (`pinned`, `pad`) |
| `pid`, `output` | omitted: the stream has neither |

- **Projection.** `snapshot.focus` and `focus` replace the state. `window_title`
  and `window_changed` apply only to the focused window's id, `context_renamed`
  only to the focused context's. Anything else is inert (the vocabulary is
  provisional).
- **Locked, or a launcher has the keyboard:** `window` is null, so the segment
  closes. Neither counts as use of the last window.
- **Shared line stream.** Extract umbriel's `frames`/`probe` to
  `compositor/ndjson.py`, the request a parameter; umbriel's suites stay green
  unchanged. Added there: a first line without `event` raises with the reply; a
  last line cut short is an end of file; the line limit rises from asyncio's
  64 KiB, which a snapshot of many windows could pass. Niri keeps its own (ack).
- **Detection.** `--compositor orrery`; `auto` probes it last (niri, sway,
  umbriel, orrery). Only `$ORRERY_SOCKET`, which the user manager has.

## Accepted limits

- An unnamed context is labelled by its position when focus last changed;
  positions shift as contexts open, close and change places.
- Labels can coincide: two pads are both `pad`, and a context can be named `1`.
- If the focused window loses its only context but keeps the keyboard (rare), its
  segment goes on under the previous workspace.

## Steps

In [plan.md](plan.md), with progress and notes.
