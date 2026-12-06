==================
 pyserial-asyncio
==================

|build-status| |docs| |pypi| |python-versions|

pyserial-asyncio lets `asyncio`_ programs talk to serial ports. It provides an asyncio
transport for `pySerial`_ ports, so you can use asyncio protocols, or asyncio streams,
with a serial port as you would with a network connection.

- Works on Linux, macOS, BSD and Windows, with Python 3.11 or later.
- Works with any port pySerial can open, including URLs such as ``loop://``,
  ``socket://`` and ``rfc2217://``.
- Low latency on every platform, with no polling.
- Flow control: writes never block, and protocols are paused when too much data is
  waiting to be sent.
- Fully type annotated.

.. _asyncio: https://docs.python.org/3/library/asyncio.html
.. _pySerial: https://pyserial.readthedocs.io/

Installation
============

.. code-block:: console

    pip install pyserial-asyncio

Or, in a project managed by uv:

.. code-block:: console

    uv add pyserial-asyncio

Quick start
===========

With streams, write a line to a serial port and read a line back:

.. code-block:: python

    import asyncio

    import serial_asyncio


    async def main():
        reader, writer = await serial_asyncio.open_serial_connection(
            url="/dev/ttyUSB0", baudrate=115200
        )
        writer.write(b"Hello, World!\n")
        await writer.drain()

        line = await asyncio.wait_for(reader.readline(), timeout=5.0)
        print(f"Received: {line!r}")

        writer.close()
        await writer.wait_closed()


    asyncio.run(main())

Or with a protocol, whose methods are called as the connection opens, data arrives,
and the connection closes:

.. code-block:: python

    import asyncio

    import serial_asyncio


    class Printer(asyncio.Protocol):
        def __init__(self):
            self.closed = asyncio.get_running_loop().create_future()

        def connection_made(self, transport):
            transport.write(b"Hello, World!\n")

        def data_received(self, data):
            print(f"Received: {data!r}")

        def connection_lost(self, exc):
            self.closed.set_result(exc)


    async def main():
        transport, protocol = await serial_asyncio.create_serial_connection(
            Printer, "/dev/ttyUSB0", baudrate=115200
        )
        await asyncio.sleep(1.0)
        transport.close()
        await protocol.closed


    asyncio.run(main())

Use a port name such as ``/dev/ttyUSB0`` or ``COM3``. To try these without hardware, use
``loop://``, pySerial's loopback URL, which returns whatever is written.

Documentation
=============

The documentation, at https://pyserial-asyncio.readthedocs.io/, has a user guide, more
examples, notes on each platform, and the API reference.

Upgrading from 0.x
==================

Version 1.0 requires Python 3.11 or later, removes the ``loop`` parameters, and replaces
``SerialTransport.flush()`` with clearer methods. The `migration guide`_ lists every
change.

.. _migration guide: https://github.com/pyserial/pyserial-asyncio/blob/master/MIGRATION.md

Contributing
============

Bug reports and pull requests are welcome on `GitHub`_. See `DEVELOPER.rst`_ for how to
set up a development environment, and how to run the tests, including on real serial
ports.

.. _GitHub: https://github.com/pyserial/pyserial-asyncio
.. _DEVELOPER.rst: https://github.com/pyserial/pyserial-asyncio/blob/master/DEVELOPER.rst

License
=======

pyserial-asyncio is released under the BSD 3-Clause License. See `LICENSE.txt`_.

.. _LICENSE.txt: https://github.com/pyserial/pyserial-asyncio/blob/master/LICENSE.txt


.. |build-status| image:: https://github.com/pyserial/pyserial-asyncio/actions/workflows/ci.yml/badge.svg?branch=master
   :target: https://github.com/pyserial/pyserial-asyncio/actions/workflows/ci.yml
   :alt: Build status
.. |docs| image:: https://readthedocs.org/projects/pyserial-asyncio/badge/?version=latest
   :target: https://pyserial-asyncio.readthedocs.io/
   :alt: Documentation status
.. |pypi| image:: https://img.shields.io/pypi/v/pyserial-asyncio.svg
   :target: https://pypi.org/project/pyserial-asyncio/
   :alt: PyPI version
.. |python-versions| image:: https://img.shields.io/pypi/pyversions/pyserial-asyncio.svg
   :target: https://pypi.org/project/pyserial-asyncio/
   :alt: Supported Python versions
