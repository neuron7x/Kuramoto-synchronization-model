# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Tests for the CI permission & untrusted-PR boundary gate (SEC-011).

POSITIVE: the real ``.github/workflows`` tree passes the checker (exit 0, every
workflow has an explicit permissions block, no unsafe pull_request_target).

NEGATIVE (the malicious-PR model):
  * a ``pull_request_target`` workflow that checks out the PR head AND has a
    ``secrets.*`` value in an env → flagged UNSAFE_PRT_CHECKOUT, exit 1;
  * a workflow with no top-level ``permissions:`` block → flagged
    MISSING_PERMISSIONS, exit 1.

Plus: write-all default, unjustified write scope, and fail-closed parse error.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REAL_WORKFLOWS = ROOT / ".github/workflows"


def _load_gate():
    # Load by path — tests/ci helper tests are independent of repo-level
    # sys.path bootstrapping (see tests/ci/pytest.ini).
    src = ROOT / "scripts/ci/check_ci_permissions.py"
    spec = importlib.util.spec_from_file_location("check_ci_permissions", src)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gate = _load_gate()


def _write(dir_: Path, name: str, text: str) -> Path:
    dir_.mkdir(parents=True, exist_ok=True)
    path = dir_ / name
    path.write_text(text, encoding="utf-8")
    return path


# --------------------------------------------------------------------------- #
# POSITIVE: the hardened real tree passes.
# --------------------------------------------------------------------------- #
def test_positive_real_tree_passes() -> None:
    rc = gate.main(["--workflows", str(REAL_WORKFLOWS), "--quiet"])
    assert rc == gate.EXIT_OK

    report = gate.audit_dir(REAL_WORKFLOWS)
    assert report["status"] == "PASS", report["workflows_flagged"]
    assert report["workflows_flagged"] == 0
    assert report["workflows_audited"] >= 60
    # Every workflow has an explicit permissions block.
    assert all(w["has_top_level_permissions"] for w in report["workflows"])
    # No workflow uses pull_request_target at all.
    assert not any(w["uses_pull_request_target"] for w in report["workflows"])


# --------------------------------------------------------------------------- #
# NEGATIVE 1: pull_request_target + PR-head checkout + secrets in env.
# --------------------------------------------------------------------------- #
_PWN_REQUEST = """\
name: Pwn Request
on:
  pull_request_target:
    branches: [main]
permissions:
  contents: read
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@0000000000000000000000000000000000000000
        with:
          ref: ${{ github.event.pull_request.head.sha }}
      - name: Build untrusted PR code with a secret in scope
        env:
          NPM_TOKEN: ${{ secrets.NPM_TOKEN }}
        run: ./ci/build.sh
"""


def test_negative_pull_request_target_pwn_request_flagged(tmp_path: Path) -> None:
    wf = tmp_path / "wf"
    _write(wf, "pwn.yml", _PWN_REQUEST)
    rc = gate.main(["--workflows", str(wf), "--quiet"])
    assert rc == gate.EXIT_FLAGGED

    report = gate.audit_dir(wf)
    assert report["status"] == "FLAGGED"
    assert report["workflows_flagged"] == 1
    (w,) = report["workflows"]
    assert w["uses_pull_request_target"] is True
    assert w["checks_out_pr_head"] is True
    assert "NPM_TOKEN" in w["explicit_secret_refs"]
    codes = {f["code"] for f in w["flags"] if f["level"] == gate.FATAL}
    assert "UNSAFE_PRT_CHECKOUT" in codes


# --------------------------------------------------------------------------- #
# NEGATIVE 2: no top-level permissions block.
# --------------------------------------------------------------------------- #
_NO_PERMISSIONS = """\
name: No Permissions
on:
  pull_request:
    branches: [main]
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - run: echo hi
"""


def test_negative_missing_permissions_flagged(tmp_path: Path) -> None:
    wf = tmp_path / "wf"
    _write(wf, "no_perms.yml", _NO_PERMISSIONS)
    rc = gate.main(["--workflows", str(wf), "--quiet"])
    assert rc == gate.EXIT_FLAGGED

    report = gate.audit_dir(wf)
    (w,) = report["workflows"]
    assert w["has_top_level_permissions"] is False
    codes = {f["code"] for f in w["flags"] if f["level"] == gate.FATAL}
    assert "MISSING_PERMISSIONS" in codes


# --------------------------------------------------------------------------- #
# NEGATIVE 3: write-all default is fatal.
# --------------------------------------------------------------------------- #
_WRITE_ALL = """\
name: Write All
on: [push]
permissions: write-all
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - run: echo hi
"""


