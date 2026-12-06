#!/usr/bin/env python3
# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Write a line to a serial port with a protocol, print what comes back, and close.

Usage: python hello_serial.py [PORT]

Try it without hardware with the loop:// URL, which echoes what is written.
"""

from __future__ import annotations

import asyncio
import sys

import serial_asyncio


class Hello(asyncio.Protocol):
    """Send a greeting, print everything received, and close after the first newline."""

    def __init__(self) -> None:
        self.transport: serial_asyncio.SerialTransport | None = None
        self.closed = asyncio.get_running_loop().create_future()

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        assert isinstance(transport, serial_asyncio.SerialTransport)
        self.transport = transport
        print("port opened", transport.serial)
        transport.write(b"Hello, World!\n")

    def data_received(self, data: bytes) -> None:
        print("data received", data)
        if b"\n" in data and self.transport is not None:
            self.transport.close()

    def connection_lost(self, exc: Exception | None) -> None:
        print("port closed")
        self.closed.set_result(exc)


async def main(port: str) -> None:
    _, protocol = await serial_asyncio.create_serial_connection(Hello, port, baudrate=115200)
    await protocol.closed


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyUSB0"))
