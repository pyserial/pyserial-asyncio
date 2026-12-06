# This file is part of pySerial-asyncio - Cross platform serial port support for Python
# (C) 2016 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Shared pytest configuration and fixtures.

Tests ask for the serial links they need through fixtures. Each fixture
stands for a host capability, not a platform. If this host lacks the
capability, the fixture skips the test and gives the reason.

Capabilities:

  pty            A pseudo-terminal pair. Available on POSIX hosts.
  port-pair      Two real serial ports connected to each other, such as two
                 adapters joined by a null-modem cable or a virtual pair like
                 com0com. Give them with --serial-port-pair=PORT_A,PORT_B or
                 the SERIAL_ASYNCIO_TEST_PORT_PAIR environment variable.
  loopback-port  A real serial port with its TX wired to its RX. Give it with
                 --serial-port=PORT or the SERIAL_ASYNCIO_TEST_PORT
                 environment variable.

pyserial's loop:// handler and TCP sockets are always available.

A skipped capability is easy to overlook in CI. List capabilities in the
SERIAL_ASYNCIO_REQUIRE_CAPABILITIES environment variable, separated by
commas, to make their absence a test failure instead of a skip.
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
import serial

import serial_asyncio

from transport_test_support import BAUDRATE, FarEndPump, Link, Peer, PtyMasterPeer, SerialPeer

# Set this environment variable to require that the tests run against an
# installed distribution (e.g. a wheel) rather than the source tree.
REQUIRE_INSTALLED_ENV_VAR = "SERIAL_ASYNCIO_REQUIRE_INSTALLED"
REQUIRE_CAPABILITIES_ENV_VAR = "SERIAL_ASYNCIO_REQUIRE_CAPABILITIES"
PORT_ENV_VAR = "SERIAL_ASYNCIO_TEST_PORT"
PORT_PAIR_ENV_VAR = "SERIAL_ASYNCIO_TEST_PORT_PAIR"

CAPABILITIES = ("pty", "port-pair", "loopback-port")

# ---------------------------------------------------------------------------
# Configuration


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("serial_asyncio", "serial port capabilities")
    group.addoption(
        "--serial-port",
        action="store",
        default=os.environ.get(PORT_ENV_VAR),
        help=f"A serial port with TX looped back to RX (or set {PORT_ENV_VAR}).",
    )
    group.addoption(
        "--serial-port-pair",
        action="store",
        default=os.environ.get(PORT_PAIR_ENV_VAR),
        help=f"Two connected serial ports, comma separated, e.g. COM10,COM11 (or set {PORT_PAIR_ENV_VAR}).",
    )


def _required_capabilities() -> set[str]:
    value = os.environ.get(REQUIRE_CAPABILITIES_ENV_VAR, "")
    return {name.strip() for name in value.split(",") if name.strip()}


def pytest_report_header(config: pytest.Config) -> list[str]:
    package_dirpath = Path(serial_asyncio.__file__).resolve().parent
    available = [name for name in CAPABILITIES if _capability_unavailable_reason(config, name) is None]
    return [
        f"serial_asyncio {serial_asyncio.__version__} imported from {package_dirpath}",
        f"serial capabilities: {', '.join(available) or 'none'}"
        f" (required: {', '.join(sorted(_required_capabilities())) or 'none'})",
    ]


def pytest_configure(config: pytest.Config) -> None:
    unknown = _required_capabilities() - set(CAPABILITIES)
    if unknown:
        raise pytest.UsageError(
            f"{REQUIRE_CAPABILITIES_ENV_VAR} names unknown capabilities {sorted(unknown)};"
            f" known capabilities are {list(CAPABILITIES)}"
        )
    if os.environ.get(REQUIRE_INSTALLED_ENV_VAR):
        package_dirpath = Path(serial_asyncio.__file__).resolve().parent
        source_package_dirpath = (config.rootpath / "serial_asyncio").resolve()
        if package_dirpath == source_package_dirpath:
            raise pytest.UsageError(
                f"{REQUIRE_INSTALLED_ENV_VAR} is set, but serial_asyncio was imported from the "
                f"source tree ({package_dirpath}) instead of an installed distribution."
            )


