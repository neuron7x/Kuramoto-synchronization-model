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
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    # The planted raw secret must never appear in the gate's stdout.
    assert sec._NEG_AWS_SK not in proc.stdout


def test_planted_aws_key_is_not_the_allowlisted_example() -> None:
    # Guard the fixture itself: gitleaks (and our regex) intentionally ignore the
    # documented AKIAIOSFODNN7EXAMPLE key, so the fixture must use a distinct one.  # pragma: allowlist secret
    assert "EXAMPLE" not in sec._NEG_AWS_ID


# --- POSITIVE: clean surfaces pass ---------------------------------------------


def test_gitleaks_process_failure_cannot_appear_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scanner execution failure is UNKNOWN/RED, never zero findings."""

    def failed_process(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=["gitleaks"], returncode=2, stdout="", stderr="config error"
        )

    monkeypatch.setattr(sec.subprocess, "run", failed_process)
    with pytest.raises(RuntimeError, match="scanner failed"):
        sec.scan_with_gitleaks(tmp_path, None)


def test_regex_not_confused_by_computed_token_cost(tmp_path: Path) -> None:
    sample = tmp_path / "cost.py"
    sample.write_text(
        "token = compute_token_cost(candidate.n_input_tokens, candidate.n_output_tokens)\n",
        encoding="utf-8",
    )
    assert sec.scan_with_regex(tmp_path) == []


def test_regex_explicit_not_real_ci_secret_fixture(tmp_path: Path) -> None:
    sample = tmp_path / "fixture.yml"
    sample.write_text(
        "GEOSYNC_AUDIT_SECRET: latency-budget-ci-audit-secret-not-real"
        "  # pragma: allowlist secret\n",
        encoding="utf-8",
    )
    assert sec.scan_with_regex(tmp_path) == []


def test_cli_target_scan_of_clean_file_exits_zero(tmp_path: Path) -> None:
    clean = tmp_path / "clean.env"
    clean.write_text(
        "API_KEY=your_api_key_here\n" "PASSWORD=change_me_in_production\n" "TOKEN=<insert-token>\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--target", str(clean)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_regex_fallback_ignores_placeholder_values(tmp_path: Path) -> None:
    f = tmp_path / "config.py"
    f.write_text(
        'api_key = "your_binance_api_key_here"\n'  # pragma: allowlist secret
        'password = "change_me_in_production"\n'  # pragma: allowlist secret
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


def test_regex_recognizes_contextvar_method_call_as_code(tmp_path: Path) -> None:
    sample = tmp_path / "context.py"
    sample.write_text("token = _SECRET_CALLER_CONTEXT.set(current)\\n", encoding="utf-8")
    assert sec.scan_with_regex(tmp_path) == []


def test_regex_still_rejects_literal_long_secret(tmp_path: Path) -> None:
    sample = tmp_path / "credentials.py"
    sample.write_text('token = "UltraLongCredentialValue123456789"\\n', encoding="utf-8")
    findings = sec.scan_with_regex(tmp_path)
    assert len(findings) == 1
    assert findings[0]["rule"] == "generic-api-key"
    assert findings[0]["match"].startswith("sha256:")
    assert "UltraLongCredentialValue" not in str(findings)


@pytest.mark.parametrize(
    "line",
    [
        '    REJECTED_INVALID_TOKEN = "rejected_invalid_token"',
        '**Only Match:** `REJECTED_INVALID_TOKEN = "rejected_invalid_token"` (enum label)',
    ],
)
def test_regex_recognizes_exact_symbolic_label(tmp_path: Path, line: str) -> None:
    sample = tmp_path / "status.txt"
    sample.write_text(line + "\n", encoding="utf-8")
    assert sec.scan_with_regex(sample) == []


@pytest.mark.parametrize(
    "line",
    [
        'token = "rejected_invalid_token"',
        'ACCESS_TOKEN = "rejected_invalid_token"',
        'REJECTED_INVALID_TOKEN = "UltraLongCredentialValue123456789"',
        'REJECTED_INVALID_TOKEN = "rejected_invalid_token_123"',
        'token = "UltraLongCredentialValue123456789"; STATUS_LABEL = "status_label"',
        'REJECTED_INVALID_TOKEN = "rejected_invalid_token"; token = "OpaqueCredentialValue123456789"',
        'REJECTED_INVALID_TOKEN = "rejected_invalid_token" + "CredentialSuffix123"',
    ],
)
def test_symbolic_label_rule_keeps_credential_near_misses_red(tmp_path: Path, line: str) -> None:
    sample = tmp_path / "credentials.txt"
    sample.write_text(line + "\n", encoding="utf-8")
    findings = sec.scan_with_regex(sample)
    assert len(findings) == 1
    assert findings[0]["rule"] == "generic-api-key"
    assert findings[0]["match"].startswith("sha256:")


def test_python_keyword_and_assignment_references_are_not_credentials(tmp_path: Path) -> None:
    sample = tmp_path / "settings.py"
    sample.write_text(
        "token = credential_from_vault\n"
        'settings = configure("é", two_factor_secret=two_factor_secret)\n',
        encoding="utf-8",
    )
    assert sec.scan_with_regex(sample) == []


@pytest.mark.parametrize(
    ("filename", "source"),
    [
        ("credentials.env", "TOKEN=credential_from_vault\n"),
        ("credentials.yml", "token: credential_from_vault\n"),
        ("credentials.py", 'token = "credential_from_vault"\n'),
        ("docstring.py", '"""token=credential_from_vault"""\n'),
        ("invalid.py", "token = credential_from_vault\ninvalid python ?\n"),
    ],
)
def test_python_reference_rule_keeps_literals_and_non_python_secrets_red(
    tmp_path: Path, filename: str, source: str
) -> None:
    sample = tmp_path / filename
    sample.write_text(source, encoding="utf-8")
    findings = sec.scan_with_regex(sample)
    assert len(findings) == 1
    assert findings[0]["rule"] == "generic-api-key"

def test_diagnostic_artifact_isolation_keeps_clean_tree_scannable() -> None:
    """Temporary fast-shard evidence must never contaminate SEC-006 scans."""

    workflow = (
        sec.REPO_ROOT / ".github" / "workflows" / "pr-fast-diagnostics.yml"
    ).read_text(encoding="utf-8")
    shell_path = 'out_dir="$RUNNER_TEMP/pr-fast-diagnostics/group-${{ matrix.group }}"'
    context_path = "${{ runner.temp }}/pr-fast-diagnostics/group-${{ matrix.group }}"
    assert workflow.count(shell_path) == 2
    assert f"DIAGNOSTIC_OUT_DIR: {context_path}" in workflow
    assert f"path: {context_path}/" in workflow
    assert "artifacts/pr-fast-diagnostics/group-${{ matrix.group }}" not in workflow
def test_inline_suppression_is_honoured_like_the_other_scanners(tmp_path: Path) -> None:
    (tmp_path / "ci.yml").write_text(
        "  GEOSYNC_AUDIT_SECRET: A9f2K7pQ1zX4mR8t  # pragma: allowlist secret\n",
        encoding="utf-8",
    )
    assert sec.scan_with_regex(tmp_path) == []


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


def test_detect_secrets_hash_line_is_a_digest_not_a_credential(tmp_path: Path) -> None:
    baseline = tmp_path / ".secrets.baseline"
    baseline.write_text(
        '        "hashed_secret": "5baa61e4c9b93f3f0682250b6cf8331b7ee68fd8",\n',
        encoding="utf-8",
    )
    assert sec.scan_with_regex(tmp_path) == []


@pytest.mark.parametrize(
    "line",
    [
        # not a 40-hex digest: a real-looking credential in the same key stays red
        '        "hashed_secret": "AKfycbx9Q2mZ7pL4vR8tN1wJ3hK6sD0gY5uC",',
        # a digest line that also carries a second assignment is not exempt
        '"hashed_secret": "5baa61e4c9b93f3f0682250b6cf8331b7ee68fd8", "api_key": "AKfycbx9Q2mZ7pL4vR8tN1wJ3hK6sD0gY5uC"',
    ],
)
def test_detect_secrets_hash_exemption_keeps_near_misses_red(tmp_path: Path, line: str) -> None:
    (tmp_path / "baseline.json").write_text(line + "\n", encoding="utf-8")
    assert sec.scan_with_regex(tmp_path), line
