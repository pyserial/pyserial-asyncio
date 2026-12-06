# This file is part of pySerial-asyncio. https://github.com/pyserial/pyserial-asyncio
# (C) 2015-2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Functions that open serial connections and return transports or streams."""

from __future__ import annotations

import asyncio
import urllib.parse
from collections.abc import Callable
from functools import partial
from typing import Any, TypeVar

import serial

from serial_asyncio._transport import SerialTransport

# The protocol type a protocol factory returns
_T = TypeVar('_T', bound=asyncio.Protocol)


async def create_serial_connection(
    protocol_factory: Callable[[], _T],
    url: str,
    *args: Any,
    **kwargs: Any,
) -> tuple[asyncio.Transport, _T]:
    """Create a connection to a new serial port instance.

    This function is a coroutine which will try to establish the
    connection.

    The chronological order of the operation is:

    1. protocol_factory is called without arguments and must return
       a protocol instance.

    2. The protocol instance is tied to the transport

    3. This coroutine returns successfully with a (transport,
       protocol) pair.

    4. The connection_made() method of the protocol
       will be called at some point by the event loop.

    Note:  protocol_factory can be any kind of callable, not
    necessarily a class. For example, if you want to use a pre-created
    protocol instance, you can pass lambda: my_protocol.

    Any additional arguments will be forwarded to the Serial constructor.
    """
    loop = asyncio.get_running_loop()
    parsed_url = urllib.parse.urlparse(url)
    is_socket = parsed_url.scheme == "socket"
    if is_socket:
        # The connection is made by the event loop below. Do not let pyserial
        # open a second one, which would never be used or closed.
        kwargs.setdefault("do_not_open", True)

    callback = partial(serial.serial_for_url, url, *args, **kwargs)
    serial_instance = await loop.run_in_executor(None, callback)

    if is_socket:
        assert parsed_url.hostname is not None
        assert parsed_url.port is not None
        transport, protocol = await loop.create_connection(
            protocol_factory, parsed_url.hostname, parsed_url.port
        )

        # To maintain API compatibility, add attributes to socket transport
        transport.flush = lambda: None  # type: ignore[attr-defined]
        transport.loop = loop  # type: ignore[attr-defined]
        transport.serial = serial_instance  # type: ignore[attr-defined]
        transport._extra["serial"] = serial_instance  # type: ignore[attr-defined]
        serial_instance._socket = transport.get_extra_info("socket")._sock  # type: ignore[attr-defined]
    else:
        transport, protocol = await connection_for_serial(protocol_factory, serial_instance)

    return transport, protocol


async def connection_for_serial(
    protocol_factory: Callable[[], _T],
    serial_instance: serial.Serial,
) -> tuple[SerialTransport, _T]:
    """Create a connection to the given serial port instance.

    This function is a coroutine which will try to establish the
    connection.

    The chronological order of the operation is:

    1. protocol_factory is called without arguments and must return
       a protocol instance.

    2. The protocol instance is tied to the transport

    3. This coroutine returns successfully with a (transport,
       protocol) pair.

    4. The connection_made() method of the protocol
       will be called at some point by the event loop.

    Note:  protocol_factory can be any kind of callable, not
    necessarily a class. For example, if you want to use a pre-created
    protocol instance, you can pass lambda: my_protocol.
    """
    protocol = protocol_factory()
    transport = SerialTransport(protocol, serial_instance)
    return transport, protocol


async def open_serial_connection(
    *,
    url: str,
    limit: int | None = None,
    **kwargs: Any,
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """A wrapper for create_serial_connection() returning a (reader,
    writer) pair.

    The reader returned is a StreamReader instance; the writer is a
    StreamWriter instance.

    Args:
        url: Serial port URL (e.g., '/dev/ttyUSB0' or 'socket://host:port')
        limit: Buffer limit for StreamReader (default 64 KiB)
        **kwargs: Additional arguments passed to Serial constructor

    This function is a coroutine.
    """
    # Default limit is 64 KiB (same as asyncio.streams._DEFAULT_LIMIT)
    if limit is None:
        limit = 2 ** 16

    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(limit=limit)
    protocol = asyncio.StreamReaderProtocol(reader)
    transport, _ = await create_serial_connection(
        lambda: protocol,
        url,
        **kwargs)
    writer = asyncio.StreamWriter(transport, protocol, reader, loop)
    return reader, writer