def test_negative_write_all_flagged(tmp_path: Path) -> None:
    wf = tmp_path / "wf"
    _write(wf, "write_all.yml", _WRITE_ALL)
    rc = gate.main(["--workflows", str(wf), "--quiet"])
    assert rc == gate.EXIT_FLAGGED

    report = gate.audit_dir(wf)
    (w,) = report["workflows"]
    codes = {f["code"] for f in w["flags"] if f["level"] == gate.FATAL}
    assert "WRITE_ALL_DEFAULT" in codes


# --------------------------------------------------------------------------- #
# NEGATIVE 4: an unexplained write scope is fatal (keeps the default honest).
# --------------------------------------------------------------------------- #
_UNJUSTIFIED_WRITE = """\
name: Rogue Write
on: [push]
permissions:
  contents: write
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - run: echo hi
"""


def test_negative_unjustified_write_scope_flagged(tmp_path: Path) -> None:
    wf = tmp_path / "wf"
    _write(wf, "rogue.yml", _UNJUSTIFIED_WRITE)
    rc = gate.main(["--workflows", str(wf), "--quiet"])
    assert rc == gate.EXIT_FLAGGED

    report = gate.audit_dir(wf)
    (w,) = report["workflows"]
    assert w["top_level_write_scopes"] == ["contents"]
    codes = {f["code"] for f in w["flags"] if f["level"] == gate.FATAL}
    assert "UNJUSTIFIED_WRITE_SCOPE" in codes


# --------------------------------------------------------------------------- #
# SAFE VARIANT: pull_request_target WITHOUT a PR-head checkout is not the pwn
# pattern (e.g. labelling a PR from the base ref). Must NOT be flagged fatal.
# --------------------------------------------------------------------------- #
_PRT_NO_CHECKOUT = """\
name: Label PR
on:
  pull_request_target:
    types: [opened]
permissions:
  contents: read
  pull-requests: read
jobs:
  triage:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@0000000000000000000000000000000000000000
      - run: echo "operate on base ref only"
"""


def test_prt_without_pr_head_checkout_not_fatal(tmp_path: Path) -> None:
    wf = tmp_path / "wf"
    _write(wf, "label.yml", _PRT_NO_CHECKOUT)
    report = gate.audit_dir(wf)
    (w,) = report["workflows"]
    assert w["uses_pull_request_target"] is True
    assert w["checks_out_pr_head"] is False
    codes = {f["code"] for f in w["flags"] if f["level"] == gate.FATAL}
    assert "UNSAFE_PRT_CHECKOUT" not in codes
    assert w["status"] == "PASS"


# --------------------------------------------------------------------------- #
# Use / mention: merely NAMING pull_request_target in a comment is not using it.
# --------------------------------------------------------------------------- #
_MENTION_ONLY = """\
# This workflow forbids pull_request_target and checks secrets policy.
name: Policy Mention
on:
  pull_request:
    branches: [main]
permissions:
  contents: read
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - run: echo "no pull_request_target trigger here"
"""


def test_mention_of_pull_request_target_not_flagged(tmp_path: Path) -> None:
    wf = tmp_path / "wf"
    _write(wf, "mention.yml", _MENTION_ONLY)
    report = gate.audit_dir(wf)
    (w,) = report["workflows"]
    assert w["uses_pull_request_target"] is False
    assert w["status"] == "PASS"


# --------------------------------------------------------------------------- #
# Fail-closed: an unparseable workflow errors (exit 2), never silently passes.
# --------------------------------------------------------------------------- #
def test_fail_closed_on_unparseable_workflow(tmp_path: Path) -> None:
    wf = tmp_path / "wf"
    _write(wf, "broken.yml", "name: [unterminated\n  : : :\n")
    rc = gate.main(["--workflows", str(wf), "--quiet"])
    assert rc == gate.EXIT_ERROR
    report = gate.audit_dir(wf)
    assert report["status"] == "ERROR"
    assert report["parse_errors"]


# --------------------------------------------------------------------------- #
# Report writing.
# --------------------------------------------------------------------------- #
def test_report_written_to_disk(tmp_path: Path) -> None:
    out = tmp_path / "sub" / "report.json"
    gate.main(["--workflows", str(REAL_WORKFLOWS), "--report", str(out), "--quiet"])
    assert out.exists()
    import json

    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["task"] == "SEC-011"
    assert payload["status"] == "PASS"
