# This file is part of pySerial-asyncio - Cross platform serial port support for Python
# (C) 2016 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Shared pytest configuration."""

import os
from pathlib import Path

import pytest

import serial_asyncio

# Set this environment variable to require that the tests run against an
# installed distribution (e.g. a wheel) rather than the source tree.
REQUIRE_INSTALLED_ENV_VAR = "SERIAL_ASYNCIO_REQUIRE_INSTALLED"


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add command line option for serial port."""
    parser.addoption(
        "--serial-port",
        action="store",
        default=None,
        help="Serial port to use for testing (e.g., /dev/ttyUSB0)",
    )


def pytest_report_header(config: pytest.Config) -> str:
    package_dirpath = Path(serial_asyncio.__file__).resolve().parent
    return f"serial_asyncio {serial_asyncio.__version__} imported from {package_dirpath}"


def pytest_configure(config: pytest.Config) -> None:
    if not os.environ.get(REQUIRE_INSTALLED_ENV_VAR):
        return
    package_dirpath = Path(serial_asyncio.__file__).resolve().parent
    source_package_dirpath = (config.rootpath / "serial_asyncio").resolve()
    if package_dirpath == source_package_dirpath:
        raise pytest.UsageError(
            f"{REQUIRE_INSTALLED_ENV_VAR} is set, but serial_asyncio was imported from the "
            f"source tree ({package_dirpath}) instead of an installed distribution."
        )
