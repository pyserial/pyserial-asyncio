==========
 Overview
==========

Transports, protocols and streams
=================================

asyncio offers two ways to work with a connection, and pySerial-asyncio supports both.

**Protocols** are classes with callback methods. You subclass :class:`asyncio.Protocol`,
and asyncio calls ``connection_made()`` when the port opens, ``data_received()`` whenever
bytes arrive, and ``connection_lost()`` when it closes. The protocol sends data by calling
:meth:`~asyncio.WriteTransport.write` on its *transport*. Open a port with a protocol by
calling :func:`~serial_asyncio.create_serial_connection`.

**Streams** are objects you ``await``. :func:`~serial_asyncio.open_serial_connection`
returns an :class:`asyncio.StreamReader`, with methods such as
:meth:`~asyncio.StreamReader.readline`, and an :class:`asyncio.StreamWriter`. Streams
are usually simpler for request and response exchanges.

Either way, the connection is carried by a :class:`~serial_asyncio.SerialTransport`,
which moves bytes between the event loop and a pySerial :class:`serial.Serial` port.

Opening a port with streams
===========================

This program writes a line to a serial port and reads a line back. Pass it the name of a
port, such as ``/dev/ttyUSB0`` or ``COM3``. To try it without hardware, pass ``loop://``,
pySerial's loopback URL, which returns whatever is written.

.. literalinclude:: ../examples/streams_hello.py
    :language: python
    :start-at: import asyncio

The keyword arguments, here ``baudrate``, are passed on to pySerial, so every pySerial port
setting is available.

Opening a port with a protocol
==============================

The same exchange, with a protocol:

.. literalinclude:: ../examples/hello_serial.py
    :language: python
    :start-at: import asyncio

:func:`~serial_asyncio.create_serial_connection` returns once the port is open. The event
loop calls the protocol's ``connection_made()`` soon after, not before, so the protocol has
no transport until then. The program waits on a future that the protocol completes in
``connection_lost()``.

The :doc:`guide` covers writing, flow control, reading, closing and errors in more detail.
