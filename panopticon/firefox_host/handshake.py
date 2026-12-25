"""Name this browser's windows in orrery by an attribute.

Firefox's windows share one pid, so orrery cannot tell them apart by process.
Foxmacs writes ``[ff:N] `` at the start of each window's title. The host reads
that marker once, to find the window, and writes the picker's window handle to
it under ``panopticon/window``. Consumers then name the window by the
attribute and parse no title (orrery DEC-497).

A handle is random per native port, so no two browsers share one, and a handle
that outlives its port matches nothing. Titles are read here and go nowhere.
"""

import asyncio
import json
import os

KEY = "panopticon/window"
_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, TimeoutError)


def handles(data):
    """Browser window id to handle, from tab rows or from one selection."""
    rows = data if isinstance(data, list) else [data]
    return {
        row["window_id"]: row["window_handle"]
        for row in rows
        if "window_id" in row and "window_handle" in row
    }


def links(windows, pid, handles):
    """Orrery window id to handle, for each window to write.

    A handle is linked when exactly one of PID's windows carries its marker;
    a page can print a marker, so two matches name no window.
    """
    result = {}
    for browser_id, handle in handles.items():
        marker = f"[ff:{browser_id}] "
        marked = [
            window
            for window in windows
            if window.get("pid") == pid and (window.get("title") or "").startswith(marker)
        ]
        if len(marked) == 1 and marked[0].get("attributes", {}).get(KEY) != handle:
            result[marked[0]["id"]] = handle
    return result


async def call(path, cmd, *args):
    reader, writer = await asyncio.open_unix_connection(path)
    try:
        writer.write(json.dumps(dict(cmd=cmd, args=args) if args else dict(cmd=cmd)).encode())
        writer.write(b"\n")
        await writer.drain()
        return json.loads(await reader.readline())["ok"]
    finally:
        writer.close()


async def link(data, pid):
    """Write each handle in DATA to its window. Never fails: the picker goes on."""
    try:
        path = os.environ["ORRERY_SOCKET"]
        wanted = handles(data)
        if not wanted:
            return
        async with asyncio.timeout(0.5):
            for window, handle in links(await call(path, "windows"), pid, wanted).items():
                await call(path, "set-window-attributes", "@" + window, json.dumps({KEY: handle}))
    except _ERRORS:
        pass
