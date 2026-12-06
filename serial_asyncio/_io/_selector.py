# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
# (C) 2015-2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""I/O for ports with a file descriptor, using the event loop's add_reader() and add_writer()."""

from __future__ import annotations

import asyncio

import serial

from serial_asyncio._io._base import IOClient, SerialIO

MAX_READ_SIZE = 1024


class SelectorIO(SerialIO):
    """Reads and writes when the event loop reports the port's file descriptor is ready."""

    def __init__(self, loop: asyncio.AbstractEventLoop, serial_instance: serial.Serial, client: IOClient) -> None:
        super().__init__(loop, serial_instance, client)
        # Reads and writes happen only when the event loop reports the port is
        # ready, and must never block.
        serial_instance.timeout = 0
        serial_instance.write_timeout = 0
        self._fd: int = serial_instance.fileno()
        self._reading = False
        self._writing = False

    def start_reading(self) -> None:
        if not self._reading:
            self._loop.add_reader(self._fd, self._read_ready)
            self._reading = True

    def stop_reading(self) -> None:
        if self._reading:
            self._loop.remove_reader(self._fd)
            self._reading = False

    def _read_ready(self) -> None:
        try:
            data = self._serial.read(MAX_READ_SIZE)
        except serial.SerialException as exc:
            self._client._io_read_failed(exc)
        else:
            if data:
                self._client._io_data_received(data)

    def write(self, data: bytes) -> int:
        try:
            # Following io.RawIOBase, None means nothing could be written
            return self._serial.write(data) or 0
        except (BlockingIOError, InterruptedError):
            return 0

    def start_writing(self) -> None:
        if not self._writing:
            self._loop.add_writer(self._fd, self._client._io_write_ready)
            self._writing = True

    def stop_writing(self) -> None:
        if self._writing:
            self._loop.remove_writer(self._fd)
            self._writing = False
