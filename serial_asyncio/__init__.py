# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
# (C) 2015-2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""\
Support asyncio with serial ports.

Supports POSIX (Linux, macOS, BSD) and Windows platforms.
Requires Python 3.11+.
"""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _distribution_version

from serial_asyncio._connection import connection_for_serial, create_serial_connection, open_serial_connection
from serial_asyncio._streams import read_with_timeout
from serial_asyncio._transport import SerialTransport

# The version is set in pyproject.toml; bump it with `uv version --bump`.
try:
    __version__ = _distribution_version("pyserial-asyncio")
except PackageNotFoundError:  # Imported from a source tree that was never installed
    __version__ = "0+unknown"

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
