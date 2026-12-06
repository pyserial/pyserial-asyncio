# This file is part of pySerial-asyncio - Cross platform serial port support for Python
# (C) 2026 pySerial-team
#
# SPDX-License-Identifier:    BSD-3-Clause
"""Check the Python code blocks written directly in the README and the documentation.

Complete programs belong in examples/, which test_examples.py runs, and which
the documentation includes. Code written directly in the pages must at least
be valid Python. Blocks that are complete programs, those that call
asyncio.run(), are run with their serial port replaced by loop://.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from _pytest.mark import ParameterSet

ROOT_DIRPATH = Path(__file__).resolve().parent.parent
DOCUMENT_FILEPATHS = [ROOT_DIRPATH / "README.rst", *sorted((ROOT_DIRPATH / "documentation").glob("*.rst"))]

# A code-block directive, then a blank line, then the indented block.
CODE_BLOCK_PATTERN = re.compile(r"^\.\. code-block:: python\n(?:[ \t]+:[^\n]*\n)*\n((?:[ \t]+[^\n]*\n|\n)+)", re.M)
PORT_NAMES = ("/dev/ttyUSB0", "COM3")


def code_blocks() -> list[ParameterSet]:
    params = []
    for document_filepath in DOCUMENT_FILEPATHS:
        if not document_filepath.is_file():
            continue
        text = document_filepath.read_text(encoding="utf-8")
        for match in CODE_BLOCK_PATTERN.finditer(text):
            line_number = text.count("\n", 0, match.start()) + 1
            code = textwrap.dedent(match.group(1)).strip() + "\n"
            params.append(pytest.param(code, id=f"{document_filepath.name}:{line_number}"))
    return params


@pytest.mark.parametrize("code", code_blocks())
def test_code_block(code: str) -> None:
    # Fragments may use await outside a function, as in an asyncio REPL.
    compile(code, "<code block>", "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    if "asyncio.run(" not in code:
        return
    for port_name in PORT_NAMES:
        code = code.replace(port_name, "loop://")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stderr


def test_documents_have_code_blocks() -> None:
    """Guard against the pattern silently matching nothing."""
    assert code_blocks()
