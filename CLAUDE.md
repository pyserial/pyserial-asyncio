# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

pyserial-asyncio is an async I/O extension for pySerial, providing asyncio support for serial port communication. It requires Python 3.11+ and depends on pySerial.

**Platform Support**: POSIX (Linux, macOS, BSD) and Windows. Windows uses polling-based I/O.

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
cd documentation && make html
```

## Architecture

The library is contained in a single module: `serial_asyncio/__init__.py`

### Key Components

**SerialTransport** (`serial_asyncio/__init__.py`)
- Implements `asyncio.Transport` for serial communication
- Uses file descriptor-based I/O on POSIX (add_reader/add_writer)
- Uses polling with `call_later` on Windows
- Implements eager writes optimization for reduced latency
- Handles write buffering with high/low water marks for flow control

**Main Entry Points**:
- `create_serial_connection(protocol_factory, url, ...)` - Creates transport/protocol pair
- `open_serial_connection(url=..., ...)` - Higher-level API returning StreamReader/StreamWriter pair
- `connection_for_serial(protocol_factory, serial_instance)` - Creates connection from existing Serial instance
- `read_with_timeout(reader, n, timeout)` - Utility for reading with timeout

### Platform-Specific Code

The `SerialTransport` class contains platform-specific implementations:
- Windows (`os.name == "nt"`): Uses polling via `call_later` for both reading and writing
- POSIX: Uses event loop's `add_reader`/`add_writer` with serial file descriptors

## Type Annotations

The library includes full type annotations and a `py.typed` marker for PEP 561 compliance.

## Version

Version 1.0.0 - Major breaking changes from 0.x:
- Removed `loop` parameter from all public APIs
- Python 3.11+ required
- See MIGRATION.md for upgrade guide
