# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
# no-bio-claim
"""Regression guard for the physics-validator blind spot (0-files-scanned PASS).

The validator (`.claude/physics/validate_tests.py`) previously returned exit 0
with "All physics tests pass validation." whenever it scanned **zero** files —
the same vacuous "0/0 green" pathology as a test shard that collects nothing.
The Gauss-Bonnet witness `tests/physics_contracts/test_gauss_bonnet_witness.py`
tripped exactly that: its directory `physics_contracts/` was not a recognised
physics namespace and its filename carries no physics keyword, so it was
silently classified non-physics and never scanned, yet the run reported PASS.

These tests pin the two fixes so the regression cannot recur unobserved:
  1. `physics_contracts/` is a physics-test namespace (path-based classification).
  2. An explicit FILE with real test_* functions that scans 0 physics files
     fails closed instead of reporting a green 0/0.

NON_PHYSICS: this exercises the validator's classification/scan contract, not a
physical quantity, so it carries no INV-* physics witness.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_VALIDATOR_PATH = _REPO_ROOT / ".claude" / "physics" / "validate_tests.py"
_WITNESS_PATH = _REPO_ROOT / "tests" / "physics_contracts" / "test_gauss_bonnet_witness.py"


def _load_validator() -> Any:
    spec = importlib.util.spec_from_file_location("validate_tests", _VALIDATOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def validator() -> Any:
    return _load_validator()


def _scan_report(capsys: pytest.CaptureFixture[str]) -> tuple[int, int]:
    """Parse 'Files scanned' and 'Test functions' counts from validator stdout."""
    out = capsys.readouterr().out
    files_m = re.search(r"Files scanned:\s+(\d+)", out)
    tests_m = re.search(r"Test functions:\s+(\d+)", out)
    assert files_m and tests_m, f"validator output missing scan counts:\n{out}"
    return int(files_m.group(1)), int(tests_m.group(1))


def test_physics_contracts_dir_is_a_physics_namespace(validator: Any) -> None:
    """The witness under physics_contracts/ is classified as a physics test."""
    assert validator.is_physics_test(_WITNESS_PATH) is True
    assert "physics_contracts" in validator.PHYSICS_DIR_NAMESPACES


def test_witness_scans_at_least_one_file_and_test_function(
    validator: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """Validating the witness scans >= 1 file and >= 1 test function (not 0/0)."""
    registry = validator.load_invariants()
    # Success path returns normally (no SystemExit); a 0/0 PASS would be the bug.
    validator._run_test_validation([_WITNESS_PATH], registry, False, _WITNESS_PATH)
    scanned_files, test_functions = _scan_report(capsys)
    assert scanned_files >= 1, "witness must be scanned, not silently skipped (0/0)"
    assert test_functions >= 1, "witness test functions must be counted"


def test_explicit_unclassified_test_file_fails_closed(
    validator: Any, tmp_path: Path
) -> None:
    """An explicit FILE with real test_* functions but 0 physics files must fail."""
    f = tmp_path / "test_orphan_widget.py"
    f.write_text(
        '"""A test with no physics marker and no physics namespace."""\n\n'
        "def test_orphan_widget_does_something() -> None:\n"
        "    assert 1 + 1 == 2\n",
        encoding="utf-8",
    )
    assert validator.is_physics_test(f) is False
    registry = validator.load_invariants()
    with pytest.raises(SystemExit) as exc:
        validator._run_test_validation([f], registry, False, f)
    assert exc.value.code == 1


def test_explicit_non_physics_marked_file_is_allowed(
    validator: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A file whose tests opt out via NON_PHYSICS is NOT a blind spot (0 unmarked)."""
    f = tmp_path / "test_marked_infra.py"
    f.write_text(
        '"""Infra check.\n\nNON_PHYSICS: pure plumbing, no physical quantity.\n"""\n\n'
        "def test_marked_infra() -> None:\n"
        "    assert True\n",
        encoding="utf-8",
    )
    registry = validator.load_invariants()
    # Properly opted-out: scans 0 physics files but must NOT fail closed.
    validator._run_test_validation([f], registry, False, f)
    scanned_files, _ = _scan_report(capsys)
    assert scanned_files == 0


def test_catalog_law_grounding_is_accepted(validator: Any) -> None:
    """A catalog-law (@law / '<group>.<name>') reference grounds a witness like INV-*."""
    registry = validator.load_invariants()
    catalog_ids = validator.load_catalog_law_ids()
    assert "ricci.gauss_bonnet" in catalog_ids, "catalog must declare ricci.gauss_bonnet"
    issues = validator.check_test_file(_WITNESS_PATH, registry, catalog_ids)
    l1 = [i for i in issues if i.level == "L1"]
    assert l1 == [], f"catalog-law-grounded witness must not raise L1: {[str(i) for i in l1]}"
