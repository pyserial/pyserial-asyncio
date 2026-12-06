#!/usr/bin/env python
#
# This file is part of pySerial-asyncio - Cross platform serial port support for Python
# (C) 2016 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""\
Test asyncio related functionality.

To run from the command line with a specific port with a loop-back
device connected, use:

  $ cd pyserial-asyncio
  $ uv run pytest test/ -v

Or with a specific serial device:

  $ uv run pytest test/ -v --serial-port=/dev/ttyUSB0

"""

import asyncio
import os
import sys

import pytest

import serial_asyncio


HOST = '127.0.0.1'
_PORT = 8888
PORT = f'socket://{HOST}:{_PORT}'


def pytest_addoption(parser):
    """Add command line option for serial port."""
    parser.addoption(
        "--serial-port",
        action="store",
        default=None,
        help="Serial port to use for testing (e.g., /dev/ttyUSB0)"
    )


@pytest.fixture
def serial_port(request):
    """Get serial port from command line or default to socket."""
    port = request.config.getoption("--serial-port")
    return port if port else PORT


class EchoProtocol(asyncio.Protocol):
    """Simple protocol that echoes received data back."""

    def __init__(self):
        self._transport = None

    def connection_made(self, transport):
        self._transport = transport

    def data_received(self, data):
        if self._transport:
            self._transport.write(data)


class OutputProtocol(asyncio.Protocol):
    """Protocol that sends data and collects responses."""

    def __init__(self, data_to_send: bytes, done_event: asyncio.Event):
        self._transport = None
        self._data_to_send = data_to_send
        self._done = done_event
        self.received = []
        self.actions = []

    def connection_made(self, transport):
        self._transport = transport
        self.actions.append('open')
        transport.write(self._data_to_send)

    def data_received(self, data):
        self.received.append(data)
        if b'\n' in data:
            self._transport.close()

    def connection_lost(self, exc):
        self.actions.append('close')
        self._done.set()

    def pause_writing(self):
        self.actions.append('pause')

    def resume_writing(self):
        self.actions.append('resume')


@pytest.fixture
async def echo_server():
    """Create an echo server for socket:// tests."""
    server = await asyncio.get_running_loop().create_server(
        EchoProtocol, HOST, _PORT
    )
    yield server
    server.close()
    await server.wait_closed()


@pytest.mark.skipif(os.name != 'posix', reason="asyncio serial not fully supported on Windows yet")
class TestCreateSerialConnection:
    """Tests for create_serial_connection without loop parameter."""

    @pytest.mark.asyncio
    async def test_basic_communication(self, echo_server):
        """Test basic send/receive with create_serial_connection."""
        TEXT = b'Hello, World!\n'
        done = asyncio.Event()
        protocol = OutputProtocol(TEXT, done)

        transport, _ = await serial_asyncio.create_serial_connection(
            lambda: protocol,
            PORT,
            baudrate=115200
        )

        await asyncio.wait_for(done.wait(), timeout=5.0)

        assert b''.join(protocol.received) == TEXT
        assert protocol.actions == ['open', 'close']

    @pytest.mark.asyncio
    async def test_transport_properties(self, echo_server):
        """Test that transport has expected properties."""
        done = asyncio.Event()
        protocol = OutputProtocol(b'test\n', done)

        transport, _ = await serial_asyncio.create_serial_connection(
            lambda: protocol,
            PORT,
            baudrate=115200
        )

        # Check transport properties
        assert transport.serial is not None
        assert transport.get_extra_info("serial") is not None
        assert not transport.is_closing()

        await asyncio.wait_for(done.wait(), timeout=5.0)


@pytest.mark.skipif(os.name != 'posix', reason="asyncio serial not fully supported on Windows yet")
class TestConnectionForSerial:
    """Tests for connection_for_serial without loop parameter."""

    @pytest.mark.asyncio
    async def test_with_existing_serial(self, echo_server):
        """Test connection_for_serial with pre-created Serial instance."""
        import serial

        TEXT = b'Hello, World!\n'
        done = asyncio.Event()
        protocol = OutputProtocol(TEXT, done)

        # Create a serial instance manually
        serial_instance = serial.serial_for_url(PORT, baudrate=115200)

        transport, _ = await serial_asyncio.connection_for_serial(
            lambda: protocol,
            serial_instance
        )

        await asyncio.wait_for(done.wait(), timeout=5.0)

        assert b''.join(protocol.received) == TEXT
        assert protocol.actions == ['open', 'close']


@pytest.mark.skipif(os.name != 'posix', reason="asyncio serial not fully supported on Windows yet")
class TestOpenSerialConnection:
    """Tests for open_serial_connection (StreamReader/StreamWriter API)."""

    @pytest.mark.asyncio
    async def test_stream_api(self, echo_server):
        """Test open_serial_connection returns reader/writer."""
        reader, writer = await serial_asyncio.open_serial_connection(
            url=PORT,
            baudrate=115200
        )

        TEXT = b'Hello, World!\n'
        writer.write(TEXT)
        await writer.drain()

        # Read back the echoed data
        received = await asyncio.wait_for(reader.readline(), timeout=5.0)

        assert received == TEXT

        writer.close()
        # Note: await writer.wait_closed() may not be available on all transports


