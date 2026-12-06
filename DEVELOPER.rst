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

To also run the tests against a serial port with a loop-back connection::

    uv run pytest -v --serial-port=/dev/ttyUSB0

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
