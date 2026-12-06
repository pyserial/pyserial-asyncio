#!/usr/bin/env python3
# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Write a line to a serial port, print what comes back, and close on a newline.

Usage: python hello_serial.py [PORT]
"""

from __future__ import annotations

import asyncio
import sys

from serial_asyncio import SerialTransport, create_serial_connection

PORT = sys.argv[1] if len(sys.argv) > 1 else '/dev/ttyUSB0'


class Output(asyncio.Protocol):

    def __init__(self) -> None:
        super().__init__()
        self._transport: SerialTransport | None = None
        self.done = asyncio.Event()

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        assert isinstance(transport, SerialTransport)
        self._transport = transport
        print('port opened', transport)
        assert transport.serial is not None
        transport.serial.rts = False
        transport.write(b'Hello, World!\n')

    def data_received(self, data: bytes) -> None:
        print('data received', repr(data))
        if b'\n' in data and self._transport is not None:
            self._transport.close()

    def connection_lost(self, exc: Exception | None) -> None:
        print('port closed')
        self.done.set()

    def pause_writing(self) -> None:
        print('pause writing')
        if self._transport is not None:
            print(self._transport.get_write_buffer_size())

    def resume_writing(self) -> None:
        if self._transport is not None:
            print(self._transport.get_write_buffer_size())
        print('resume writing')

async def main() -> None:
    protocol = Output()
    await create_serial_connection(
        lambda: protocol,
        PORT,
        baudrate=115200
    )
    await protocol.done.wait()

asyncio.run(main())
