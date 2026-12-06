# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
# (C) 2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""I/O for ports the event loop cannot watch, using a reader thread and a writer thread."""

from __future__ import annotations

import asyncio
import contextlib
import queue
import threading
from collections.abc import Callable
from typing import Any

import serial

from serial_asyncio._io._base import OUTPUT_ERRORS, IOClient, SerialIO

MAX_READ_SIZE = 4096

# How long a blocking read waits before the reader thread checks whether it
# should stop. Data is delivered as soon as it arrives; this only bounds how
# long stopping takes for ports without cancel_read(), such as socket://.
READ_TIMEOUT = 0.1

# How long close() waits for the threads to finish before closing the port
# anyway, which makes any blocked call fail.
JOIN_TIMEOUT = 2.0

# Errors that end a thread's blocking call on the port.
_PORT_ERRORS = (serial.SerialException, OSError, ValueError)


class ThreadedIO(SerialIO):
    """Does blocking reads and writes on threads, and hands the results to the event loop.

    The reader thread reads continuously while reading is enabled, and
    passes data to the event loop with call_soon_threadsafe(). The writer
    thread writes one chunk at a time. The chunk counts as pending until the
    port has accepted all of it, so flow control and drain() see real
    progress.
    """

    def __init__(self, loop: asyncio.AbstractEventLoop, serial_instance: serial.Serial, client: IOClient) -> None:
        super().__init__(loop, serial_instance, client)
        # Blocking I/O, with a read timeout so that the reader can notice it should stop.
        serial_instance.timeout = READ_TIMEOUT
        with contextlib.suppress(NotImplementedError):
            serial_instance.write_timeout = None

        self._stopping = False

        self._reading = False
        self._read_enabled = threading.Event()
        self._held: list[bytes] = []  # Data read while reading was paused
        # Counts calls to clear_input(), so that data read before a call is dropped.
        self._input_generation = 0

        self._writing = False
        self._in_flight: bytes | None = None
        self._write_failed = False
        self._write_queue: queue.SimpleQueue[bytes | None] = queue.SimpleQueue()
        self._write_done = asyncio.Event()

        port = serial_instance.name or serial_instance.port
        self._reader = threading.Thread(target=self._read_loop, name=f"serial_asyncio reader {port}", daemon=True)
        self._writer = threading.Thread(target=self._write_loop, name=f"serial_asyncio writer {port}", daemon=True)
        self._reader.start()
        self._writer.start()

    # -- Calls from threads to the event loop

    def _post(self, callback: Callable[..., None], *args: Any) -> None:
        """Run callback on the event loop thread, unless the loop has gone."""
        with contextlib.suppress(RuntimeError):  # The event loop is closed
            self._loop.call_soon_threadsafe(callback, *args)

    # -- Reading

    def start_reading(self) -> None:
        if not self._reading:
            self._reading = True
            if self._held:
                self._loop.call_soon(self._deliver_held)
            self._read_enabled.set()

    def stop_reading(self) -> None:
        self._reading = False
        self._read_enabled.clear()

    def _read_loop(self) -> None:
        while True:
            self._read_enabled.wait()
            if self._stopping:
                return
            generation = self._input_generation
            try:
                data = self._serial.read(1)
                if data:
                    waiting = self._serial.in_waiting
                    if waiting:
                        data += self._serial.read(min(waiting, MAX_READ_SIZE))
            except _PORT_ERRORS as exc:
                if not self._stopping:
                    self._post(self._read_failed, exc)
                return
            if data:
                self._post(self._deliver, generation, data)

    def _deliver(self, generation: int, data: bytes) -> None:
        if self._stopping or generation != self._input_generation:
            return
        if self._reading and not self._held:
            self._client._io_data_received(data)
        else:
            self._held.append(data)

    def _deliver_held(self) -> None:
        while self._held and self._reading and not self._stopping:
            self._client._io_data_received(self._held.pop(0))

    def clear_input(self) -> None:
        self._input_generation += 1
        self._held.clear()
        super().clear_input()

    def _read_failed(self, exc: Exception) -> None:
        if not self._stopping:
            self._client._io_read_failed(exc)

    # -- Writing

    def write(self, data: bytes) -> int:
        if self._write_failed:
            raise serial.SerialException("an earlier write to the serial port failed")
        if self._in_flight is not None or self._stopping:
            return 0
        self._in_flight = bytes(data)
        self._write_done.clear()
        self._write_queue.put(self._in_flight)
        return len(data)

    def pending_size(self) -> int:
        return 0 if self._in_flight is None else len(self._in_flight)

    def start_writing(self) -> None:
        if not self._writing:
            self._writing = True
            if self._in_flight is None:
                self._loop.call_soon(self._notify_write_ready)

    def stop_writing(self) -> None:
        self._writing = False

    def _notify_write_ready(self) -> None:
        if self._writing and self._in_flight is None and not self._stopping:
            self._client._io_write_ready()

    def _write_loop(self) -> None:
        while True:
            data = self._write_queue.get()
            if data is None:
                return
            try:
                self._serial.write(data)
            except _PORT_ERRORS as exc:
                self._post(self._write_finished, exc)
                return
            self._post(self._write_finished, None)

    def _write_finished(self, exc: Exception | None) -> None:
        self._in_flight = None
        self._write_done.set()
        if self._stopping:
            return
        if exc is not None:
            self._write_failed = True
            self._client._fatal_error(exc, 'Fatal write error on serial transport')
            return
        # Always tell the transport: it may have more to write, may be waiting
        # to resume the protocol, or may be closing once everything has gone.
        self._client._io_write_ready()

    # -- Closing

    def discard_output(self) -> None:
        cancel_write = getattr(self._serial, "cancel_write", None)
        if cancel_write is not None:
            with contextlib.suppress(*OUTPUT_ERRORS):
                cancel_write()
        super().discard_output()

    async def close(self, *, drain: bool) -> None:
        self.stop_reading()
        self.stop_writing()
        if drain and self._in_flight is not None:
            await self._write_done.wait()
        self._stopping = True
        self._read_enabled.set()  # Wake the reader if it is paused, so that it can stop
        cancel_read = getattr(self._serial, "cancel_read", None)
        if cancel_read is not None:
            with contextlib.suppress(*_PORT_ERRORS):
                cancel_read()
        self._write_queue.put(None)
        if drain:
            with contextlib.suppress(*OUTPUT_ERRORS):
                await self._run_in_executor(self._serial.flush)
        await self._run_in_executor(self._join_threads)
        await self._run_in_executor(self._serial.close)

    def _join_threads(self) -> None:
        for thread in (self._reader, self._writer):
            thread.join(JOIN_TIMEOUT)
