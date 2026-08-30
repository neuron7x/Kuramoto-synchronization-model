#!/usr/bin/env python3
"""Deterministic full-tree ZIP builder for the D-002L-P2 engineering candidate package."""
from __future__ import annotations

import argparse
from pathlib import Path
import stat
import zipfile

EXCLUDED_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo"}
FIXED_DT = (1980, 1, 1, 0, 0, 0)


def iter_files(root: Path):
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(root)
        if any(part in EXCLUDED_DIRS for part in rel.parts):
            continue
        if path.suffix in EXCLUDED_SUFFIXES:
            continue
        yield path, rel


def build(root: Path, out: Path) -> None:
    root = root.resolve()
    out = out.resolve()
    if root == out or root in out.parents:
        raise ValueError("output ZIP must be outside repository root")
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path, rel in iter_files(root):
            info = zipfile.ZipInfo(f"{root.name}/{rel.as_posix()}", date_time=FIXED_DT)
            info.create_system = 3
            mode = 0o755 if (path.stat().st_mode & stat.S_IXUSR) else 0o644
            info.external_attr = (mode & 0xFFFF) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            with path.open("rb") as src, zf.open(info, "w") as dst:
                while chunk := src.read(1024 * 1024):
                    dst.write(chunk)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    ap.add_argument("--out", type=Path, required=True)
    ns = ap.parse_args()
    build(ns.root, ns.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
