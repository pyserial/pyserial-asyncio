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
