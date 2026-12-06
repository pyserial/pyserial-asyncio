#!/usr/bin/env python3
# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Write a line to a serial port with the streams API, and read a line back.

Usage: python streams_hello.py [PORT]

Try it without hardware with the loop:// URL, which echoes what is written.
"""

from __future__ import annotations

import asyncio
import sys

import serial_asyncio


async def main(port: str) -> None:
    reader, writer = await serial_asyncio.open_serial_connection(url=port, baudrate=115200)

    writer.write(b"Hello, World!\n")
    await writer.drain()

    # Serial ports never signal end-of-file, so always bound a read that may
    # never be satisfied.
    line = await asyncio.wait_for(reader.readline(), timeout=5.0)
    print("received", line)

    writer.close()
    await writer.wait_closed()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyUSB0"))
