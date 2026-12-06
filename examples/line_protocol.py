#!/usr/bin/env python3
# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Split incoming data into lines, and pass your own objects to a protocol.

Usage: python line_protocol.py [PORT]

data_received() is called with whatever bytes have arrived, which may be part
of a line or several lines. This protocol buffers the bytes and calls a
function for each complete line.

The protocol's constructor takes that function. create_serial_connection()
calls its protocol factory with no arguments, so wrap the constructor in a
lambda, or use functools.partial, to pass arguments to it.

Try it without hardware with the loop:// URL, which echoes what is written.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Callable

import serial_asyncio


class LineProtocol(asyncio.Protocol):
    """Call on_line with each line received, without its line ending."""

    def __init__(self, on_line: Callable[[str], None], *, encoding: str = "utf-8") -> None:
        self._on_line = on_line
        self._encoding = encoding
        self._buffer = bytearray()
        self.transport: asyncio.Transport | None = None
        self.closed = asyncio.get_running_loop().create_future()

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        assert isinstance(transport, asyncio.Transport)
        self.transport = transport

    def data_received(self, data: bytes) -> None:
        self._buffer += data
        while (end := self._buffer.find(b"\n")) >= 0:
            line = self._buffer[:end].rstrip(b"\r")
            del self._buffer[: end + 1]
            self._on_line(line.decode(self._encoding, errors="replace"))

    def connection_lost(self, exc: Exception | None) -> None:
        self.closed.set_result(exc)


async def main(port: str) -> list[str]:
    # A queue hands lines from the protocol's callbacks to this coroutine.
    received: asyncio.Queue[str] = asyncio.Queue()

    # The factory is called with no arguments, so a lambda passes ours.
    transport, protocol = await serial_asyncio.create_serial_connection(
        lambda: LineProtocol(received.put_nowait), port, baudrate=115200
    )
    # Write with the returned transport. The protocol's connection_made() has
    # not been called yet: the event loop calls it soon after this returns.
    transport.write(b"one\ntwo\nthree\n")

    async with asyncio.timeout(5.0):
        lines = [await received.get() for _ in range(3)]
    print(lines)

    transport.close()
    await protocol.closed
    return lines


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyUSB0"))
