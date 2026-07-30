# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Teeth-and-clean-tree contract for the SEC-006 secret-boundary gate.

A secret scanner earns trust only by two symmetric proofs:

  * POSITIVE — on the real, clean working tree the gate exits 0 (no high-confidence
    secret; ``.env.example`` is placeholder-only; the scanner reports teeth).
  * NEGATIVE — fed a planted fake credential (non-example AWS key + PEM block) the
    gate detects it and exits non-zero. A scanner that cannot catch a planted
    secret cannot vouch for a clean tree.

The NEGATIVE proof is exercised three ways: the module self-test, the CLI
``--target`` scan path (subprocess, backend-agnostic), and the regex fallback
directly (so teeth are proven even where the ``gitleaks`` binary is absent).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scripts.ci import check_secret_boundary as sec

SCRIPT = Path(sec.__file__)


# --- NEGATIVE: the scanner has teeth -------------------------------------------

def test_negative_fixture_self_test_detects() -> None:
    # The gate's own negative self-check must fire on the planted fake.
    assert sec.run_negative_selftest(sec.REPO_ROOT / ".gitleaks.toml") is True


def test_regex_fallback_detects_planted_aws_and_pem(tmp_path: Path) -> None:
    # Backend-agnostic teeth: even without gitleaks, the regex fallback must catch
    # the planted AWS key AND the PEM block.
    planted = tmp_path / "planted.txt"
    planted.write_text(sec.negative_fixture_text(), encoding="utf-8")
    findings = sec.scan_with_regex(tmp_path)
    rules = {f["rule"] for f in findings}
    assert findings, "regex fallback failed to detect any planted secret (no teeth)"
    assert "private-key" in rules
    assert "aws-access-token" in rules
    # Redacted only: no raw secret material persisted in a finding.
    for f in findings:
        assert sec._NEG_AWS_SK not in f["match"]
        assert f["match"].startswith("sha256:")


