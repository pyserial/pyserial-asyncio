# Sphinx configuration for the pySerial-asyncio documentation.
#
# Build locally with:  uv run --group docs sphinx-build -W -b html documentation documentation/_build/html

import serial_asyncio

project = "pySerial-asyncio"
author = "pySerial-team"
copyright = "2015-2026, pySerial-team"
release = serial_asyncio.__version__
version = ".".join(release.split(".")[:2])

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.intersphinx",
    "sphinx.ext.napoleon",
    "myst_parser",
]

source_suffix = {".rst": "restructuredtext", ".md": "markdown"}
exclude_patterns = ["_build"]

# API reference, generated from the docstrings
autodoc_member_order = "bysource"
autodoc_typehints = "description"
autodoc_typehints_format = "short"
autodoc_preserve_defaults = True
napoleon_google_docstring = True
napoleon_numpy_docstring = False

intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "pyserial": ("https://pyserial.readthedocs.io/en/latest", None),
}

# Fail the build on references to things that do not exist.
nitpicky = True
nitpick_ignore = [
    # The protocol type variable in the connection functions' signatures
    ("py:class", "serial_asyncio._connection._T"),
    ("py:class", "_T"),
]

html_theme = "sphinx_rtd_theme"
html_logo = "pyserial-asyncio.png"
html_title = f"pySerial-asyncio {release}"


# Type annotations name classes by the module that defines them, such as
# asyncio.transports.Transport, but the Python and pySerial documentation index
# them by their public names, such as asyncio.Transport. Retry such references
# under the public name.
_PUBLIC_PREFIXES = {
    "asyncio.events.": "asyncio.",
    "asyncio.protocols.": "asyncio.",
    "asyncio.streams.": "asyncio.",
    "asyncio.transports.": "asyncio.",
    "serial.serialposix.": "serial.",
    "serial.serialwin32.": "serial.",
    "serial.serialutil.": "serial.",
}


def _resolve_public_name(app, env, node, contnode):  # type: ignore[no-untyped-def]
    from sphinx.ext.intersphinx import missing_reference

    target = node.get("reftarget", "")
    for private, public in _PUBLIC_PREFIXES.items():
        if target.startswith(private):
            node["reftarget"] = public + target.removeprefix(private)
            return missing_reference(app, env, node, contnode)
    return None


def setup(app):  # type: ignore[no-untyped-def]
    app.connect("missing-reference", _resolve_public_name)
