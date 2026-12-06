# This file is part of pySerial-asyncio - Cross platform serial port support for Python
# (C) 2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Behaviour of SerialTransport over every kind of serial link this host provides.

The loopback_url and paired_link fixtures in conftest.py choose the links
from the host's capabilities. Tests do not check the platform.
"""

from __future__ import annotations

import asyncio
import gc
from collections.abc import AsyncIterator, Awaitable, Callable

import pytest
import serial

import serial_asyncio

from transport_test_support import (
    BAUDRATE,
    TIMEOUT,
    FarEndPump,
    Link,
    Peer,
    RecordingProtocol,
    payload,
    read_exactly,
    wait_until_fully_closed,
)

Connect = Callable[..., Awaitable[tuple[serial_asyncio.SerialTransport, RecordingProtocol]]]


@pytest.fixture
async def connect(far_ends: list[Peer]) -> AsyncIterator[Connect]:
    """Open SerialTransports for a test, and make sure they are closed afterwards.

    A port left open by a failing test would make every later test on the
    same port fail too.
    """
    opened: list[tuple[serial_asyncio.SerialTransport, RecordingProtocol]] = []

    async def _connect(
        url: str, protocol_factory: type[RecordingProtocol] = RecordingProtocol
    ) -> tuple[serial_asyncio.SerialTransport, RecordingProtocol]:
        transport, protocol = await serial_asyncio.create_serial_connection(
            protocol_factory, url, baudrate=BAUDRATE
        )
        assert isinstance(transport, serial_asyncio.SerialTransport)
        assert isinstance(protocol, RecordingProtocol)
        opened.append((transport, protocol))
        await asyncio.wait_for(protocol.made, TIMEOUT)
        return transport, protocol

    yield _connect

    drains = [FarEndPump(peer, echo=False) for peer in far_ends]
    try:
        for transport, _ in opened:
            if not transport.is_closing():
                transport.abort()
            await wait_until_fully_closed(transport)
    finally:
        for drain in drains:
            drain.stop()


# ---------------------------------------------------------------------------
# Data transfer


async def test_protocol_round_trip(loopback_url: str, connect: Connect) -> None:
    transport, protocol = await connect(loopback_url)
    transport.write(b"Hello, World!\n")
    assert await protocol.wait_for_received(14) == b"Hello, World!\n"
    transport.close()
    assert await asyncio.wait_for(protocol.lost, TIMEOUT) is None
    assert protocol.events == ["made", "lost"]


async def test_stream_round_trip(loopback_url: str) -> None:
    reader, writer = await serial_asyncio.open_serial_connection(url=loopback_url, baudrate=BAUDRATE)
    try:
        writer.write(b"line one\nline two\n")
        await writer.drain()
        assert await asyncio.wait_for(reader.readline(), TIMEOUT) == b"line one\n"
        assert await asyncio.wait_for(reader.readline(), TIMEOUT) == b"line two\n"
    finally:
        writer.close()
        await asyncio.wait_for(writer.wait_closed(), TIMEOUT)


async def test_large_write_arrives_complete_and_in_order(loopback_url: str, connect: Connect) -> None:
    data = payload(64 * 1024)
    transport, protocol = await connect(loopback_url)
    transport.write(data)
    assert await protocol.wait_for_received(len(data), within=30.0) == data
    assert transport.get_write_buffer_size() == 0


async def test_many_small_writes_arrive_in_order(loopback_url: str, connect: Connect) -> None:
    transport, protocol = await connect(loopback_url)
    chunks = [f"{i:05d}\n".encode() for i in range(500)]
    for chunk in chunks:
        transport.write(chunk)
    expected = b"".join(chunks)
    assert await protocol.wait_for_received(len(expected), within=30.0) == expected


async def test_receives_data_sent_by_the_far_end(paired_link: Link, connect: Connect) -> None:
    _, protocol = await connect(paired_link.url)
    await asyncio.to_thread(paired_link.peer.write, b"unsolicited\n")
    assert await protocol.wait_for_received(12) == b"unsolicited\n"


async def test_far_end_receives_written_data(paired_link: Link, connect: Connect) -> None:
    transport, _ = await connect(paired_link.url)
    transport.write(b"to the far end\n")
    received = await asyncio.to_thread(read_exactly, paired_link.peer, 15)
    assert received == b"to the far end\n"


# ---------------------------------------------------------------------------
# Write buffers (from #111)


async def _assert_far_end_receives(link: Link, expected: bytes) -> None:
    assert await asyncio.to_thread(read_exactly, link.peer, len(expected)) == expected


async def test_bytearray_can_be_cleared_after_write(paired_link: Link, connect: Connect) -> None:
    transport, _ = await connect(paired_link.url)
    data = bytearray(b"command")
    transport.write(data)
    data.clear()
    await _assert_far_end_receives(paired_link, b"command")


async def test_memoryview_target_can_be_changed_after_write(paired_link: Link, connect: Connect) -> None:
    transport, _ = await connect(paired_link.url)
    data = bytearray(b"command")
    transport.write(memoryview(data))
    data[:] = b"changed"
    await _assert_far_end_receives(paired_link, b"command")


async def test_empty_writes_are_ignored(paired_link: Link, connect: Connect) -> None:
    transport, protocol = await connect(paired_link.url)
    for data in (b"", bytearray(), memoryview(b"")):
        transport.write(data)
        await asyncio.sleep(0.02)
    transport.write(b"command")
    await _assert_far_end_receives(paired_link, b"command")
    assert not protocol.lost.done()


async def test_multiple_writes_keep_their_order(paired_link: Link, connect: Connect) -> None:
    transport, _ = await connect(paired_link.url)
    for data in (b"one", bytearray(b"two"), memoryview(b"three")):
        transport.write(data)
    await _assert_far_end_receives(paired_link, b"onetwothree")


async def test_writing_a_non_buffer_raises_type_error(paired_link: Link, connect: Connect) -> None:
    transport, _ = await connect(paired_link.url)
    with pytest.raises(TypeError):
        transport.write(7)  # type: ignore[arg-type]
    transport.write(b"command")
    await _assert_far_end_receives(paired_link, b"command")


# ---------------------------------------------------------------------------
# Flow control


async def test_flow_control_pauses_and_resumes_writing(paired_link: Link, connect: Connect) -> None:
    """With the far end not reading, writes back up until the protocol is paused."""
    transport, protocol = await connect(paired_link.url)
    transport.set_write_buffer_limits(high=4096, low=1024)
    data = payload(1024 * 1024)
    transport.write(data)
    await asyncio.sleep(0.2)
    paused = "pause_writing" in protocol.events
    buffered = transport.get_write_buffer_size()

    # Read everything at the far end before asserting, so that a failure
    # never leaves the transport with data it cannot send.
    received = await asyncio.to_thread(read_exactly, paired_link.peer, len(data), 60.0)
    assert received == data
    assert paused, "pause_writing() was not called"
    assert buffered > 0
    await asyncio.wait_for(protocol.resumed.wait(), TIMEOUT)
    assert transport.get_write_buffer_size() == 0


async def _read_until_suffix(peer: Peer, suffix: bytes, within: float = 30.0) -> bytes:
    """Read from the far end until what has arrived ends with suffix."""
    received = bytearray()
    async with asyncio.timeout(within):
        while not received.endswith(suffix):
            received += await asyncio.to_thread(peer.read, 4096, 0.1)
    return bytes(received)


async def test_reset_output_buffer_discards_unsent_data(paired_link: Link, connect: Connect) -> None:
    transport, protocol = await connect(paired_link.url)
    transport.set_write_buffer_limits(high=4096, low=1024)
    data = payload(1024 * 1024)
    transport.write(data)
    await asyncio.sleep(0.2)
    assert "pause_writing" in protocol.events
    transport.reset_output_buffer()
    await asyncio.wait_for(protocol.resumed.wait(), TIMEOUT)
    assert transport.get_write_buffer_size() == 0
    transport.write(b"after")
    received = await _read_until_suffix(paired_link.peer, b"after")
    assert len(received) < len(data)


async def test_drain_output_waits_until_everything_is_sent(paired_link: Link, connect: Connect) -> None:
    transport, _ = await connect(paired_link.url)
    data = payload(64 * 1024)
    far_end = asyncio.create_task(asyncio.to_thread(read_exactly, paired_link.peer, len(data), 60.0))
    transport.write(data)
    await asyncio.wait_for(transport.drain_output(), 60.0)
    assert transport.get_write_buffer_size() == 0
    assert await far_end == data


async def test_drain_output_raises_after_connection_lost(loopback_url: str, connect: Connect) -> None:
    transport, protocol = await connect(loopback_url)
    transport.close()
    await asyncio.wait_for(protocol.lost, TIMEOUT)
    await wait_until_fully_closed(transport)
    with pytest.raises(ConnectionResetError):
        await transport.drain_output()


async def test_drain_output_raises_when_aborted(paired_link: Link, connect: Connect) -> None:
    transport, _ = await connect(paired_link.url)
    transport.write(payload(1024 * 1024))
    draining = asyncio.create_task(transport.drain_output())
    await asyncio.sleep(0.2)
    assert not draining.done()  # The far end is not reading
    transport.abort()
    with pytest.raises(ConnectionResetError):
        await asyncio.wait_for(draining, TIMEOUT)


async def test_pause_and_resume_reading(paired_link: Link, connect: Connect) -> None:
    transport, protocol = await connect(paired_link.url)
    transport.pause_reading()
    await asyncio.to_thread(paired_link.peer.write, b"held back")
    await asyncio.sleep(0.3)
    assert protocol.received == b""
    transport.resume_reading()
    assert await protocol.wait_for_received(9) == b"held back"


async def test_pause_reading_in_connection_made_is_honoured(paired_link: Link, connect: Connect) -> None:
    """A protocol can start paused by calling pause_reading() from connection_made()."""

    class StartsPaused(RecordingProtocol):
        def connection_made(self, transport: asyncio.BaseTransport) -> None:
            super().connection_made(transport)
            assert isinstance(transport, asyncio.ReadTransport)
            transport.pause_reading()

    transport, protocol = await connect(paired_link.url, StartsPaused)
    await asyncio.to_thread(paired_link.peer.write, b"early")
    await asyncio.sleep(0.3)
    received_while_paused = bytes(protocol.received)
    transport.resume_reading()
    assert await protocol.wait_for_received(5) == b"early"
    assert received_while_paused == b""


# ---------------------------------------------------------------------------
# Closing


async def test_close_writes_buffered_data_first(paired_link: Link, connect: Connect) -> None:
    data = payload(256 * 1024)
    transport, protocol = await connect(paired_link.url)
    transport.write(data)
    transport.close()
    assert transport.is_closing()
    received = await asyncio.to_thread(read_exactly, paired_link.peer, len(data), 60.0)
    assert received == data
    assert await asyncio.wait_for(protocol.lost, TIMEOUT) is None


async def test_abort_reports_connection_lost(loopback_url: str, connect: Connect) -> None:
    transport, protocol = await connect(loopback_url)
    transport.abort()
    assert transport.is_closing()
    assert await asyncio.wait_for(protocol.lost, TIMEOUT) is None


async def test_abort_does_not_wait_for_unsent_data(paired_link: Link, connect: Connect) -> None:
    """abort() discards buffered data, so a far end that never reads cannot block it."""
    transport, protocol = await connect(paired_link.url)
    transport.write(payload(1024 * 1024))
    await asyncio.sleep(0.2)
    transport.abort()
    await asyncio.wait_for(protocol.lost, TIMEOUT)
    async with asyncio.timeout(2.0):
        await wait_until_fully_closed(transport)


async def test_abort_ends_a_close_that_cannot_finish(paired_link: Link, connect: Connect) -> None:
    """A graceful close waits for unsent data; abort() gives up on it."""
    transport, protocol = await connect(paired_link.url)
    transport.write(payload(1024 * 1024))
    transport.close()
    await asyncio.sleep(0.2)
    assert not protocol.lost.done()  # The far end is not reading
    transport.abort()
    await asyncio.wait_for(protocol.lost, TIMEOUT)
    async with asyncio.timeout(2.0):
        await wait_until_fully_closed(transport)
    assert protocol.events.count("lost") == 1


async def test_writes_after_close_are_ignored(loopback_url: str, connect: Connect) -> None:
    transport, protocol = await connect(loopback_url)
    transport.close()
    transport.write(b"ignored")
    assert await asyncio.wait_for(protocol.lost, TIMEOUT) is None
    assert protocol.received == b""


async def test_close_then_abort_reports_connection_lost_once(loopback_url: str, connect: Connect) -> None:
    """Closing a transport again while it is closing must not report the loss twice."""
    errors: list[dict[str, object]] = []
    asyncio.get_running_loop().set_exception_handler(lambda loop, context: errors.append(context))
    transport, protocol = await connect(loopback_url)
    transport.close()
    transport.abort()
    await asyncio.wait_for(protocol.lost, TIMEOUT)
    await wait_until_fully_closed(transport)
    await asyncio.sleep(0.2)  # Let any second connection_lost() task finish
    gc.collect()  # Report exceptions from tasks nobody awaited
    assert protocol.events == ["made", "lost"]
    assert [context.get("message") for context in errors] == []


# ---------------------------------------------------------------------------
# Construction and introspection


async def test_connection_for_existing_serial_instance(loopback_url: str) -> None:
    serial_instance = serial.serial_for_url(loopback_url, baudrate=BAUDRATE)
    transport, protocol = await serial_asyncio.connection_for_serial(RecordingProtocol, serial_instance)
    assert isinstance(protocol, RecordingProtocol)
    await asyncio.wait_for(protocol.made, TIMEOUT)
    transport.write(b"existing")
    assert await protocol.wait_for_received(8) == b"existing"
    transport.close()
    await asyncio.wait_for(protocol.lost, TIMEOUT)
    await wait_until_fully_closed(transport)
    assert not serial_instance.is_open


async def test_port_is_closed_before_connection_lost_is_called(loopback_url: str) -> None:
    """By the time a protocol hears the connection is lost, the port must be released.

    Otherwise reopening the port from connection_lost(), or straight after it,
    fails on Windows, where serial ports are opened exclusively.
    """
    port_open_in_connection_lost: list[bool] = []

    class Protocol(RecordingProtocol):
        def connection_lost(self, exc: Exception | None) -> None:
            assert self.transport is not None
            port_open_in_connection_lost.append(self.transport.serial.is_open)
            super().connection_lost(exc)

    transport, protocol = await serial_asyncio.create_serial_connection(Protocol, loopback_url, baudrate=BAUDRATE)
    assert isinstance(transport, serial_asyncio.SerialTransport)
    assert isinstance(protocol, Protocol)
    await asyncio.wait_for(protocol.made, TIMEOUT)
    transport.close()
    await asyncio.wait_for(protocol.lost, TIMEOUT)
    await wait_until_fully_closed(transport)
    assert port_open_in_connection_lost == [False]


async def test_transport_introspection(loopback_url: str, connect: Connect) -> None:
    transport, protocol = await connect(loopback_url)
    assert transport.serial is not None
    assert transport.get_extra_info("serial") is transport.serial
    assert transport.get_extra_info("no-such-key", "default") == "default"
    assert transport.get_protocol() is protocol
    assert transport.loop is asyncio.get_running_loop()
    assert not transport.is_closing()
    assert not transport.can_write_eof()
    assert "SerialTransport" in repr(transport)


async def test_standard_transport_state_queries(loopback_url: str, connect: Connect) -> None:
    """is_reading() and get_write_buffer_limits() are part of the asyncio transport API."""
    transport, _ = await connect(loopback_url)
    assert transport.is_reading()
    transport.pause_reading()
    assert not transport.is_reading()
    transport.resume_reading()
    assert transport.is_reading()
    transport.set_write_buffer_limits(high=1000, low=100)
    assert transport.get_write_buffer_limits() == (100, 1000)


async def test_set_protocol_redirects_callbacks(loopback_url: str, connect: Connect) -> None:
    transport, first = await connect(loopback_url)
    second = RecordingProtocol()
    transport.set_protocol(second)
    assert transport.get_protocol() is second
    transport.write(b"to second")
    assert await second.wait_for_received(9) == b"to second"
    transport.close()
    await asyncio.wait_for(second.lost, TIMEOUT)
    assert first.received == b""
    assert not first.lost.done()


async def test_clear_read_buffer_discards_pending_input(paired_link: Link, connect: Connect) -> None:
    transport, protocol = await connect(paired_link.url)
    transport.pause_reading()
    await asyncio.to_thread(paired_link.peer.write, b"stale")
    await asyncio.sleep(0.3)
    transport.clear_read_buffer()
    transport.resume_reading()
    await asyncio.to_thread(paired_link.peer.write, b"fresh")
    assert await protocol.wait_for_received(5) == b"fresh"


# ---------------------------------------------------------------------------
# read_with_timeout


async def test_read_with_timeout_returns_requested_bytes(loopback_url: str) -> None:
    reader, writer = await serial_asyncio.open_serial_connection(url=loopback_url, baudrate=BAUDRATE)
    try:
        writer.write(b"complete")
        assert await serial_asyncio.read_with_timeout(reader, 8, timeout=TIMEOUT) == b"complete"
    finally:
        writer.close()
        await asyncio.wait_for(writer.wait_closed(), TIMEOUT)


async def test_read_with_timeout_returns_partial_data_on_timeout(loopback_url: str) -> None:
    reader, writer = await serial_asyncio.open_serial_connection(url=loopback_url, baudrate=BAUDRATE)
    try:
        writer.write(b"part")
        await asyncio.sleep(0.2)
        assert await serial_asyncio.read_with_timeout(reader, 100, timeout=0.5) == b"part"
    finally:
        writer.close()
        await asyncio.wait_for(writer.wait_closed(), TIMEOUT)

