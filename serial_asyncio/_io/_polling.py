# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
# (C) 2015-2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""I/O for ports without a usable file descriptor, by polling the port from the event loop."""

from __future__ import annotations

import asyncio

import serial

from serial_asyncio._io._base import IOClient, SerialIO

MAX_READ_SIZE = 1024
POLL_INTERVAL = 0.0005
MAX_OUT_WAITING = 1024


class PollingIO(SerialIO):
    """Checks the port for input, and for room to write, on a timer."""

    def __init__(self, loop: asyncio.AbstractEventLoop, serial_instance: serial.Serial, client: IOClient) -> None:
        super().__init__(loop, serial_instance, client)
        self._read_handle: asyncio.Handle | None = None
        self._write_handle: asyncio.Handle | None = None

    def start_reading(self) -> None:
        if self._read_handle is None:
            self._read_handle = self._loop.call_later(POLL_INTERVAL, self._poll_read)

    def stop_reading(self) -> None:
        if self._read_handle is not None:
            self._read_handle.cancel()
            self._read_handle = None

    def _poll_read(self) -> None:
        self._read_handle = self._loop.call_later(POLL_INTERVAL, self._poll_read)
        try:
            waiting = self._serial.in_waiting
        except serial.SerialException as exc:
            self._client._fatal_error(exc, 'Fatal read error on serial transport')
            return
        if waiting:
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
        if self._write_handle is None:
            self._write_handle = self._loop.call_soon(self._poll_write)

    def stop_writing(self) -> None:
        if self._write_handle is not None:
            self._write_handle.cancel()
            self._write_handle = None

    def _poll_write(self) -> None:
        self._write_handle = self._loop.call_later(POLL_INTERVAL, self._poll_write)
        if not hasattr(self._serial, "out_waiting") or self._serial.out_waiting < MAX_OUT_WAITING:
            self._client._io_write_ready()
