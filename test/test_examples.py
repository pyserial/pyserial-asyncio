# This file is part of pySerial-asyncio - Cross platform serial port support for Python
# (C) 2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Run the examples in examples/, which the documentation includes.

Each example has a main(port) coroutine. These tests call it over the links
this host provides, so the code in the documentation is known to work.
"""

from __future__ import annotations

import asyncio
import importlib.util
import subprocess
import sys
import threading
from pathlib import Path
from types import ModuleType

import pytest

from transport_test_support import Link, Peer

EXAMPLES_DIRPATH = Path(__file__).resolve().parent.parent / "examples"

pytestmark = pytest.mark.skipif(not EXAMPLES_DIRPATH.is_dir(), reason="the examples directory is not present")


def load_example(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"example_{name}", EXAMPLES_DIRPATH / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_hello_serial(loopback_url: str, capsys: pytest.CaptureFixture[str]) -> None:
    await asyncio.wait_for(load_example("hello_serial").main(loopback_url), 30)
    out = capsys.readouterr().out
    assert "data received" in out
    assert "port closed" in out


async def test_streams_hello(loopback_url: str, capsys: pytest.CaptureFixture[str]) -> None:
    await asyncio.wait_for(load_example("streams_hello").main(loopback_url), 30)
    assert "received b'Hello, World!\\n'" in capsys.readouterr().out


async def test_line_protocol(loopback_url: str) -> None:
    lines = await asyncio.wait_for(load_example("line_protocol").main(loopback_url), 30)
    assert lines == ["one", "two", "three"]


def test_example_runs_as_a_script() -> None:
    result = subprocess.run(
        [sys.executable, str(EXAMPLES_DIRPATH / "streams_hello.py"), "loop://"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "received b'Hello, World!\\n'" in result.stdout


# ---------------------------------------------------------------------------
# AT commands, against a fake modem on the far end of a paired link


FAKE_MODEM_RESPONSES = {
    "AT": "\r\nOK\r\n",
    "ATI": "\r\nFake Modem 1.0\r\nRevision 42\r\n\r\nOK\r\n",
    "AT+CPIN?": "\r\n+CME ERROR: 10\r\n",
}


class FakeModem:
    """Answer AT commands on the far end of a link, echoing each command first, as modems do."""

    def __init__(self, peer: Peer) -> None:
        self._peer = peer
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="fake-modem", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        pending = b""
        while not self._stop.is_set():
            pending += self._peer.read(256, timeout=0.01)
            while b"\r" in pending:
                raw, pending = pending.split(b"\r", 1)
                command = raw.decode("ascii").strip()
                reply = FAKE_MODEM_RESPONSES.get(command, "\r\nERROR\r\n")
                self._peer.write(raw + b"\r" + reply.encode("ascii"))

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5.0)


async def test_at_commands(paired_link: Link) -> None:
    at_commands = load_example("at_commands")
    assert paired_link.peer is not None
    modem_far_end = FakeModem(paired_link.peer)
    try:
        modem = await at_commands.AtModem.open(paired_link.url, baudrate=115200)
        try:
            assert await modem.command("AT") == []
            assert await modem.command("ATI") == ["Fake Modem 1.0", "Revision 42"]
            with pytest.raises(at_commands.AtError) as raised:
                await modem.command("AT+CPIN?")
            assert raised.value.result == "+CME ERROR: 10"
            with pytest.raises(at_commands.AtError):
                await modem.command("AT+NONSENSE")
        finally:
            await asyncio.wait_for(modem.close(), 10)
    finally:
        modem_far_end.stop()
