# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
# (C) 2015-2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""The asyncio transport for serial ports."""

from __future__ import annotations

import asyncio
from typing import Any

import serial

from serial_asyncio._io import create_serial_io


class SerialTransport(asyncio.Transport):
    """An :class:`asyncio.Transport` for a pySerial :class:`serial.Serial` port.

    Protocols written against asyncio's transport interface work with a
    serial port just as they do with a socket or a pipe.

    You generally won't create a transport yourself. Call
    :func:`create_serial_connection` or :func:`connection_for_serial`,
    which create one, connect it to your protocol, and return both.

    How the transport moves bytes depends on what the port supports. Ports
    with a file descriptor on POSIX are watched by the event loop. All other
    ports, including every port on Windows and URL handlers such as
    ``loop://`` and ``rfc2217://``, use a reader thread and a writer thread.
    Either way, the protocol is only ever called on the event loop's thread.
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
        self._reading_paused = False
        self._write_buffer: list[bytes | bytearray | memoryview] = []
        self._set_write_buffer_limits()
        # Futures of drain_output() calls waiting for the write buffer to empty.
        self._drain_waiters: list[asyncio.Future[None]] = []

        self._io = create_serial_io(self._loop, serial_instance, self)

        # These two callbacks will be enqueued in a FIFO queue by asyncio
        self._loop.call_soon(protocol.connection_made, self)
        self._loop.call_soon(self._start_reading)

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
        """Return optional transport information.

        The only key is ``"serial"``, which returns the underlying
        :class:`serial.Serial` instance, the same as :attr:`serial`.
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
            self._io.clear_input()

    def __repr__(self) -> str:
        return f'{self.__class__.__name__}({self.loop}, {self._protocol}, {self.serial})'

    def is_closing(self) -> bool:
        """Return True if the transport is closing or closed."""
        return self._closing

    def close(self) -> None:
        """Close the transport gracefully.

        Buffered data is still written, and the port's output buffer is
        allowed to drain. No more data is received, and further writes are
        ignored. Then the serial port is closed, and the protocol's
        ``connection_lost()`` method is called with ``None``. The port is
        closed first, so the protocol can reopen it straight away.

        If the far end never accepts the buffered data, for example because
        hardware flow control holds it back, the close cannot finish. Call
        :meth:`abort` to give up on the data.
        """
        if not self._closing:
            self._close(None)

    def _io_data_received(self, data: bytes) -> None:
        self._protocol.data_received(data)

    def _io_read_failed(self, exc: Exception) -> None:
        self._close(exc)

    def write(self, data: bytes | bytearray | memoryview) -> None:
        """Write some data to the transport.

        This method does not block. If nothing is waiting to be written, the
        data is passed to the port straight away; otherwise it is buffered
        and sent asynchronously. The data is copied, so the caller may reuse
        a mutable buffer as soon as this returns. Writes made after the
        transport starts closing are ignored.

        Raises:
            TypeError: If data is not a bytes-like object.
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
                n = self._io.write(data)
            except serial.SerialException as exc:
                self._fatal_error(exc, 'Fatal write error on serial transport')
                return

            if n == len(data):
                # The backend took all the data, but may still be sending it.
                self._maybe_pause_protocol()
                return

            if n > 0:
                data = data[n:]

            # Partial or no write - buffer the rest and schedule async writer
            self._write_buffer.append(data)
            self._io.start_writing()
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
        if self._closing or self._reading_paused:
            return
        self._reading_paused = True
        self._io.stop_reading()

    def resume_reading(self) -> None:
        """Resume the receiving end of the transport.

        Incoming data will be passed to the protocol's data_received()
        method until pause_reading() is called.
        """
        if self._closing or not self._reading_paused:
            return
        self._reading_paused = False
        self._io.start_reading()

    def is_reading(self) -> bool:
        """Return True if the transport is receiving new data."""
        return not self._closing and not self._reading_paused

    def _start_reading(self) -> None:
        """Start reading once the protocol knows about the connection, unless it paused reading."""
        if self.is_reading():
            self._io.start_reading()

    def set_write_buffer_limits(self, high: int | None = None, low: int | None = None) -> None:
        """Set the high- and low-water limits for write flow control.

        These two values control when the protocol's
        pause_writing()and resume_writing() methods are called. If
        specified, the low-water limit must be less than or equal to
        the high-water limit. Neither high nor low can be negative.
        """
        self._set_write_buffer_limits(high=high, low=low)
        self._maybe_pause_protocol()

    def get_write_buffer_limits(self) -> tuple[int, int]:
        """Return the (low, high) water marks for write flow control."""
        return self._low_water, self._high_water

    def get_write_buffer_size(self) -> int:
        """Return the number of bytes written to the transport but not yet passed to the port.

        This includes data a writer thread is still sending. The buffer is
        unbounded, so the result may exceed the high water mark.
        """
        return sum(map(len, self._write_buffer)) + self._io.pending_size()

    def write_eof(self) -> None:
        """Not supported: serial ports have no end-of-file.

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError("Serial connections do not support end-of-file")

    def abort(self) -> None:
        """Close the transport immediately.

        Data not yet sent is discarded, both in the transport's buffer and
        in the port's output buffer. No more data is received, and further
        writes are ignored. Then the serial port is closed, and the
        protocol's ``connection_lost()`` method is called with ``None``.

        Aborting a transport that is closing gracefully abandons the data
        it was still waiting to send. Aborting a transport that has already
        aborted, or whose connection is lost, does nothing.
        """
        self._abort(None)

    def get_protocol(self) -> asyncio.BaseProtocol:
        """Return the current protocol."""
        return self._protocol

    def set_protocol(self, protocol: asyncio.BaseProtocol) -> None:
        """Set a new protocol.

        Further callbacks, including ``connection_lost()``, go to the new
        protocol. The old one is not told.
        """
        self._protocol = protocol  # type: ignore[assignment]

    def reset_output_buffer(self) -> None:
        """Discard all data that has been written to the transport but not yet sent.

        This includes data in the transport's write buffer and data already
        passed on to the serial port's output buffer, as with pySerial's
        Serial.reset_output_buffer(). Data written afterwards is sent as
        normal.
        """
        if self._closing:
            return
        self._io.stop_writing()
        self._write_buffer.clear()
        self._io.discard_output()
        self._maybe_resume_protocol()

    async def drain_output(self) -> None:
        """Wait until all data written to the transport has been sent out of the serial port.

        Waits for the transport's write buffer to empty, and then, like
        pySerial's Serial.flush(), for the port's own output buffer to drain.
        Unlike StreamWriter.drain(), which waits only until the write buffer
        is below its high water mark, this waits for every byte to be sent.

        Raises ConnectionResetError if the connection is lost first.
        """
        if self._connection_lost_task is not None and self._connection_lost_task.done():
            raise ConnectionResetError("Connection lost")
        if self.get_write_buffer_size() > 0:
            waiter = self._loop.create_future()
            self._drain_waiters.append(waiter)
            await waiter
        await self._io.drain()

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
        instructed that is can resume_writing(). If the buffer is
        empty, drain_output() calls waiting for that are released.
        """
        if self._drain_waiters and self.get_write_buffer_size() == 0:
            self._release_drain_waiters(None)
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

    def _io_write_ready(self) -> None:
        """Write buffered data, when the I/O backend can accept more.

        Should the write buffer become empty while the transport is
        closing, the protocol's connection_lost() method will be called
        with None as its argument.
        """
        if self._write_buffer:
            data = b''.join(self._write_buffer)
            self._write_buffer.clear()
            try:
                n = self._io.write(data)
            except serial.SerialException as exc:
                self._fatal_error(exc, 'Fatal write error on serial transport')
                return
            if n < len(data):
                self._write_buffer.append(data[n:])  # Try again later
                self._maybe_resume_protocol()
                return

        self._io.stop_writing()
        self._maybe_resume_protocol()  # May cause further writes
        # This may be part of flushing buffered data after the transport
        # was closed. If everything has now gone, finish closing.
        if self._closing and self._flushed():
            self._close()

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
        self._io.stop_reading()
        if self._flushed():
            self._io.stop_writing()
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
        self._io.stop_reading()
        self._io.stop_writing()  # Pending buffered data will not be written
        self._write_buffer.clear()
        self._discard_output = True
        if self._connection_lost_task is not None and self._serial is not None:
            # A graceful close may be waiting for output that cannot drain.
            # Discarding the output lets that wait end.
            self._io.discard_output()
        self._schedule_connection_lost(exc)

    def _release_drain_waiters(self, exc: Exception | None) -> None:
        waiters, self._drain_waiters = self._drain_waiters, []
        for waiter in waiters:
            if not waiter.done():
                if exc is None:
                    waiter.set_result(None)
                else:
                    waiter.set_exception(exc)

    def _schedule_connection_lost(self, exc: Exception | None) -> None:
        """Arrange to close the port and call connection_lost(), only once."""
        if self._connection_lost_task is None:
            self._connection_lost_task = self._loop.create_task(self._call_connection_lost(exc))

    async def _call_connection_lost(self, exc: Exception | None) -> None:
        """Close the connection.

        Waits for unsent output to drain, or discards it if the transport
        was aborted. Closes the serial port, then informs the protocol through
        connection_lost(). The port is released first so that the protocol
        can reopen it, which matters on Windows, where ports are opened
        exclusively.
        """
        assert self._closing
        try:
            if self._discard_output:
                self._io.discard_output()
            await self._io.close(drain=not self._discard_output)
        finally:
            self._write_buffer.clear()
            self._release_drain_waiters(ConnectionResetError("Connection lost"))
            try:
                self._protocol.connection_lost(exc)
            finally:
                # Break reference cycles. The attributes are typed as never None because
                # nothing uses them once the connection is lost.
                self._serial = None  # type: ignore[assignment]
                self._protocol = None  # type: ignore[assignment]
                self._loop = None  # type: ignore[assignment]
