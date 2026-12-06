# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
# (C) 2015-2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""The interface between SerialTransport and the backends that do its I/O."""

from __future__ import annotations

import abc
import asyncio
import contextlib
import os
from collections.abc import Callable
from typing import Protocol

import serial

# Errors from Serial.flush() and Serial.reset_output_buffer(), which may happen
# if the serial device was hot-unplugged.
if os.name == "nt":
    OUTPUT_ERRORS: tuple[type[BaseException], ...] = (serial.SerialException,)
else:
    import termios

    OUTPUT_ERRORS = (termios.error, serial.SerialException)


class IOClient(Protocol):
    """The transport, as seen by its backend. Backends call it on the event loop thread."""

    def _io_data_received(self, data: bytes) -> None:
        """Bytes arrived from the port."""

    def _io_read_failed(self, exc: Exception) -> None:
        """Reading from the port failed."""

    def _io_write_ready(self) -> None:
        """The backend can accept more data to write."""

    def _fatal_error(self, exc: Exception, message: str = ...) -> None:
        """An error the transport cannot recover from."""


class SerialIO(abc.ABC):
    """Moves bytes between a serial port and a SerialTransport.

    The transport keeps the protocol-facing state: the write buffer, flow
    control and the lifecycle. A backend only reads and writes the port, and
    calls the transport back when data arrives or it can write more.
    """

    def __init__(self, loop: asyncio.AbstractEventLoop, serial_instance: serial.Serial, client: IOClient) -> None:
        self._loop = loop
        self._serial = serial_instance
        self._client = client

    @abc.abstractmethod
    def start_reading(self) -> None:
        """Start passing received data to the client. Does nothing if already reading."""

    @abc.abstractmethod
    def stop_reading(self) -> None:
        """Stop passing received data to the client. Does nothing if not reading."""

    @abc.abstractmethod
    def write(self, data: bytes) -> int:
        """Start writing data without blocking, and return how many bytes were accepted.

        Accepted bytes may still be on their way to the port; pending_size()
        counts them until they have gone.

        Raises serial.SerialException if the port fails.
        """

    def pending_size(self) -> int:
        """The number of accepted bytes that have not yet been written to the port."""
        return 0

    @abc.abstractmethod
    def start_writing(self) -> None:
        """Call the client's _io_write_ready() whenever more data can be written."""

    @abc.abstractmethod
    def stop_writing(self) -> None:
        """Stop calling the client's _io_write_ready()."""

    def clear_input(self) -> None:
        """Discard input that has been received but not yet passed to the client."""
        self._serial.reset_input_buffer()

    def discard_output(self) -> None:
        """Discard output that has not been sent yet, ending any wait for it to drain.

        Safe to call while close() is running.
        """
        with contextlib.suppress(*OUTPUT_ERRORS):
            self._serial.reset_output_buffer()

    async def drain(self) -> None:
        """Wait until the port's own output buffer has been sent (Serial.flush())."""
        with contextlib.suppress(*OUTPUT_ERRORS):
            await self._run_in_executor(self._serial.flush)

    async def close(self, *, drain: bool) -> None:
        """Stop all I/O and close the port, first waiting for output to drain if drain is true."""
        self.stop_reading()
        self.stop_writing()
        if drain:
            await self.drain()
        await self._run_in_executor(self._serial.close)

    async def _run_in_executor(self, func: Callable[[], None]) -> None:
        """Run func in the default executor, or synchronously if the executor is stopped."""
        try:
            future = self._loop.run_in_executor(None, func)
        except RuntimeError:
            # This error is seen only when the event loop is shutting down and the
            # executor has already been shut down first. Since the cleanup methods are
            # usually fast and the loop is stopping anyways, we have no choice but to
            # run them synchronously.
            func()
        else:
            await future
