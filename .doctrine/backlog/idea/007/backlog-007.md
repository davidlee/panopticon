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

## 2026-12-26: the extension marks and reports windows (0.3.4, unreleased)

Pairing chosen with the user: Panopticon writes the same `[ff:N] ` prefix as
Foxmacs on each normal, non-private window that lacks it. Two writers of one
text cannot undo each other, and nobody clears, which avoids the loss that
IMP-008's probe found. The extension reports each window at connection and at
creation (`picker-windows`); the host retries the handshake for two seconds
because orrery sees the title after Firefox sets it.

Tested: the host side (`tests/test_firefox_handshake.py`, `tests/test_picker.py`).
Not tested: the extension's code, which has no test harness. It needs a live
check, then 0.3.4 signed and installed:

- with Foxmacs: a new window gets its attribute without a tab listing, and
  its title holds one prefix;
- without Foxmacs: the same, from Panopticon's prefix alone;
- what a prefix does when the extension that set it is removed.

## 2026-12-26: live check with Foxmacs present

Host from b637472 deployed, extension 0.3.4 loaded temporarily.

- all five windows held `panopticon/window` and one prefix each;
- a window opened with `firefox --new-window` held its attribute 0.06 s after
  orrery first reported it (0.23 s after the command), with no tab listing;
- the handles matched those of a later `panopticon tabs`.

Still owed: the run without Foxmacs, removal of either extension, and 0.3.4
signed and installed.

## 2026-12-26: live check without Foxmacs; resolved

The user removed Foxmacs from the system configuration and now installs
extension 0.3.4 unsigned through nix, so no signing is owed. After a Firefox
restart:

- all six restored windows held `panopticon/window` and one prefix each, with
  no tab listing: Panopticon's own prefix, written on connection;
- a new window held its attribute 0.05 s after orrery first reported it, and
  its title still had one prefix two seconds later.

Not observed: removing an extension while Firefox runs. A restart drops every
prefix and Panopticon writes its own again on connection, so nothing depends
on the answer.
