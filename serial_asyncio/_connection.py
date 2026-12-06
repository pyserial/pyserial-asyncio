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
    """Open a serial port and connect it to a new protocol.

    The port is opened with :func:`serial.serial_for_url`, in a worker thread
    so that the event loop is not blocked. Then the protocol is created and
    connected to a :class:`SerialTransport` for the port. The protocol's
    ``connection_made()`` method is called soon after this coroutine returns.

    For a ``socket://`` URL, the transport is an ordinary asyncio socket
    transport, with the same ``serial`` attribute as a
    :class:`SerialTransport`.

    Args:
        protocol_factory: A callable that takes no arguments and returns an
            :class:`asyncio.Protocol`. Usually the protocol class itself. To
            use an existing protocol instance, pass ``lambda: protocol``.
        url: A port name such as ``"/dev/ttyUSB0"`` or ``"COM3"``, or any URL
            that pySerial supports, such as ``"loop://"``,
            ``"socket://host:port"`` or ``"rfc2217://host:port"``.
        *args: Passed to :func:`serial.serial_for_url`.
        **kwargs: Passed to :func:`serial.serial_for_url`, for example
            ``baudrate=115200``.

    Returns:
        The transport and the protocol.

    Raises:
        serial.SerialException: If the port cannot be opened.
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
    """Connect an open serial port to a new protocol.

    Use this instead of :func:`create_serial_connection` when you have
    already created and configured the :class:`serial.Serial` instance. The
    transport takes ownership of it: the transport changes the port's
    timeouts, and closes the port when the connection is closed.

    Args:
        protocol_factory: A callable that takes no arguments and returns an
            :class:`asyncio.Protocol`. Usually the protocol class itself. To
            use an existing protocol instance, pass ``lambda: protocol``.
        serial_instance: An open :class:`serial.Serial` instance, or an
            instance of another pySerial port class.

    Returns:
        The transport and the protocol.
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
    """Open a serial port and return an asyncio stream reader and writer for it.

    The streams equivalent of :func:`create_serial_connection`, for code
    that prefers ``await reader.readline()`` to protocol callbacks.

    Args:
        url: A port name such as ``"/dev/ttyUSB0"`` or ``"COM3"``, or any URL
            that pySerial supports. Keyword only.
        limit: The buffer limit of the :class:`asyncio.StreamReader`, in
            bytes. Defaults to 64 KiB.
        **kwargs: Passed to :func:`serial.serial_for_url`, for example
            ``baudrate=115200``.

    Returns:
        An :class:`asyncio.StreamReader` and an :class:`asyncio.StreamWriter`.

    Raises:
        serial.SerialException: If the port cannot be opened.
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
