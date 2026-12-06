=====================
 Platforms and ports
=====================

.. currentmodule:: serial_asyncio

pySerial-asyncio runs on Linux, macOS, BSD and Windows, with Python 3.11 or later, and works
with any port pySerial can open. How a :class:`SerialTransport` moves bytes depends on the
port, not on the platform.

Ports with a file descriptor (POSIX)
====================================

On POSIX systems, a serial device such as ``/dev/ttyUSB0`` has a file descriptor. The
transport puts the port in non-blocking mode and asks the event loop to say when it can
read or write, with :meth:`~asyncio.loop.add_reader` and :meth:`~asyncio.loop.add_writer`.
This works with asyncio's default event loop, and with others that support those methods,
such as uvloop.

All other ports, including Windows
==================================

Windows event loops cannot watch serial ports, and some pySerial URL handlers, such as
``loop://`` and ``rfc2217://``, have no file descriptor at all. For these ports, the
transport uses two threads:

- A reader thread waits in a blocking read, and passes each chunk of data to the event
  loop as soon as it arrives.
- A writer thread does blocking writes. Data counts as waiting to be sent until the port
  has accepted it, so flow control and :meth:`SerialTransport.drain_output` reflect what
  has actually been sent.

The threads are named after the port, and the protocol is still only called on the
event loop's thread. On Windows, this works with both the default Proactor event loop and
the Selector event loop. Over a virtual null-modem cable, a one-byte round trip takes
about 0.1 ms.

Earlier versions of pySerial-asyncio polled Windows ports instead, every 15.6 ms at best.
Version 1.0 removed polling.

Windows
=======

- Windows opens serial ports exclusively. Another program, or another connection in
  your own program, cannot open a port that is already open. The transport closes the
  port before calling ``connection_lost()``, so you can reopen it from there.
- Name ports ``COM1``, ``COM2`` and so on. pySerial adds the ``\\.\`` prefix that ports
  numbered above 9 need.
- To develop or test without serial hardware, create a pair of connected virtual ports
  with a null-modem emulator such as `com0com <https://sourceforge.net/projects/com0com/>`_.
  The pySerial-asyncio test suite runs over a com0com pair on Windows.

pySerial URLs
=============

:func:`create_serial_connection` and :func:`open_serial_connection` accept any URL that
:func:`serial.serial_for_url` does. Some notes on particular handlers:

``loop://``
    Returns whatever is written. Useful for trying out code, and in tests.

``socket://host:port``
    A raw TCP connection. The transport is an ordinary asyncio socket transport rather
    than a :class:`SerialTransport`, so the serial-specific methods are not available. It
    has a ``serial`` attribute holding a pySerial instance for the URL, which is not open.

``rfc2217://host:port``
    A serial port shared over the network with RFC 2217. It uses the reader and writer
    threads. On macOS, closing an ``rfc2217://`` connection sometimes takes about five
    seconds, because of how pySerial's RFC 2217 client shuts down its socket.
