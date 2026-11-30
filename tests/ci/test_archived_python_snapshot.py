# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Keep preserved Git blobs immutable while linting paths outside the snapshot."""

import csv
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = Path("archive_snapshots/github_9e6e4792_unique")


def test_preserved_python_matches_recorded_git_blobs() -> None:
    """Preserved Python paths and bytes match the snapshot's original Git inventory."""
    archive = ROOT / SNAPSHOT
    with (archive / "MANIFEST.tsv").open(encoding="utf-8", newline="") as manifest:
        expected = {
            Path(row["original_path"]): row["git_blob_sha"]
            for row in csv.DictReader(manifest, delimiter="\t")
            if row["original_path"].endswith(".py")
        }
    actual = {file.relative_to(archive) for file in archive.rglob("*.py")}
    assert expected and actual == expected.keys()
    for path, expected_blob in expected.items():
        measured = subprocess.check_output(
            ["git", "hash-object", "--no-filters", "--", str(archive / path)],
            cwd=ROOT,
            text=True,
        )
        assert measured.strip() == expected_blob, path


def test_lint_scope_excludes_only_exact_historical_path(tmp_path: Path) -> None:
    """Nested and lookalike runtime paths stay within the lint scope."""
    shutil.copyfile(ROOT / "ruff.toml", tmp_path / "ruff.toml")
    preserved = SNAPSHOT / "sample.py"
    active = {
        Path("runtime") / preserved,
        SNAPSHOT.with_name(SNAPSHOT.name + "_live") / "sample.py",
        Path("application/sample.py"),
    }
    for path in active | {preserved}:
        full = tmp_path / path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text("import unused\n", encoding="utf-8")

    output = subprocess.check_output(
        [sys.executable, "-m", "ruff", "check", "--show-files", "."],
        cwd=tmp_path,
        text=True,
    )
    # Ruff releases that discover TOML files also list the test configuration.
    found = {
        path.relative_to(tmp_path)
        for line in output.splitlines()
        if (path := Path(line)).suffix == ".py"
    }
    assert found == active
