# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
# (C) 2015-2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""The asyncio transport for serial ports."""

from __future__ import annotations

import asyncio
import contextlib
import os
from collections.abc import Callable
from typing import Any

import serial

# Errors from Serial.flush() which may happen if the serial device was hot-unplugged.
if os.name == "nt":
    _FLUSH_ERRORS: tuple[type[BaseException], ...] = (serial.SerialException,)
else:
    import termios

    _FLUSH_ERRORS = (termios.error,)


class SerialTransport(asyncio.Transport):
    """An asyncio transport model of a serial communication channel.

    A transport class is an abstraction of a communication channel.
    This allows protocol implementations to be developed against the
    transport abstraction without needing to know the details of the
    underlying channel, such as whether it is a pipe, a socket, or
    indeed a serial port.


    You generally won't instantiate a transport yourself; instead, you
    will call `create_serial_connection` which will create the
    transport and try to initiate the underlying communication channel,
    calling you back when it succeeds.
    """

    def __init__(self, protocol: asyncio.Protocol, serial_instance: serial.Serial) -> None:
        super().__init__()
        self._loop = asyncio.get_running_loop()
        self._protocol = protocol
        self._serial = serial_instance
        self._closing = False
        # The task that closes the port and calls connection_lost(), once scheduled.
        # Holding it keeps it from being garbage collected before it finishes.
        self._connection_lost_task: asyncio.Task[None] | None = None
        # Set by abort(): discard unsent output rather than wait for it to drain.
        self._discard_output = False
        self._protocol_paused = False
        self._max_read_size = 1024
        self._write_buffer: list[bytes | bytearray | memoryview] = []
        self._set_write_buffer_limits()
        # With a file descriptor these flag whether a reader/writer is registered with
        # the event loop; without one they hold the handle of the scheduled polling callback.
        self._has_reader: bool | asyncio.Handle = False
        self._has_writer: bool | asyncio.Handle = False
        self._poll_wait_time = 0.0005
        self._max_out_waiting = 1024

        # Use the event loop's add_reader()/add_writer() with the port's file
        # descriptor where there is one. Windows event loops cannot watch
        # serial handles, and the Proactor loop has no add_reader() at all, so
        # poll there even when fileno() works, as it does for socket://.
        self._has_fileno = False
        if os.name != "nt":
            try:
                self._serial.fileno()
                self._has_fileno = True
            except OSError:  # io.UnsupportedOperation, e.g. URL handlers such as loop://
                pass

        # Asynchronous I/O requires non-blocking devices
        self._serial.timeout = 0
        # Best effort: not supported by all Serial implementations, e.g. rfc2217://
        with contextlib.suppress(NotImplementedError):
            self._serial.write_timeout = 0

        # These two callbacks will be enqueued in a FIFO queue by asyncio
        self._loop.call_soon(protocol.connection_made, self)
        self._loop.call_soon(self._ensure_reader)

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        """The asyncio event loop used by this SerialTransport."""
        return self._loop

    @property
    def serial(self) -> serial.Serial | None:
        """The underlying Serial instance.

        Equivalent to get_extra_info("serial")
        """
        return self._serial

    def get_extra_info(self, name: str, default: Any = None) -> Any:
        """Get optional transport information.

        Currently only "serial" is available.
        """
        if name == "serial":
            return self._serial
        return default

    def clear_read_buffer(self) -> None:
        """Clear the underlying serial read buffer.

        Discards any data that has been received but not yet read.
        Useful for resetting state when dealing with noisy serial devices.
        """
        if self._serial is not None:
            self._serial.reset_input_buffer()

    def __repr__(self) -> str:
        return f'{self.__class__.__name__}({self.loop}, {self._protocol}, {self.serial})'

    def is_closing(self) -> bool:
        """Return True if the transport is closing or closed."""
        return self._closing

    def close(self) -> None:
        """Close the transport gracefully.

        Any buffered data will be written asynchronously. No more data
        will be received and further writes will be silently ignored.
        After all buffered data is flushed, the protocol's
        connection_lost() method will be called with None as its
        argument.
        """
        if not self._closing:
            self._close(None)

    def _read_ready(self) -> None:
        try:
            data = self._serial.read(self._max_read_size)
        except serial.SerialException as e:
            self._close(exc=e)
        else:
            if data:
                self._protocol.data_received(data)

    def write(self, data: bytes | bytearray | memoryview) -> None:
        """Write some data to the transport.

        This method does not block; it buffers the data and arranges
        for it to be sent out asynchronously.  Writes made after the
        transport has been closed will be ignored.

        Uses eager writes optimization: when the buffer is empty, attempts
        to write immediately before falling back to async writes.
        """
        if self._closing:
            return

        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError('data argument must be a bytes-like object')
        if not data:
            return
        # The caller may reuse mutable buffers before the writer callback runs.
        data = bytes(data)

        if self.get_write_buffer_size() == 0:
            # Eager write: try to write immediately
            try:
                # Following io.RawIOBase, None means nothing could be written
                n = self._serial.write(data) or 0
            except (BlockingIOError, InterruptedError):
                n = 0
            except serial.SerialException as exc:
                self._fatal_error(exc, 'Fatal write error on serial transport')
                return

            if n == len(data):
                # All data written immediately, no need for async writer
                return

            if n > 0:
                data = data[n:]

            # Partial or no write - buffer the rest and schedule async writer
            self._write_buffer.append(data)
            self._ensure_writer()
        else:
            # Already have buffered data, just append
            self._write_buffer.append(data)

        self._maybe_pause_protocol()

    def can_write_eof(self) -> bool:
        """Serial ports do not support the concept of end-of-file.

        Always returns False.
        """
        return False

    def pause_reading(self) -> None:
        """Pause the receiving end of the transport.

        No data will be passed to the protocol's data_received() method
        until resume_reading() is called.
        """
        self._remove_reader()

    def resume_reading(self) -> None:
        """Resume the receiving end of the transport.

        Incoming data will be passed to the protocol's data_received()
        method until pause_reading() is called.
        """
        self._ensure_reader()

    def set_write_buffer_limits(self, high: int | None = None, low: int | None = None) -> None:
        """Set the high- and low-water limits for write flow control.

        These two values control when the protocol's
        pause_writing()and resume_writing() methods are called. If
        specified, the low-water limit must be less than or equal to
        the high-water limit. Neither high nor low can be negative.
        """
        self._set_write_buffer_limits(high=high, low=low)
        self._maybe_pause_protocol()

    def get_write_buffer_size(self) -> int:
        """The number of bytes in the write buffer.

        This buffer is unbounded, so the result may be larger than the
        the high water mark.
        """
        return sum(map(len, self._write_buffer))

    def write_eof(self) -> None:
        raise NotImplementedError("Serial connections do not support end-of-file")

    def abort(self) -> None:
        """Close the transport immediately.

        Pending operations will not be given opportunity to complete,
        and buffered data will be lost. No more data will be received
        and further writes will be ignored.  The protocol's
        connection_lost() method will eventually be called.
        """
        self._abort(None)

    def get_protocol(self) -> asyncio.BaseProtocol:
        """Return the current protocol."""
        return self._protocol

    def set_protocol(self, protocol: asyncio.BaseProtocol) -> None:
        """Set a new protocol."""
        self._protocol = protocol  # type: ignore[assignment]

    def flush(self) -> None:
        """Clear output buffer and stop any more data being written."""
        self._remove_writer()
        self._write_buffer.clear()
        self._maybe_resume_protocol()

    def _maybe_pause_protocol(self) -> None:
        """To be called whenever the write-buffer size increases.

        Tests the current write-buffer size against the high water
        mark configured for this transport. If the high water mark is
        exceeded, the protocol is instructed to pause_writing().
        """
        if self.get_write_buffer_size() <= self._high_water:
            return
        if not self._protocol_paused:
            self._protocol_paused = True
            try:
                self._protocol.pause_writing()
            except Exception as exc:
                self._loop.call_exception_handler({
                    'message': 'protocol.pause_writing() failed',
                    'exception': exc,
                    'transport': self,
                    'protocol': self._protocol,
                })

    def _maybe_resume_protocol(self) -> None:
        """To be called whenever the write-buffer size decreases.

        Tests the current write-buffer size against the low water
        mark configured for this transport. If the write-buffer
        size is below the low water mark, the protocol is
        instructed that is can resume_writing().
        """
        if (self._protocol_paused and
                self.get_write_buffer_size() <= self._low_water):
            self._protocol_paused = False
            try:
                self._protocol.resume_writing()
            except Exception as exc:
                self._loop.call_exception_handler({
                    'message': 'protocol.resume_writing() failed',
                    'exception': exc,
                    'transport': self,
                    'protocol': self._protocol,
                })

    def _write_ready(self) -> None:
        """Asynchronously write buffered data.

        This method is called back asynchronously as a writer
        registered with the asyncio event-loop against the
        underlying file descriptor for the serial port.

        Should the write-buffer become empty if this method
        is invoked while the transport is closing, the protocol's
        connection_lost() method will be called with None as its
        argument.
        """
        data = b''.join(self._write_buffer)
        assert data, 'Write buffer should not be empty'

        self._write_buffer.clear()

        try:
            n = self._serial.write(data) or 0
        except (BlockingIOError, InterruptedError):
            self._write_buffer.append(data)
        except serial.SerialException as exc:
            self._fatal_error(exc, 'Fatal write error on serial transport')
        else:
            if n == len(data):
                assert self._flushed()
                self._remove_writer()
                self._maybe_resume_protocol()  # May cause further writes
                # _write_ready may have been invoked by the event loop
                # after the transport was closed, as part of the ongoing
                # process of flushing buffered data. If the buffer
                # is now empty, we can close the connection
                if self._closing and self._flushed():
                    self._close()
                return

            assert 0 <= n < len(data)
            data = data[n:]
            self._write_buffer.append(data)  # Try again later
            self._maybe_resume_protocol()
            assert self._has_writer

    def _poll_read(self) -> None:
        if self._has_reader and not self._closing:
            try:
                self._has_reader = self._loop.call_later(self._poll_wait_time, self._poll_read)
                if self._serial.in_waiting:
                    self._read_ready()
            except serial.SerialException as exc:
                self._fatal_error(exc, 'Fatal write error on serial transport')

    def _ensure_reader(self) -> None:
        if not self._has_reader and not self._closing:
            if not self._has_fileno:
                self._has_reader = self._loop.call_later(self._poll_wait_time, self._poll_read)
            else:
                self._loop.add_reader(self._serial.fileno(), self._read_ready)
                self._has_reader = True

    def _remove_reader(self) -> None:
        if self._has_reader:
            if isinstance(self._has_reader, asyncio.Handle):
                self._has_reader.cancel()
            else:
                self._loop.remove_reader(self._serial.fileno())
        self._has_reader = False

    def _poll_write(self) -> None:
        if self._has_writer and not self._closing:
            self._has_writer = self._loop.call_later(self._poll_wait_time, self._poll_write)
            if not hasattr(self._serial, "out_waiting") or self._serial.out_waiting < self._max_out_waiting:
                self._write_ready()

    def _ensure_writer(self) -> None:
        if not self._has_writer and not self._closing:
            if not self._has_fileno:
                self._has_writer = self._loop.call_soon(self._poll_write)
            else:
                self._loop.add_writer(self._serial.fileno(), self._write_ready)
                self._has_writer = True

    def _remove_writer(self) -> None:
        if self._has_writer:
            if isinstance(self._has_writer, asyncio.Handle):
                self._has_writer.cancel()
            else:
                self._loop.remove_writer(self._serial.fileno())
        self._has_writer = False

    def _set_write_buffer_limits(self, high: int | None = None, low: int | None = None) -> None:
        """Ensure consistent write-buffer limits."""
        if high is None:
            high = 64 * 1024 if low is None else 4 * low
        if low is None:
            low = high // 4
        if not high >= low >= 0:
            raise ValueError(f'high ({high!r}) must be >= low ({low!r}) must be >= 0')
        self._high_water = high
        self._low_water = low

    def _fatal_error(self, exc: Exception, message: str = 'Fatal error on serial transport') -> None:
        """Report a fatal error to the event-loop and abort the transport."""
        self._loop.call_exception_handler({
            'message': message,
            'exception': exc,
            'transport': self,
            'protocol': self._protocol,
        })
        self._abort(exc)

    def _flushed(self) -> bool:
        """True if the write buffer is empty, otherwise False."""
        return self.get_write_buffer_size() == 0

    def _close(self, exc: Exception | None = None) -> None:
        """Close the transport gracefully.

        If the write buffer is already empty, writing will be
        stopped immediately and a call to the protocol's
        connection_lost() method scheduled.

        If the write buffer is not already empty, the
        asynchronous writing will continue, and the _write_ready
        method will call this _close method again when the
        buffer has been flushed completely.
        """
        self._closing = True
        self._remove_reader()
        if self._flushed():
            self._remove_writer()
            self._schedule_connection_lost(exc)

    def _abort(self, exc: Exception | None) -> None:
        """Close the transport immediately.

        Pending operations will not be given opportunity to complete,
        and buffered data will be lost. No more data will be received
        and further writes will be ignored.  The protocol's
        connection_lost() method will eventually be called with the
        passed exception.

        Aborting a transport that is already closing gracefully stops it
        writing the rest of its buffered data. Aborting it again, or after
        the connection is lost, does nothing.
        """
        self._closing = True
        self._remove_reader()
        self._remove_writer()  # Pending buffered data will not be written
        self._write_buffer.clear()
        self._discard_output = True
        if self._connection_lost_task is not None and self._serial is not None:
            # A graceful close may be waiting in Serial.flush() for output that
            # cannot drain. Discarding the output lets that wait end.
            with contextlib.suppress(*_FLUSH_ERRORS, serial.SerialException):
                self._serial.reset_output_buffer()
        self._schedule_connection_lost(exc)

    def _schedule_connection_lost(self, exc: Exception | None) -> None:
        """Arrange to close the port and call connection_lost(), only once."""
        if self._connection_lost_task is None:
            self._connection_lost_task = self._loop.create_task(self._call_connection_lost(exc))

    async def _try_to_run_in_executor(self, func: Callable[[], None]) -> None:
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

    async def _call_connection_lost(self, exc: Exception | None) -> None:
        """Close the connection.

        Waits for unsent output to drain, or discards it if the transport
        was aborted. Closes the serial port, then informs the protocol through
        connection_lost(). The port is released first so that the protocol
        can reopen it, which matters on Windows, where ports are opened
        exclusively.
        """
        assert self._closing
        assert not self._has_writer
        assert not self._has_reader
        try:
            with contextlib.suppress(*_FLUSH_ERRORS, serial.SerialException):
                if self._discard_output:
                    self._serial.reset_output_buffer()
                else:
                    await self._try_to_run_in_executor(self._serial.flush)
            await self._try_to_run_in_executor(self._serial.close)
        finally:
            self._write_buffer.clear()
            try:
                self._protocol.connection_lost(exc)
            finally:
                # Break reference cycles. The attributes are typed as never None because
                # nothing uses them once the connection is lost.
                self._serial = None  # type: ignore[assignment]
                self._protocol = None  # type: ignore[assignment]
                self._loop = None  # type: ignore[assignment]
