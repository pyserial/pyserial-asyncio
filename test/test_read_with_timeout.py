# This file is part of pySerial-asyncio - Cross platform serial port support for Python
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Tests for read_with_timeout(), from #110."""

from __future__ import annotations

import asyncio
import time

from serial_asyncio import read_with_timeout


class DummyStreamReader:
    def __init__(self, data: bytes, delay: float = 0) -> None:
        self._data = data
        self._delay = delay
        self._index = 0

    async def read(self, n: int) -> bytes:
        await asyncio.sleep(self._delay)
        # Hand out one byte per read, like a slow serial line. A real
        # StreamReader.read(n) returns whatever is buffered, up to n bytes.
        chunk = self._data[self._index : self._index + 1]
        self._index += len(chunk)
        return chunk


def _reader(data: bytes, delay: float = 0) -> asyncio.StreamReader:
    return DummyStreamReader(data, delay)  # type: ignore[return-value]


async def test_reads_all_bytes_before_timeout() -> None:
    assert await read_with_timeout(_reader(b"abcdef"), 6, 0.1) == b"abcdef"


async def test_reads_partial_bytes_due_to_timeout() -> None:
    start = time.monotonic()
    result = await read_with_timeout(_reader(b"abcdef", delay=0.01), 6, 0.03)
    assert len(result) < 6
    assert time.monotonic() - start <= 0.1


async def test_returns_empty_if_timeout_immediate() -> None:
    assert await read_with_timeout(_reader(b"abcdef"), 6, 0) == b""


async def test_reads_until_n_bytes() -> None:
    assert await read_with_timeout(_reader(b"abcdef"), 3, 0.1) == b"abc"


async def test_handles_stream_end() -> None:
    assert await read_with_timeout(_reader(b""), 5, 0.1) == b""
