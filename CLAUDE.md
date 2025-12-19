# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

pyserial-asyncio is an async I/O extension for pySerial, providing asyncio support for serial port communication. It requires Python 3.5+ and depends on pySerial.

**Platform Support**: Primarily POSIX (Linux, macOS, BSD). Windows support uses polling instead of native file descriptor I/O.

## Common Commands

### Install for development
```bash
pip install -e .
```

### Run tests
```bash
python -m unittest test.test_asyncio -v
```

### Run tests with a physical serial device (loopback)
```bash
python -m test.test_asyncio /dev/ttyUSB0
```

### Lint
```bash
flake8 serial_asyncio/
```

### Build documentation
```bash
cd documentation && make html
```

## Architecture

The library is contained in a single module: `serial_asyncio/__init__.py`

### Key Components

**SerialTransport** (`serial_asyncio/__init__.py:33`)
- Implements `asyncio.Transport` for serial communication
- Uses file descriptor-based I/O on POSIX (add_reader/add_writer)
- Uses polling with `call_later` on Windows
- Handles write buffering with high/low water marks for flow control

**Main Entry Points**:
- `create_serial_connection()` - Creates transport/protocol pair, supports both serial URLs and socket:// URLs
- `open_serial_connection()` - Higher-level API returning StreamReader/StreamWriter pair
- `connection_for_serial()` - Creates connection from existing Serial instance

### Platform-Specific Code

The `SerialTransport` class contains platform-specific implementations (line 287-340):
- Windows (`os.name == "nt"`): Uses polling via `call_later` for both reading and writing
- POSIX: Uses event loop's `add_reader`/`add_writer` with serial file descriptors

## Linting Configuration

Flake8 settings (from setup.cfg):
- Max line length: 120
- Ignored: E265, E126, E241

## Version Management

Version is single-sourced in `serial_asyncio/__init__.py` (currently `__version__ = '0.6'`).