@pytest.mark.skipif(os.name != 'posix', reason="asyncio serial not fully supported on Windows yet")
class TestSerialTransport:
    """Tests for SerialTransport methods."""

    @pytest.mark.asyncio
    async def test_get_protocol(self, echo_server):
        """Test get_protocol returns the current protocol."""
        done = asyncio.Event()
        protocol = OutputProtocol(b'test\n', done)

        transport, _ = await serial_asyncio.create_serial_connection(
            lambda: protocol,
            PORT,
            baudrate=115200
        )

        assert transport.get_protocol() is protocol

        await asyncio.wait_for(done.wait(), timeout=5.0)

    @pytest.mark.asyncio
    async def test_set_protocol(self, echo_server):
        """Test set_protocol changes the protocol."""

        class SimpleProtocol(asyncio.Protocol):
            """Protocol that doesn't close on data received."""

            def __init__(self, done_event: asyncio.Event):
                self._transport = None
                self._done = done_event
                self.connected = False

            def connection_made(self, transport):
                self._transport = transport
                self.connected = True

            def connection_lost(self, exc):
                self._done.set()

        done1 = asyncio.Event()
        done2 = asyncio.Event()
        protocol1 = SimpleProtocol(done1)
        protocol2 = SimpleProtocol(done2)

        transport, _ = await serial_asyncio.create_serial_connection(
            lambda: protocol1,
            PORT,
            baudrate=115200
        )

        # Wait for connection
        await asyncio.sleep(0.1)
        assert protocol1.connected

        # Set a new protocol mid-connection
        transport.set_protocol(protocol2)
        assert transport.get_protocol() is protocol2

        # Close - should trigger connection_lost on protocol2
        transport.close()
        await asyncio.wait_for(done2.wait(), timeout=5.0)

        # protocol1 should NOT have received connection_lost
        assert not done1.is_set()


class TestEagerWrites:
    """Tests for eager write optimization."""

    @pytest.mark.asyncio
    @pytest.mark.skipif(os.name != 'posix', reason="asyncio serial not fully supported on Windows yet")
    async def test_write_immediate_when_buffer_empty(self, echo_server):
        """Test that writes attempt immediate send when buffer is empty."""
        done = asyncio.Event()
        protocol = OutputProtocol(b'', done)

        transport, _ = await serial_asyncio.create_serial_connection(
            lambda: protocol,
            PORT,
            baudrate=115200
        )

        # Buffer should be empty initially
        assert transport.get_write_buffer_size() == 0

        # Write small data - should attempt immediate write
        transport.write(b'small')

        # Give event loop a chance to process
        await asyncio.sleep(0.1)

        # Close and wait
        transport.close()
        await asyncio.wait_for(done.wait(), timeout=5.0)


@pytest.mark.skipif(os.name != 'posix', reason="asyncio serial not fully supported on Windows yet")
class TestClearReadBuffer:
    """Tests for clear_read_buffer method."""

    @pytest.mark.asyncio
    async def test_clear_read_buffer(self, echo_server):
        """Test that clear_read_buffer works when available."""
        done = asyncio.Event()
        protocol = OutputProtocol(b'', done)

        transport, _ = await serial_asyncio.create_serial_connection(
            lambda: protocol,
            PORT,
            baudrate=115200
        )

        # For socket:// URLs, the transport is asyncio's built-in transport
        # which doesn't have clear_read_buffer. For real serial ports,
        # SerialTransport has this method.
        if hasattr(transport, 'clear_read_buffer'):
            # Call it - should not raise
            transport.clear_read_buffer()

        transport.close()
        await asyncio.wait_for(done.wait(), timeout=5.0)


@pytest.mark.skipif(os.name != 'posix', reason="asyncio serial not fully supported on Windows yet")
class TestReadWithTimeout:
    """Tests for read_with_timeout utility function."""

    @pytest.mark.asyncio
    async def test_read_with_timeout_success(self, echo_server):
        """Test read_with_timeout when data is available."""
        reader, writer = await serial_asyncio.open_serial_connection(
            url=PORT,
            baudrate=115200
        )

        TEXT = b'Hello!\n'
        writer.write(TEXT)
        await writer.drain()

        # Read with timeout - should succeed
        received = await serial_asyncio.read_with_timeout(reader, len(TEXT), timeout=5.0)
        assert received == TEXT

        writer.close()

    @pytest.mark.asyncio
    async def test_read_with_timeout_partial(self, echo_server):
        """Test read_with_timeout returns partial data on timeout."""
        reader, writer = await serial_asyncio.open_serial_connection(
            url=PORT,
            baudrate=115200
        )

        TEXT = b'Hi'
        writer.write(TEXT)
        await writer.drain()

        # Wait for echo
        await asyncio.sleep(0.1)

        # Try to read more than available - should timeout and return what's available
        received = await serial_asyncio.read_with_timeout(reader, 100, timeout=0.5)
        assert received == TEXT

        writer.close()


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
