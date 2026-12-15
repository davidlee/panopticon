# Orrery golden capture: provenance

| fixture | orrery | contents |
|---|---|---|
| `capture-0.ndjson` | `e9d11fa3` (2026-12-16) | the adapter's own subscription, byte-verbatim, from the snapshot to `stopping` |

Recorded on a headless river with orrery's integration fixtures, so titles and
context names are made up. The script: open `red`; name the context `alpha`;
switch to a new context `beta`; open `blue`, then `green`, which retitles itself
`lime`; switch to `alpha`; carry `red` to `beta`; close it; stop. No lock or
launcher: those are covered by built events.

To capture again, in orrery's dev shell, from a clean checkout of orrery:

```sh
P=~/dev/panopticon
CAPTURE_OUT=$P/tests/fixtures/orrery/capture-0.ndjson \
CAPTURE_PY=$P/tests/fixtures/orrery/record.py CAPTURE_PYTHON=$P/.venv/bin/python PYTHONPATH=$P \
CL_SOURCE_REGISTRY="$PWD/:$PWD/vendor//" ORRERY_RUN=$(command -v orrery-run) SHELL=$(command -v sh) \
  sbcl --noinform --non-interactive --load $P/tests/fixtures/orrery/capture.lisp
```

Remove the old `capture-0.ndjson` first: the driver waits on the file's last line.
