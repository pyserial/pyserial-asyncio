# This file is part of pySerial-asyncio - Cross platform serial port support for Python
# (C) 2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Helpers shared by the test modules and conftest.py.

pyproject.toml puts the test directory on sys.path, so tests can import this
module. That never exposes the package source, which lives outside test/.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import select
import socket
import threading
import time
from dataclasses import dataclass
from typing import Protocol

import serial
import serial.rfc2217

import serial_asyncio

BAUDRATE = 115200
TIMEOUT = 5.0


# ---------------------------------------------------------------------------
# The far end of a serial link


class Peer(Protocol):
    """The far end of a serial link, driven synchronously by the test."""

    def read(self, size: int, timeout: float) -> bytes: ...

    def write(self, data: bytes) -> None: ...

    def close(self) -> None: ...


class SerialPeer:
    """The far end of a link, as a serial port opened with blocking pyserial."""

    def __init__(self, port: str) -> None:
        self._serial = serial.Serial(port, BAUDRATE, timeout=0)

    def read(self, size: int, timeout: float) -> bytes:
        self._serial.timeout = timeout
        return self._serial.read(size)

    def write(self, data: bytes) -> None:
        self._serial.write(data)
        self._serial.flush()

    def reset(self) -> None:
        """Discard anything in the port's input and output buffers."""
        self._serial.reset_input_buffer()
        self._serial.reset_output_buffer()

    def close(self) -> None:
        self._serial.close()


class PtyMasterPeer:
    """The far end of a link, as the master side of a pseudo-terminal."""

    def __init__(self, master_fd: int) -> None:
        self._fd = master_fd

    def read(self, size: int, timeout: float) -> bytes:
        readable, _, _ = select.select([self._fd], [], [], timeout)
        if not readable:
            return b""
        try:
            return os.read(self._fd, size)
        except OSError:  # EIO on Linux when no process has the slave side open
            return b""

    def write(self, data: bytes) -> None:
        view = memoryview(data)
        while view:
            _, writable, _ = select.select([], [self._fd], [], 5.0)
            if not writable:
                raise TimeoutError("pty master not writable")
            view = view[os.write(self._fd, view):]

    def close(self) -> None:
        os.close(self._fd)


class FarEndPump:
    """Keep reading from a peer on a background thread, echoing or discarding what arrives."""

    def __init__(self, peer: Peer, *, echo: bool) -> None:
        self._peer = peer
        self._echo = echo
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="serial-far-end", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            data = self._peer.read(4096, timeout=0.01)
            if data and self._echo:
                self._peer.write(data)

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5.0)


