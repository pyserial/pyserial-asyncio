===============
 API reference
===============

.. module:: serial_asyncio

Opening connections
===================

.. autofunction:: create_serial_connection

.. autofunction:: open_serial_connection

.. autofunction:: connection_for_serial

The transport
=============

.. autoclass:: SerialTransport
    :members:
    :exclude-members: __init__

Helpers
=======

.. autofunction:: read_with_timeout
