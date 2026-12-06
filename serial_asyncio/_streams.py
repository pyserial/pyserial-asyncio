# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
# (C) 2015-2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Helpers for asyncio streams over serial connections."""

from __future__ import annotations

import asyncio


async def read_with_timeout(
    reader: asyncio.StreamReader,
    n: int,
    timeout: float,  # noqa: ASYNC109
) -> bytes:
    """Read up to n bytes, returning whatever has arrived when the timeout expires.

    ``reader.read(n)`` returns as soon as any data is available, and
    ``reader.readexactly(n)`` waits for all n bytes however long that takes.
    This keeps reading until n bytes have arrived or the timeout expires,
    and returns what has arrived either way.

    Example::

        reader, writer = await open_serial_connection(url="/dev/ttyUSB0")
        data = await read_with_timeout(reader, 100, timeout=1.0)

    Args:
        reader: The stream to read from.
        n: The most bytes to read.
        timeout: The longest time to wait, in seconds.

    Returns:
        Up to n bytes. Empty if nothing arrived in time, or if the stream
        ended.
    """
    loop = asyncio.get_running_loop()
    data = b''
    deadline = loop.time() + timeout
    while len(data) < n:
        remaining = deadline - loop.time()
        if remaining <= 0:
            break
        try:
            chunk = await asyncio.wait_for(reader.read(n - len(data)), timeout=remaining)
            if not chunk:
                break
            data += chunk
        except TimeoutError:
            break
    return data
