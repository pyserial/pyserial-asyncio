============
 User guide
============

.. currentmodule:: serial_asyncio

Opening a port
==============

:func:`create_serial_connection` opens a port and connects it to a protocol.
:func:`open_serial_connection` opens a port and returns asyncio streams for it. Both take
the port's name or URL, and pass any other keyword arguments to
:func:`serial.serial_for_url`:

.. code-block:: python

    transport, protocol = await serial_asyncio.create_serial_connection(
        MyProtocol, "/dev/ttyUSB0", baudrate=9600, parity=serial.PARITY_EVEN
    )

    reader, writer = await serial_asyncio.open_serial_connection(url="COM3", baudrate=115200)

The port is opened in a worker thread, so a slow open does not block the event loop. If it
cannot be opened, the call raises :exc:`serial.SerialException`.

To configure a :class:`serial.Serial` yourself before handing it over, open it and pass it
to :func:`connection_for_serial`. The transport then owns the port: it sets the port's
timeouts to suit how it does its I/O, and closes the port when the connection closes.

The order of events
-------------------

:func:`create_serial_connection` returns as soon as the port is open. The event loop calls
the protocol's ``connection_made()`` soon after, not before, so straight after the call
the protocol has not yet been given its transport. Write with the transport that
:func:`create_serial_connection` returns, or start writing from ``connection_made()``.

Writing
=======

:meth:`SerialTransport.write` never blocks. If nothing is already waiting to be sent, the
data goes to the port straight away; otherwise it joins the transport's write buffer. The
data is copied, so you can reuse a :class:`bytearray` as soon as the call returns.

Flow control
------------

If you write faster than the port can send, the write buffer grows. When it passes its
*high water mark*, 64 KiB by default, the transport calls the protocol's
``pause_writing()``. When it falls to the *low water mark*, 16 KiB by default, the
transport calls ``resume_writing()``. Change the marks with
:meth:`~SerialTransport.set_write_buffer_limits`.

With streams, :meth:`asyncio.StreamWriter.drain` does this for you. Await it after
writing, and it waits while the buffer is above the high water mark.

Waiting until data has been sent
--------------------------------

:meth:`~asyncio.StreamWriter.drain` returns once the buffer is below the high water mark,
not when the data has left the port. To wait for every byte to be sent, for example
before changing the baud rate, await :meth:`SerialTransport.drain_output`. Like pySerial's
:meth:`serial.Serial.flush`, it also waits for the port's own output buffer to drain.
With streams, the transport is ``writer.transport``.

To throw away data that has not been sent yet, call
:meth:`SerialTransport.reset_output_buffer`.

Reading
=======

A protocol's ``data_received()`` is called with whatever bytes have arrived: perhaps
part of a message, perhaps several. Collect them until you have a complete message, as
the :ref:`line protocol example <line-protocol-example>`
does.

Streams do that work for you, with :meth:`~asyncio.StreamReader.readline`,
:meth:`~asyncio.StreamReader.readuntil` and :meth:`~asyncio.StreamReader.readexactly`.

To stop receiving for a while, call :meth:`~SerialTransport.pause_reading`, and
:meth:`~SerialTransport.resume_reading` to carry on. Data that arrives meanwhile waits in
the port, and is delivered when reading resumes. A protocol can call
:meth:`~SerialTransport.pause_reading` from ``connection_made()`` to start paused. To
discard input that has arrived but not been delivered, call
:meth:`~SerialTransport.clear_read_buffer`.

Serial ports have no end-of-file
================================

A socket's far end can close the connection, and the reader sees end-of-file. A serial
port has no such signal: the line is simply quiet. So, while the port is open:

- :meth:`StreamReader.read() <asyncio.StreamReader.read>` with no size, which reads until
  end-of-file, never returns.
- :meth:`~asyncio.StreamReader.at_eof` is always false.
- A protocol's ``eof_received()`` is never called.

Bound every read that might not be satisfied with a timeout, using
:func:`asyncio.timeout` or :func:`asyncio.wait_for`. To read whatever arrives within a
time limit, use :func:`read_with_timeout`:

.. code-block:: python

    data = await serial_asyncio.read_with_timeout(reader, 100, timeout=1.0)

The stream reader does see end-of-file once the connection has closed, for example after
an error such as the device being unplugged. Then ``read()`` returns ``b""``.

Closing
=======

:meth:`SerialTransport.close` closes gracefully. Buffered data is still sent, and the
port's output buffer allowed to drain. Then the port is closed, and the protocol's
``connection_lost()`` is called with ``None``.

:meth:`SerialTransport.abort` closes at once, and discards whatever has not been sent.
If a graceful close is stuck, because the far end never accepts the data, ``abort()``
ends it.

With streams, call :meth:`writer.close() <asyncio.StreamWriter.close>` and then await
:meth:`writer.wait_closed() <asyncio.StreamWriter.wait_closed>`.

The port is always closed before ``connection_lost()`` is called, so you can reopen it
straight away, even on Windows, which opens ports exclusively.

Port settings and control lines
===============================

:attr:`SerialTransport.serial` is the underlying :class:`serial.Serial`. Use it to change
settings, or to read and set the control lines, from the event loop's thread:

.. code-block:: python

    transport.serial.baudrate = 9600
    transport.serial.rts = False
    if transport.serial.cts:
        ...

Close the port by closing the transport, not by closing the :class:`serial.Serial`
yourself.

Errors
======

If reading from the port fails, for example because the device was unplugged, the
transport closes, and ``connection_lost()`` is called with the exception.

If writing fails, the transport reports the error to the event loop's exception handler,
aborts, and calls ``connection_lost()`` with the exception.

A protocol is only ever called on the event loop's thread, whichever way the transport
does its I/O.
