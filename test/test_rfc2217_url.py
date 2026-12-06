# This file is part of pySerial-asyncio - Cross platform serial port support for Python
# (C) 2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""rfc2217:// URLs, served by a local RFC 2217 server in front of a loop:// port.

These ports have no file descriptor, so they use the threaded I/O backend on
every platform (#46).

They have their own module, rather than being one of the loopback_url links,
because pyserial's rfc2217 client can take five seconds to close. It shuts
down and closes its socket while its reader thread may still be waiting in
recv(), and on macOS that thread can stay blocked until the socket's
five-second timeout. That would make every behaviour test slow and flaky.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator

import pytest

import serial_asyncio

from transport_test_support import BAUDRATE, TIMEOUT, RecordingProtocol, Rfc2217LoopbackServer, payload

# Allows for pyserial's slow close described above.
CLOSE_TIMEOUT = 15.0

pytestmark = pytest.mark.filterwarnings(
    # pyserial's rfc2217 module uses Thread.setDaemon() and Thread.setName()
    "ignore:set(Daemon|Name)\\(\\) is deprecated:DeprecationWarning"
)


@pytest.fixture
def rfc2217_url() -> Iterator[str]:
    server = Rfc2217LoopbackServer()
    try:
        yield server.url
    finally:
        server.close()


async def test_round_trip_and_close(rfc2217_url: str) -> None:
    transport, protocol = await serial_asyncio.create_serial_connection(
        RecordingProtocol, rfc2217_url, baudrate=BAUDRATE
    )
    try:
        await asyncio.wait_for(protocol.made, TIMEOUT)
        transport.write(b"Hello, World!\n")
        assert await protocol.wait_for_received(14) == b"Hello, World!\n"
    finally:
        transport.close()
    assert await asyncio.wait_for(protocol.lost, CLOSE_TIMEOUT) is None
    assert protocol.events == ["made", "lost"]


async def test_large_write_arrives_complete_and_in_order(rfc2217_url: str) -> None:
    data = payload(64 * 1024)
    transport, protocol = await serial_asyncio.create_serial_connection(
        RecordingProtocol, rfc2217_url, baudrate=BAUDRATE
    )
    try:
        await asyncio.wait_for(protocol.made, TIMEOUT)
        transport.write(data)
        assert await protocol.wait_for_received(len(data), within=30.0) == data
    finally:
        transport.abort()
    await asyncio.wait_for(protocol.lost, CLOSE_TIMEOUT)


async def test_stream_round_trip(rfc2217_url: str) -> None:
    reader, writer = await serial_asyncio.open_serial_connection(url=rfc2217_url, baudrate=BAUDRATE)
    try:
        writer.write(b"line one\nline two\n")
        await writer.drain()
        assert await asyncio.wait_for(reader.readline(), TIMEOUT) == b"line one\n"
        assert await asyncio.wait_for(reader.readline(), TIMEOUT) == b"line two\n"
    finally:
        writer.close()
    await asyncio.wait_for(writer.wait_closed(), CLOSE_TIMEOUT)
