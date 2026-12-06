# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

pyserial-asyncio is an async I/O extension for pySerial, providing asyncio support for serial port communication. It requires Python 3.11+ and depends on pySerial.

**Platform Support**: POSIX (Linux, macOS, BSD) and Windows. Windows uses reader and writer threads.

## Common Commands

### Install for development
```bash
uv sync
```

### Run tests
```bash
uv run pytest test/ -v
```

### Run tests with real serial ports
```bash
uv run pytest test/ -v --serial-port=/dev/ttyUSB0          # one port with TX wired to RX
uv run pytest test/ -v --serial-port-pair=COM10,COM11      # two connected ports
```
Tests select serial links by host capability (`pty`, `port-pair`, `loopback-port`) through fixtures in
`test/conftest.py`, never by platform. See DEVELOPER.rst. Known defects are strict `xfail`s.

### Type checking
```bash
uv run mypy
```

### Lint
```bash
uv run ruff check
```

### Build package
```bash
uv build
```

### Build documentation
```bash
uv run --group docs sphinx-build -W --keep-going -b html documentation documentation/_build/html
```
The API reference is generated from the docstrings (Google style, rendered by napoleon). Complete
programs shown in the docs live in `examples/` and are included with `literalinclude`;
`test/test_examples.py` runs them. `test/test_documentation_code.py` compiles every
`.. code-block:: python` in the README and docs, and runs those that call `asyncio.run()`.

## Architecture

The public API is re-exported from `serial_asyncio/__init__.py`, which reads `__version__` from the
installed package's metadata. The version itself is set only in `pyproject.toml`: bump it with
`uv version --bump patch|minor|major`, and read it with `uv version --short` (as the release workflow
does). The implementation lives in private modules:

- `serial_asyncio/_transport.py` - `SerialTransport`, an `asyncio.Transport`: lifecycle (close,
  abort, `connection_lost()`), the write buffer with high/low water marks and eager writes, and
  reading state.
- `serial_asyncio/_connection.py` - `create_serial_connection()`, `connection_for_serial()` and
  `open_serial_connection()`, including the special case for `socket://` URLs.
- `serial_asyncio/_streams.py` - `read_with_timeout()`.

- `serial_asyncio/_io/` - the I/O backends that move bytes for a transport. `_base.py` defines
  the `SerialIO` interface and the `IOClient` callbacks the transport provides; `__init__.py`
  chooses a backend with `create_serial_io()`.

The backend depends on whether the port has a usable file descriptor, not on the platform.
POSIX ports with one use `SelectorIO` (the event loop's `add_reader()`/`add_writer()`).
Everything else (all Windows ports, and URL handlers such as `loop://` and `rfc2217://`) uses
`ThreadedIO`: blocking reads on a reader thread and blocking writes on a writer thread, with results
handed to the event loop by `call_soon_threadsafe()`.
A backend may hold accepted bytes that are not yet written; `pending_size()` reports them, and
the transport counts them in its write buffer size so that flow control stays correct.

`examples/` holds runnable examples, type checked by mypy.

## Type Annotations

The library includes full type annotations and a `py.typed` marker for PEP 561 compliance.

## Version

Version 1.0.0 - Major breaking changes from 0.x:
- Removed `loop` parameter from all public APIs
- Python 3.11+ required
- See MIGRATION.md for upgrade guide
