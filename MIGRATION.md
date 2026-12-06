# Migration Guide: pyserial-asyncio 0.x to 1.0

This guide helps you migrate from pyserial-asyncio 0.x to 1.0.

## Breaking Changes

### Python Version Requirement

- **0.x**: Python 3.5+
- **1.0**: Python 3.11+

### Removed `loop` Parameter

The `loop` parameter has been removed from all public APIs. This aligns with
Python's deprecation of explicit event loop passing in asyncio functions.

#### `create_serial_connection`

```python
# OLD (0.x)
loop = asyncio.get_event_loop()
transport, protocol = loop.run_until_complete(
    serial_asyncio.create_serial_connection(loop, MyProtocol, '/dev/ttyUSB0')
)

# NEW (1.0)
async def main():
    transport, protocol = await serial_asyncio.create_serial_connection(
        MyProtocol, '/dev/ttyUSB0'
    )

asyncio.run(main())
```

#### `connection_for_serial`

```python
# OLD (0.x)
loop = asyncio.get_event_loop()
transport, protocol = loop.run_until_complete(
    serial_asyncio.connection_for_serial(loop, MyProtocol, serial_instance)
)

# NEW (1.0)
async def main():
    transport, protocol = await serial_asyncio.connection_for_serial(
        MyProtocol, serial_instance
    )

asyncio.run(main())
```

#### `open_serial_connection`

```python
# OLD (0.x)
loop = asyncio.get_event_loop()
reader, writer = loop.run_until_complete(
    serial_asyncio.open_serial_connection(loop=loop, url='/dev/ttyUSB0')
)

# NEW (1.0)
async def main():
    reader, writer = await serial_asyncio.open_serial_connection(
        url='/dev/ttyUSB0'
    )

asyncio.run(main())
```

### `open_serial_connection` URL Parameter

The `url` parameter is now a required keyword argument:

```python
# OLD (0.x) - url could be passed via **kwargs
reader, writer = await serial_asyncio.open_serial_connection(
    loop=loop, url='/dev/ttyUSB0'
)

# NEW (1.0) - url is required keyword argument
reader, writer = await serial_asyncio.open_serial_connection(
    url='/dev/ttyUSB0'
)
```

### `SerialTransport.flush()` Removed

In 0.x, `SerialTransport.flush()` discarded the data waiting in the transport's write buffer. pySerial's
`Serial.flush()` does the opposite: it waits until all output has been sent. To end that confusion,
`flush()` is gone, and two methods take its place, named after their pySerial counterparts.

- `reset_output_buffer()` discards everything written but not yet sent: the transport's write buffer,
  and the serial port's output buffer, as `Serial.reset_output_buffer()` does. In 0.x, `flush()` left
  data in the port's output buffer to be sent.
- `await drain_output()` waits until everything written has been sent out of the port, as
  `Serial.flush()` does. It raises `ConnectionResetError` if the connection is lost first.

```python
# OLD (0.x) - discard unsent data
transport.flush()

# NEW (1.0)
transport.reset_output_buffer()

# NEW (1.0) - wait until everything written has been sent
await transport.drain_output()
```

Transports for `socket://` URLs are ordinary asyncio socket transports, and no longer have a
`flush()` that does nothing.

## New Features

### Type Annotations

The library now includes full type annotations and a `py.typed` marker for
PEP 561 compliance. This enables better IDE support and static type checking.

### `get_protocol()` and `set_protocol()`

SerialTransport now supports the standard `get_protocol()` and `set_protocol()`
methods from asyncio.BaseTransport:

```python
transport, protocol = await serial_asyncio.create_serial_connection(
    MyProtocol, '/dev/ttyUSB0'
)

# Get current protocol
current = transport.get_protocol()

# Switch to a new protocol mid-connection
transport.set_protocol(new_protocol)
```

### `clear_read_buffer()`

Clear the serial input buffer to discard unread data:

```python
transport, protocol = await serial_asyncio.create_serial_connection(
    MyProtocol, '/dev/ttyUSB0'
)

# Clear any buffered input data
transport.clear_read_buffer()
```

### `read_with_timeout()`

A utility function for reading with a timeout that returns partial data:

```python
reader, writer = await serial_asyncio.open_serial_connection(
    url='/dev/ttyUSB0'
)

# Read up to 100 bytes, or whatever is available within 1 second
data = await serial_asyncio.read_with_timeout(reader, 100, timeout=1.0)
```

### Eager Writes

Write operations now attempt to send data immediately when the write buffer
is empty, reducing latency for high-frequency writes.

## Compatibility

### Checking Version

```python
import serial_asyncio
print(serial_asyncio.__version__)  # '1.0.0'
```

### Supporting Both Versions

If you need to support both 0.x and 1.0:

```python
import serial_asyncio

async def create_connection(protocol_factory, url, **kwargs):
    if serial_asyncio.__version__.startswith('0.'):
        import asyncio
        loop = asyncio.get_event_loop()
        return await serial_asyncio.create_serial_connection(
            loop, protocol_factory, url, **kwargs
        )
    else:
        return await serial_asyncio.create_serial_connection(
            protocol_factory, url, **kwargs
        )
```

## Package Management

### Installation

```bash
# Using pip
pip install pyserial-asyncio>=1.0

# Using uv
uv add pyserial-asyncio>=1.0
```

### Development

The project now uses `pyproject.toml` and can be developed with `uv`:

```bash
# Install development dependencies
uv sync --extra dev

# Run tests
uv run pytest

# Run type checking
uv run mypy serial_asyncio/

# Run linting
uv run ruff check serial_asyncio/
```
