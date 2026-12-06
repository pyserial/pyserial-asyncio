#!/usr/bin/env python3
# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Send AT commands to a modem and read their responses, using the streams API.

Usage: python at_commands.py [PORT]

A modem answers each command with zero or more lines of information, then a
final result: OK, or an error such as ERROR or +CME ERROR: 10. Many modems
also echo the command back. AtModem sends one command at a time, and collects
the lines until the final result.
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

import serial_asyncio


class AtError(Exception):
    """The modem answered a command with an error."""

    def __init__(self, result: str, lines: list[str]) -> None:
        super().__init__(result)
        self.result = result
        self.lines = lines


class AtModem:
    """A modem that takes AT commands over a serial port."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer
        # One command at a time: responses are matched to commands by order.
        self._lock = asyncio.Lock()

    @classmethod
    async def open(cls, url: str, **kwargs: Any) -> AtModem:
        reader, writer = await serial_asyncio.open_serial_connection(url=url, **kwargs)
        return cls(reader, writer)

    async def command(self, command: str, timeout: float = 5.0) -> list[str]:  # noqa: ASYNC109
        """Send a command and return the lines of its response, before the final OK.

        Raises:
            AtError: If the modem answers with an error.
            TimeoutError: If the modem gives no final result within timeout seconds.
        """
        async with self._lock:
            self._writer.write(command.encode("ascii") + b"\r")
            await self._writer.drain()
            lines: list[str] = []
            async with asyncio.timeout(timeout):
                while True:
                    raw = await self._reader.readline()
                    if not raw:
                        raise ConnectionError("the serial connection was lost")
                    line = raw.decode("ascii", errors="replace").strip()
                    if not line or line == command:  # A blank line, or the echoed command
                        continue
                    if line == "OK":
                        return lines
                    if line == "ERROR" or line.startswith(("+CME ERROR", "+CMS ERROR")):
                        raise AtError(line, lines)
                    lines.append(line)

    async def close(self) -> None:
        self._writer.close()
        await self._writer.wait_closed()


async def main(port: str) -> None:
    modem = await AtModem.open(port, baudrate=115200)
    try:
        await modem.command("AT")  # Check the modem is there
        for line in await modem.command("ATI"):  # Identify the modem
            print(line)
    finally:
        await modem.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyUSB0"))