def _capability_unavailable_reason(config: pytest.Config, name: str) -> str | None:
    """Return why a capability is unavailable on this host, or None if it is available."""
    if name == "pty":
        if not hasattr(os, "openpty"):
            return "pseudo-terminals are not supported on this host"
        return None
    if name == "port-pair":
        value = config.getoption("--serial-port-pair")
        if not value:
            return f"no serial port pair given (--serial-port-pair or {PORT_PAIR_ENV_VAR})"
        if len(value.split(",")) != 2:
            raise pytest.UsageError(f"--serial-port-pair needs two comma-separated ports, not {value!r}")
        return None
    if name == "loopback-port":
        if not config.getoption("--serial-port"):
            return f"no loopback serial port given (--serial-port or {PORT_ENV_VAR})"
        return None
    raise ValueError(f"Unknown capability {name!r}")


def require_capability(request: pytest.FixtureRequest, name: str) -> None:
    """Skip the requesting test if the capability is unavailable, or fail if it is required."""
    reason = _capability_unavailable_reason(request.config, name)
    if reason is None:
        return
    if name in _required_capabilities():
        pytest.fail(f"required capability {name!r} is unavailable: {reason}")
    pytest.skip(f"capability {name!r} unavailable: {reason}")


# ---------------------------------------------------------------------------
# Link fixtures


@contextlib.contextmanager
def _pty_link() -> Iterator[Link]:
    import tty

    master_fd, slave_fd = os.openpty()
    # Raw mode from the start, so the line discipline does not echo or
    # translate anything before pyserial configures the port.
    tty.setraw(slave_fd)
    peer = PtyMasterPeer(master_fd)
    try:
        # Keep slave_fd open so the master never sees a hang-up when the
        # code under test closes its own handle on the slave.
        yield Link("pty", os.ttyname(slave_fd), peer)
    finally:
        peer.close()
        os.close(slave_fd)


@contextlib.contextmanager
def _port_pair_link(config: pytest.Config) -> Iterator[Link]:
    port_a, port_b = (port.strip() for port in config.getoption("--serial-port-pair").split(","))
    # Real ports keep data across opens, e.g. after an interrupted test run.
    # Start every test with empty buffers at both ends.
    with serial.Serial(port_a, BAUDRATE) as port:
        port.reset_input_buffer()
        port.reset_output_buffer()
    peer = SerialPeer(port_b)
    peer.reset()
    try:
        yield Link("port-pair", port_a, peer)
    finally:
        peer.close()


@pytest.fixture(params=["loop", "pty", "port-pair", "loopback-port"])
def loopback_url(request: pytest.FixtureRequest) -> Iterator[str]:
    """A URL whose written bytes come back to it, over each available kind of link.

    For links with a far end, an echo thread on the far end sends the bytes
    back.
    """
    kind = request.param
    if kind == "loop":
        # Known defect, issue #34. SerialTransport calls fileno(), which loop://
        # does not support on POSIX. With write_timeout=0, loop:// write() raises
        # SerialTimeoutException on every platform. Not strict, because tests that
        # transfer no data already pass. Remove this once #34 is fixed.
        request.applymarker(pytest.mark.xfail(reason="loop:// cannot transfer data yet (issue #34)", strict=False))
        yield "loop://"
        return
    require_capability(request, kind)
    if kind == "loopback-port":
        yield request.config.getoption("--serial-port")
        return
    link_context = _pty_link() if kind == "pty" else _port_pair_link(request.config)
    with link_context as link:
        assert link.peer is not None
        echoer = FarEndPump(link.peer, echo=True)
        try:
            yield link.url
        finally:
            echoer.stop()


@pytest.fixture
def far_ends() -> list[Peer]:
    """The far ends of the paired links the current test uses.

    The connect fixture keeps reading from them while it closes the
    transports, so unsent data can never stop a transport from closing.
    """
    return []


@pytest.fixture(params=["pty", "port-pair"])
def paired_link(request: pytest.FixtureRequest, far_ends: list[Peer]) -> Iterator[Link]:
    """A link whose far end the test drives directly."""
    require_capability(request, request.param)
    link_context = _pty_link() if request.param == "pty" else _port_pair_link(request.config)
    with link_context as link:
        assert link.peer is not None
        far_ends.append(link.peer)
        yield link

