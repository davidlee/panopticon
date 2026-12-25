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
        if isinstance(row, dict)
        and type(row.get("window_id")) is int
        and isinstance(row.get("window_handle"), str)
    }


def links(windows, pid, handles):
    """Orrery window id to handle, for each handle whose window is found.

    A window is found when exactly one of PID's windows carries the handle's
    marker; a page can print a marker, so two matches name no window.
    """
    result = {}
    for browser_id, handle in handles.items():
        marker = f"[ff:{browser_id}] "
        marked = [
            window
            for window in windows
            if window.get("pid") == pid and (window.get("title") or "").startswith(marker)
        ]
        if len(marked) == 1:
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


async def link(data, pid, attempts=1, pause=0.2):
    """Write each handle in DATA to its window. Never fails: the picker goes on.

    Orrery learns of a marker some time after Firefox sets it, so a caller
    that reports a new window asks for several ATTEMPTS, PAUSE seconds apart.
    """
    try:
        path = os.environ["ORRERY_SOCKET"]
        wanted = handles(data)
        for attempt in range(attempts if wanted else 0):
            if attempt:
                await asyncio.sleep(pause)
            async with asyncio.timeout(0.5):
                windows = await call(path, "windows")
                found = links(windows, pid, wanted)
                held = {window["id"]: window.get("attributes", {}).get(KEY) for window in windows}
                for window, handle in found.items():
                    if held[window] != handle:
                        payload = json.dumps({KEY: handle})
                        await call(path, "set-window-attributes", "@" + window, payload)
            if len(found) == len(wanted):
                return
    except _ERRORS:
        pass
