# SPDX-License-Identifier: MIT
"""Function/class/file LOC in check_code_hygiene excludes docstring lines — and only them.

Documentation is not size: counting docstring lines made every docstring written for
the ten-axes public_docstrings axis a step toward god_function/god_file. These tests pin
that docstrings are free while every line of code still counts.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_MOD = Path(__file__).resolve().parents[2] / "scripts" / "ci" / "check_code_hygiene.py"
_spec = importlib.util.spec_from_file_location("check_code_hygiene_doc", _MOD)
assert _spec and _spec.loader
_m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_m)
_THR = {"max_function_loc": 5, "max_class_loc": 400, "max_complexity": 15, "max_file_loc": 800}


def _god(src: str) -> set[str]:
    syms, _counts = _m._scan_file("t.py", src, _THR)
    return syms["god_function"]


def _body(n: int) -> str:
    return "".join(f"    x{i} = {i}\n" for i in range(n))


def test_long_docstring_does_not_make_a_short_function_a_god_function() -> None:
    doc = '    """' + "\n".join(f"    line {i}" for i in range(30)) + '\n    """\n'
    assert _god("def f():\n" + doc + _body(3)) == set()


def test_code_lines_still_count_with_a_docstring_present() -> None:
    doc = '    """One line."""\n'
    assert _god("def f():\n" + doc + _body(6)) == {"t.py::f"}


def test_a_string_expression_that_is_not_first_is_code_not_docstring() -> None:
    src = "def f():\n" + _body(2) + '    """not a docstring"""\n' + _body(2)
    # 1 def + 4 assignments + 1 string expression = 6 > 5
    assert _god(src) == {"t.py::f"}


def test_god_file_ignores_module_and_nested_docstrings() -> None:
    thr = dict(_THR, max_file_loc=6)
    doc = '"""' + "\n".join("m" for _ in range(20)) + '\n"""\n'
    src = doc + "def f():\n" + '    """d\n    d\n    d\n    """\n' + _body(2)
    syms, _ = _m._scan_file("t.py", src, thr)
    assert syms["god_file"] == set()
    syms, _ = _m._scan_file("t.py", src + _body(5).replace("    ", ""), thr)
    assert syms["god_file"] == {"t.py"}
