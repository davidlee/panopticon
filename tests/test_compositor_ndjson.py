"""The shared subscribe-and-read-lines stream, over a fake AF_UNIX server (IMP-007)."""

from __future__ import annotations

import asyncio
import json

import pytest

from panopticon.compositor.ndjson import frames, probe

_REQUEST = b'{"cmd":"subscribe"}\n'
_REFUSAL = b'{"ok":false,"err":"unknown-command","message":"no such command: subscribe"}\n'


async def _against(tmp_path, sent: bytes, act, *, hang: bool = False):
    """Run ``act(sock)`` against a server that answers one request with ``sent``."""
    release = asyncio.Event()
    requests: list[bytes] = []

    async def handler(reader, writer):
        requests.append(await reader.readline())
        writer.write(sent)
        await writer.drain()
        if hang:
            await release.wait()
        writer.close()

    sock = str(tmp_path / "wm.sock")
    async with await asyncio.start_unix_server(handler, path=sock):
        try:
            return await act(sock), requests
        finally:
            release.set()


async def _collect(sock: str) -> list[dict]:
    return [event async for event in frames(sock, _REQUEST)]


async def test_sends_the_request_and_yields_each_line_skipping_blank_ones(tmp_path):
    events, requests = await _against(tmp_path, b'{"event":"a"}\n\n{"event":"b"}\n', _collect)
    assert requests == [_REQUEST]
    assert events == [{"event": "a"}, {"event": "b"}]


async def test_immediate_end_of_file_yields_nothing(tmp_path):
    assert (await _against(tmp_path, b"", _collect))[0] == []


async def test_a_last_line_cut_short_is_an_end_of_file(tmp_path):
    events, _ = await _against(tmp_path, b'{"event":"a"}\n{"event":"b","wind', _collect)
    assert events == [{"event": "a"}]


async def test_a_line_longer_than_asyncios_default_limit_is_read(tmp_path):
    long = {"event": "snapshot", "windows": ["x" * 100_000]}
    events, _ = await _against(tmp_path, json.dumps(long).encode() + b"\n", _collect)
    assert events == [long]


@pytest.mark.parametrize("reply", [_REFUSAL, b"[]\n"])
async def test_a_reply_that_is_no_event_raises_with_the_reply(tmp_path, reply):
    with pytest.raises(ConnectionError) as exc:
        await _against(tmp_path, reply, _collect)
    assert reply.decode().strip() in str(exc.value)


async def test_silence_times_out(tmp_path):
    async def act(sock):
        return [e async for e in frames(sock, _REQUEST, connect_timeout=0.05)]

    with pytest.raises(TimeoutError):
        await _against(tmp_path, b"", act, hang=True)


async def test_probe_is_true_once_an_event_arrives_and_leaves_the_stream(tmp_path):
    async def act(sock):
        return await probe(sock, _REQUEST)

    reachable, _ = await _against(tmp_path, b'{"event":"a"}\n', act, hang=True)
    assert reachable is True


@pytest.mark.parametrize("reply", [_REFUSAL, b""])
async def test_probe_raises_without_an_event(tmp_path, reply):
    async def act(sock):
        return await probe(sock, _REQUEST)

    with pytest.raises(ConnectionError):
        await _against(tmp_path, reply, act)
