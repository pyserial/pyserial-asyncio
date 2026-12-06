# This file is part of pySerial-asyncio - Cross platform serial port support for Python
# (C) 2016 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Shared pytest configuration."""

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add command line option for serial port."""
    parser.addoption(
        "--serial-port",
        action="store",
        default=None,
        help="Serial port to use for testing (e.g., /dev/ttyUSB0)",
    )
