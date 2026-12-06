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
    """Read up to n bytes with a timeout.

    Attempts to read exactly n bytes, but returns whatever data is
    available when the timeout expires. Returns an empty bytes object
    if no data is available.

    Args:
        reader: An asyncio.StreamReader instance
        n: Maximum number of bytes to read
        timeout: Timeout in seconds

    Returns:
        bytes: The data read, which may be less than n bytes

    Example:
        reader, writer = await open_serial_connection(url='/dev/ttyUSB0')
        data = await read_with_timeout(reader, 100, timeout=1.0)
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
