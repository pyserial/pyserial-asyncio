# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
# (C) 2015-2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""How a SerialTransport moves bytes to and from its port.

The backend depends on what the port supports, not on the platform:

- SelectorIO, for POSIX ports with a file descriptor, uses the event loop's
  add_reader() and add_writer().
- ThreadedIO, for everything else, does blocking I/O on a reader thread and
  a writer thread. This includes every Windows port, whose event loops cannot
  watch serial handles (the Proactor loop has no add_reader() at all), and URL
  handlers such as loop:// and rfc2217:// that have no file descriptor.
"""

from __future__ import annotations

import asyncio
import os

import serial

from serial_asyncio._io._base import IOClient, SerialIO
from serial_asyncio._io._selector import SelectorIO
from serial_asyncio._io._threaded import ThreadedIO

__all__ = ["IOClient", "SerialIO", "create_serial_io"]


def create_serial_io(loop: asyncio.AbstractEventLoop, serial_instance: serial.Serial, client: IOClient) -> SerialIO:
    """Choose and create the I/O backend for a serial port."""
    if os.name != "nt":
        try:
            serial_instance.fileno()
        except OSError:  # io.UnsupportedOperation, e.g. URL handlers such as loop://
            pass
        else:
            return SelectorIO(loop, serial_instance, client)
    # On Windows, use threads even when fileno() works, as it does for socket://.
    return ThreadedIO(loop, serial_instance, client)