def test_cli_target_scan_of_planted_exits_nonzero(tmp_path: Path) -> None:
    planted = tmp_path / "planted_fake_credential.txt"
    planted.write_text(sec.negative_fixture_text(), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--target", str(planted)],
        capture_output=True, text=True, timeout=600,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    # The planted raw secret must never appear in the gate's stdout.
    assert sec._NEG_AWS_SK not in proc.stdout


def test_planted_aws_key_is_not_the_allowlisted_example() -> None:
    # Guard the fixture itself: gitleaks (and our regex) intentionally ignore the
    # documented AKIAIOSFODNN7EXAMPLE key, so the fixture must use a distinct one.
    assert "EXAMPLE" not in sec._NEG_AWS_ID


# --- POSITIVE: clean surfaces pass ---------------------------------------------

def test_cli_target_scan_of_clean_file_exits_zero(tmp_path: Path) -> None:
    clean = tmp_path / "clean.env"
    clean.write_text(
        "API_KEY=your_api_key_here\n"
        "PASSWORD=change_me_in_production\n"
        "TOKEN=<insert-token>\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--target", str(clean)],
        capture_output=True, text=True, timeout=600,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_regex_fallback_ignores_placeholder_values(tmp_path: Path) -> None:
    f = tmp_path / "config.py"
    f.write_text(
        'api_key = "your_binance_api_key_here"\n'
        'password = "change_me_in_production"\n'
        'secret = "${VAULT_SECRET}"\n',
        encoding="utf-8",
    )
    assert sec.scan_with_regex(tmp_path) == []


def test_env_example_is_placeholder_only() -> None:
    audit = sec.audit_env_example(sec.REPO_ROOT / ".env.example")
    assert audit["status"] in ("OK", "MISSING")
    assert audit["real_values"] == [], f"real secret in .env.example: {audit['real_values']}"


def test_allowlist_classification() -> None:
    assert sec._is_allowlisted(".github/detect-secrets.baseline")
    assert sec._is_allowlisted("docs/api/pagination.md")
    assert sec._is_allowlisted("tests/tools/test_secret_scanner.py")
    assert sec._is_allowlisted("scripts/eval/fixtures/redteam_cases.yaml")
    # Production surfaces are NOT allowlisted — full teeth land here.
    assert not sec._is_allowlisted("core/neuro/gradient_vital_signs.py")
    assert not sec._is_allowlisted("configs/prod.yaml")
    assert not sec._is_allowlisted(".env")


def test_full_gate_passes_on_clean_tree() -> None:
    # POSITIVE acceptance: the real working tree is clean → verdict PASS, exit 0.
    code, audit = sec.run_gate(write=False)
    assert audit["negative_fixture_detected"] is True
    assert audit["totals"]["high_confidence"] == 0, audit["findings"]
    assert audit["verdict"] == "PASS"
    assert code == 0
    # The committed artifact must never carry a raw secret: high-confidence findings
    # are empty, and any entry would be redacted (sha256 fingerprint) by construction.
    assert audit["findings"] == []


# --- BACKEND PARITY: the two scanners must not disagree on the same tree --------

def test_a_bare_python_name_is_not_a_secret(tmp_path: Path) -> None:
    """The regression that made the fallback CI-only-RED.

    ``correlation_token = _CORRELATION_ID_VAR.set(...)`` matches the assignment
    shape. gitleaks never reported it, so the gate was green for whoever had the
    binary and red for everyone else — a gate nobody can reproduce is a gate
    that gets waived.
    """
    f = tmp_path / "tracing.py"
    f.write_text(
        "def scope(context):\n"
        "    correlation_token = _CORRELATION_ID_VAR.set(context.correlation_id)\n"
        "    return correlation_token\n",
        encoding="utf-8",
    )
    assert sec.scan_with_regex(tmp_path) == []


def test_a_quoted_credential_in_python_still_fires(tmp_path: Path) -> None:
    """The quote requirement must not cost teeth: a written-down secret is quoted."""
    f = tmp_path / "leak.py"
    f.write_text('api_key = "AKfycbx9Q2mZ7pL4vR8tN1wJ3hK6sD0gY5uC"\n', encoding="utf-8")
    assert [x["rule"] for x in sec.scan_with_regex(tmp_path)] == ["generic-api-key"]


@pytest.mark.parametrize(
    "value",
    [
        "rejected_invalid_token",
        "latency-budget-ci-audit-secret-not-real",
        "wp3-issuer-secret-AUTH_PUBLISH",
        "ghp_local_act_token",
    ],
)
def test_a_wordy_constant_is_a_name_not_a_credential(tmp_path: Path, value: str) -> None:
    """Entropy cannot separate these — ``wp3-issuer-secret-AUTH_PUBLISH`` scores 4.23
    against 4.14 for a real ``ghp_`` token. Structure can."""
    (tmp_path / "constants.py").write_text(f'SECRET = "{value}"\n', encoding="utf-8")
    assert sec.scan_with_regex(tmp_path) == []


@pytest.mark.parametrize(
    "value",
    [
        "ghp_16C7e42F292c6912E7710c838347Ae178B4a",
        "sk_live_4eC39HqLyjWDarjtT1zdp7dc",
        "wJalrXUtnFEMI/K7MDENG/bPxRfiCYnQ8sT2vZ",
    ],
)
def test_a_generated_credential_is_not_mistaken_for_a_name(tmp_path: Path, value: str) -> None:
    """The other direction of the same boundary: the wordy skip must not swallow these."""
    (tmp_path / "leak.py").write_text(f'api_key = "{value}"\n', encoding="utf-8")
    assert sec.scan_with_regex(tmp_path), f"the fallback lost its teeth on {value!r}"


def test_inline_suppression_is_honoured_like_the_other_scanners(tmp_path: Path) -> None:
    (tmp_path / "ci.yml").write_text(
        "  GEOSYNC_AUDIT_SECRET: A9f2K7pQ1zX4mR8t  # pragma: allowlist secret\n",
        encoding="utf-8",
    )
    assert sec.scan_with_regex(tmp_path) == []


def test_the_ci_backend_and_the_local_backend_reach_the_same_verdict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The parity claim itself, measured — not asserted in a comment.

    CI has no gitleaks binary, so the regex fallback IS the CI configuration and
    is exercised unconditionally here. Before it learned about `.gitleaksignore`,
    inline suppressions and wordy constants, this ran PASS locally and FAIL in
    CI on identical bytes.

    When the binary is present the two verdicts are compared directly; when it
    is absent there is nothing to compare against, and the fallback assertion
    above still stands on its own. No skip: a test that silently vanishes on the
    machine that lacks the dependency is how a gate stops being measured.
    """
    monkeypatch.setattr(sec, "gitleaks_available", lambda: False)
    _, with_fallback = sec.run_gate(write=False)
    monkeypatch.undo()

    assert with_fallback["scanner"].startswith("regex")
    assert with_fallback["verdict"] == "PASS", with_fallback["findings"]
    assert with_fallback["totals"]["high_confidence"] == 0, with_fallback["findings"]

    if sec.gitleaks_available():
        _, with_gitleaks = sec.run_gate(write=False)
        assert with_gitleaks["verdict"] == with_fallback["verdict"]
        assert (
            with_gitleaks["totals"]["high_confidence"]
            == with_fallback["totals"]["high_confidence"]
        ), {"fallback": with_fallback["findings"], "gitleaks": with_gitleaks["findings"]}


# --- destruction stage: the exclusion list must not become a blindfold ----------

@pytest.mark.parametrize("entry", ["*", "/", "**", "./", "   *   "])
def test_a_repo_wide_ignore_entry_is_refused_not_honoured(
    tmp_path: Path, entry: str
) -> None:
    """Every one of these normalises to the empty prefix, and `startswith("")` is
    true for every path — one such line would have silenced the whole scanner while
    it still printed PASS. Measured before the fix: a planted key produced zero
    findings with `*` in the file."""
    ignore = tmp_path / ".gitleaksignore"
    ignore.write_text(entry + "\n", encoding="utf-8")
    assert sec._gitleaksignore_prefixes(ignore) == ()

    (tmp_path / "leak.py").write_text(
        'api_key = "AKfycbx9Q2mZ7pL4vR8tN1wJ3hK6sD0gY5uC"\n', encoding="utf-8"
    )
    assert sec.scan_with_regex(tmp_path), "the scanner went blind on a wildcard ignore entry"


def test_a_real_ignore_entry_still_excludes_its_subtree(tmp_path: Path) -> None:
    """The fix must not cost the feature it was added for."""
    ignore = tmp_path / ".gitleaksignore"
    ignore.write_text("# comment\naudit/artifacts/*\n", encoding="utf-8")
    assert sec._gitleaksignore_prefixes(ignore) == ("audit/artifacts",)


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("binary.py", b"\x00\xff\xfe api_key = 'AKfycbx9Q2mZ7pL4vR8tN1wJ3hK6sD0gY5uC'\n"),
        ("crlf.py", b'api_key = "AKfycbx9Q2mZ7pL4vR8tN1wJ3hK6sD0gY5uC"\r\n'),
    ],
)
def test_the_scanner_survives_malformed_bytes_without_losing_the_secret(
    tmp_path: Path, name: str, content: bytes
) -> None:
    (tmp_path / name).write_bytes(content)
    assert sec.scan_with_regex(tmp_path), f"{name}: planted key not reported"