class Rfc2217LoopbackServer:
    """An RFC 2217 server, on a local TCP port, in front of a loop:// port.

    Serves one client. Whatever the client writes comes back to it, so
    rfc2217://127.0.0.1:PORT behaves as a loopback link.
    """

    def __init__(self) -> None:
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.url = f"rfc2217://127.0.0.1:{self._listener.getsockname()[1]}"
        self._stop = threading.Event()
        self._client: socket.socket | None = None
        self._thread = threading.Thread(target=self._serve, name="rfc2217-server", daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        try:
            client, _ = self._listener.accept()
        except OSError:  # Closed before a client connected
            return
        self._client = client
        port = serial.serial_for_url("loop://", timeout=0.05)

        class Connection:
            write = client.sendall

        manager = serial.rfc2217.PortManager(port, Connection())

        def port_to_network() -> None:
            with contextlib.suppress(OSError):
                while not self._stop.is_set():
                    data = port.read(port.in_waiting or 1)
                    if data:
                        client.sendall(b"".join(manager.escape(data)))

        sender = threading.Thread(target=port_to_network, name="rfc2217-server-sender", daemon=True)
        sender.start()
        with contextlib.suppress(OSError):
            while not self._stop.is_set():
                data = client.recv(4096)
                if not data:
                    break
                port.write(b"".join(manager.filter(data)))
        self._stop.set()
        sender.join(timeout=5.0)
        port.close()
        client.close()

    def close(self) -> None:
        self._stop.set()
        self._listener.close()
        if self._client is not None:
            with contextlib.suppress(OSError):
                self._client.shutdown(socket.SHUT_RDWR)
        self._thread.join(timeout=5.0)


@dataclass
class Link:
    """A serial link: the URL the code under test opens, and the far end, if any.

    peer is None when the endpoint loops back to itself (loop:// or a port
    with TX wired to RX).
    """

    kind: str
    url: str
    peer: Peer | None


# ---------------------------------------------------------------------------
# The code-under-test side


class RecordingProtocol(asyncio.Protocol):
    """Records everything the transport tells it."""

    def __init__(self) -> None:
        loop = asyncio.get_running_loop()
        self.transport: serial_asyncio.SerialTransport | None = None
        self.made: asyncio.Future[None] = loop.create_future()
        self.lost: asyncio.Future[Exception | None] = loop.create_future()
        self.received = bytearray()
        self.events: list[str] = []
        self._data_arrived = asyncio.Event()
        self.resumed = asyncio.Event()

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        assert isinstance(transport, serial_asyncio.SerialTransport)
        self.transport = transport
        self.events.append("made")
        self.made.set_result(None)

    def data_received(self, data: bytes) -> None:
        self.received.extend(data)
        self._data_arrived.set()

    def connection_lost(self, exc: Exception | None) -> None:
        # Record every call, so that tests can detect duplicates, but only
        # resolve the future once
        self.events.append("lost")
        if not self.lost.done():
            self.lost.set_result(exc)

    def pause_writing(self) -> None:
        self.events.append("pause_writing")

    def resume_writing(self) -> None:
        self.events.append("resume_writing")
        self.resumed.set()

    async def wait_for_received(self, size: int, within: float = TIMEOUT) -> bytes:
        """Wait until at least size bytes have arrived, and return everything received.

        Fails at once if the connection is lost first, instead of waiting for
        the timeout.
        """
        try:
            async with asyncio.timeout(within):
                await self._wait_for_size(size)
        except TimeoutError:
            raise AssertionError(
                f"received {len(self.received)} of {size} bytes within {within} s: {bytes(self.received[:64])!r}"
            ) from None
        return bytes(self.received)

    async def _wait_for_size(self, size: int) -> None:
        while len(self.received) < size:
            if self.lost.done():
                raise AssertionError(
                    f"connection lost ({self.lost.result()!r}) after receiving "
                    f"{len(self.received)} of {size} bytes"
                )
            self._data_arrived.clear()
            data_arrived = asyncio.ensure_future(self._data_arrived.wait())
            try:
                await asyncio.wait([data_arrived, self.lost], return_when=asyncio.FIRST_COMPLETED)
            finally:
                data_arrived.cancel()


async def wait_until_fully_closed(transport: serial_asyncio.SerialTransport) -> None:
    """Wait until the transport has released the serial port.

    The transport currently calls connection_lost() before it closes the port
    (issue #112, test_port_is_closed_before_connection_lost_is_called), so waiting for
    connection_lost() is not enough. Ports are exclusive on Windows, so a port
    still closing would make the next test fail to open it. The transport
    drops its protocol only once the port is closed.
    """
    async with asyncio.timeout(TIMEOUT):
        while transport.get_protocol() is not None:  # noqa: ASYNC110 - no event to wait on
            await asyncio.sleep(0.01)


def payload(size: int) -> bytes:
    """Bytes that make reordering, loss and duplication visible."""
    return bytes(i % 251 for i in range(size))


def read_exactly(peer: Peer, size: int, timeout: float = TIMEOUT) -> bytes:
    data = bytearray()
    deadline = time.monotonic() + timeout
    while len(data) < size and time.monotonic() < deadline:
        data.extend(peer.read(size - len(data), timeout=0.1))
    return bytes(data)
