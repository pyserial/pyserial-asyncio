====================
Notes for developers
====================

Development environment
=======================

The project uses uv_. To create a virtual environment with the package and
the test and lint tools installed::

    uv sync

Run the checks that CI runs::

    uv run ruff check
    uv run mypy
    uv run pytest -v

Test capabilities
-----------------

The tests choose serial links by what the host can provide, not by
platform. A test whose capability is missing is skipped, and the report
gives the reason. The pytest header lists the capabilities found.

``pty``
    Pseudo-terminal pairs. Available on Linux, macOS and other POSIX hosts.

``port-pair``
    Two real serial ports connected to each other: two USB-serial adapters
    joined by a null-modem cable, or a virtual pair such as com0com on
    Windows::

        uv run pytest --serial-port-pair=COM10,COM11

``loopback-port``
    One real serial port with TX wired to RX::

        uv run pytest --serial-port=/dev/ttyUSB0

The ports can also be set with the ``SERIAL_ASYNCIO_TEST_PORT_PAIR`` and
``SERIAL_ASYNCIO_TEST_PORT`` environment variables. To make a missing
capability fail the run instead of skipping tests, list it in
``SERIAL_ASYNCIO_REQUIRE_CAPABILITIES`` (comma separated). CI does this,
so a runner that loses a capability cannot quietly stop testing it.

On Windows, ``.github/scripts/install-com0com.ps1`` installs com0com and
creates a port pair. CI uses it on the Windows runners. It installs a
kernel driver, so run it elevated, and only on machines meant for testing.

Known defects are marked ``xfail(strict=True)`` with a reason, so fixing one
makes its test report as an unexpected pass until the marker is removed.

``uv run`` tests an editable install of the source tree. CI instead tests
the built wheel in a fresh environment, so that it checks what users will
install. To do the same locally (on Windows, use ``Scripts`` instead of
``bin``)::

    uv build
    uv venv --python 3.11 ../test-venv
    uv pip install --python ../test-venv dist/*.whl --group test
    SERIAL_ASYNCIO_REQUIRE_INSTALLED=1 ../test-venv/bin/pytest -v

With ``SERIAL_ASYNCIO_REQUIRE_INSTALLED`` set, the test suite refuses to run
if ``serial_asyncio`` is imported from the source tree. Run ``pytest``
directly rather than ``python -m pytest``, which would put the current
directory on ``sys.path``.

To build the documentation::

    uv run --group docs make -C documentation html


Creating a release
==================

- Update ``__version__`` in ``serial_asyncio/__init__.py``. Use the form
  major.minor.patch.
- Commit all changes, including the version, and create a tag with the
  same value prefixed with ``v`` (e.g. ``v1.0.0``).
- Push the tag and the commit to GitHub, and check that the CI workflow
  passes.
- Create a GitHub release from the tag. Publishing the release runs the
  ``Release`` workflow. It checks that the tag matches the package version,
  builds the sdist and wheel, and uploads them to PyPI using trusted
  publishing.

Trusted publishing must be configured once on PyPI for the
``pyserial/pyserial-asyncio`` repository, with the ``release.yml`` workflow
and the ``pypi`` environment.

.. _uv: https://docs.astral.sh/uv/
