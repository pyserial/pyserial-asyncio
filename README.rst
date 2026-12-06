========================================
 pyserial-asyncio |build-status| |docs|
========================================

Async I/O extension package for the Python Serial Port Extension.

Supports POSIX (Linux, macOS, BSD) and Windows platforms.

It depends on pySerial and requires Python 3.11 or later.

Installation
============

::

    pip install pyserial-asyncio

Or with uv::

    uv add pyserial-asyncio

Quick Example
=============

::

    import asyncio
    import serial_asyncio

    async def main():
        reader, writer = await serial_asyncio.open_serial_connection(
            url='/dev/ttyUSB0', baudrate=115200
        )

        writer.write(b'Hello, World!\n')
        await writer.drain()

        response = await reader.readline()
        print(f'Received: {response}')

        writer.close()

    asyncio.run(main())

Documentation
=============

- Documentation: https://pyserial-asyncio.readthedocs.io/en/latest/
- Download Page: https://pypi.org/project/pyserial-asyncio/
- Project Homepage: https://github.com/pyserial/pyserial-asyncio

Migration from 0.x
==================

See `MIGRATION.md`_ for upgrading from pyserial-asyncio 0.x to 1.0.

.. _MIGRATION.md: MIGRATION.md


.. |build-status| image:: https://github.com/pyserial/pyserial-asyncio/actions/workflows/ci.yml/badge.svg?branch=master
   :target: https://github.com/pyserial/pyserial-asyncio/actions/workflows/ci.yml
   :alt: Build status
.. |docs| image:: https://readthedocs.org/projects/pyserial-asyncio/badge/?version=latest
   :target: https://pyserial-asyncio.readthedocs.io/
   :alt: Documentation
