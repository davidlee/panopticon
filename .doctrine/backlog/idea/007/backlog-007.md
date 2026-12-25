# IDE-007: Let Orrery identify Firefox windows with or without Foxmacs

<!-- Backlog item body — context, detail, links. The structured, queried fields
     live in the sister `backlog-NNN.toml`; this prose is free-form and is never
     structurally parsed (the storage rule). -->

Orrery should be able to raise the Firefox window selected through either
picker without requiring Foxmacs. Ideally the same setup also works with
Foxmacs installed for EWM. Leave the pairing mechanism open.

Explore whether Panopticon can supply the existing `[ff:<window_id>] ` prefix
when absent and respect an existing tag. A missing tag may just mean Foxmacs
has yet to write it, especially immediately after history-select opens a
window. How should two extensions coexist across startup, reload and removal?
What happens to unrelated prefixes and ambiguous IDs across Firefox processes?

See IMP-008's disposable-profile probe. Replacing and clearing a prefix lost
the previous label. Independent writers still need a live test. Preserve
unique compositor matching and seat-focus verification in Orrery.

## 2026-12-26: the host names marked windows by an attribute (orrery IMP-248)

Orrery's DEC-497 rules that a title marker is a handshake and never a
standing identity. The host now does the handshake
(`panopticon/firefox_host/handshake.py`): on each `tabs`, `focus-tab` and
`history-select` reply it finds the window with its parent's pid whose title
starts with `[ff:N] ` and writes `panopticon/window=<window_handle>` to it.
No extension change.

Still open here:

- the marker still comes from Foxmacs. Without it no attribute is written;
- a window gets its attribute at the first listing after it opens. Writing at
  creation needs the extension to report new windows to the host;
- `history-select --new-window` can reply before Foxmacs writes the prefix.
