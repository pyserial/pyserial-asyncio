==========
 Examples
==========

These examples are complete programs, in the ``examples`` directory of the
`source repository <https://github.com/pyserial/pyserial-asyncio/tree/master/examples>`_.
The test suite runs each one, so they work as shown. Each takes the name of a port as
its argument.

.. _line-protocol-example:

Lines, and passing your own objects to a protocol
=================================================

:meth:`~asyncio.Protocol.data_received` is called with whatever bytes have arrived. That
may be part of a line, or several lines. This protocol buffers the bytes, and calls a
function for each complete line.

The function is passed to the protocol's constructor. Because
:func:`~serial_asyncio.create_serial_connection` calls its protocol factory with no
arguments, the program wraps the constructor in a ``lambda``. :func:`functools.partial`
works too. Pass any objects a protocol needs, such as a queue, a callback or an
application object, the same way.

.. literalinclude:: ../examples/line_protocol.py
    :language: python
    :start-at: import asyncio

The queue hands lines from the protocol, which runs in callbacks, to a coroutine that
awaits them.

AT commands
===========

Modems, and many other devices, take text commands and answer each with some lines of
information and then a final result. This client sends one command at a time over
streams, and collects the lines until the final ``OK``, raising an exception for an
error result. A lock keeps commands from overlapping when several tasks share the
modem, and a timeout stops a command from waiting forever for a device that has stopped
answering.

.. literalinclude:: ../examples/at_commands.py
    :language: python
    :start-at: import asyncio
