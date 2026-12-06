# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
# (C) 2015-2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""\
Support asyncio with serial ports.

Supports POSIX (Linux, macOS, BSD) and Windows platforms.
Requires Python 3.11+.
"""

from serial_asyncio._connection import connection_for_serial, create_serial_connection, open_serial_connection
from serial_asyncio._streams import read_with_timeout
from serial_asyncio._transport import SerialTransport

__version__ = '1.0.0'

__all__ = [
    "SerialTransport",
    "connection_for_serial",
    "create_serial_connection",
    "open_serial_connection",
    "read_with_timeout",
]

# Present the public API as belonging to this package, not to the private
# modules that implement it, in documentation, reprs and tracebacks.
for _name in __all__:
    globals()[_name].__module__ = __name__
del _name
