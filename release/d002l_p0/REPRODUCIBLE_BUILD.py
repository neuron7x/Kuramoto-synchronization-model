#!/usr/bin/env python3
"""Build a deterministic GeoSync reconstructed ZIP from the repository root."""
from __future__ import annotations
from pathlib import Path
import argparse, os, stat, zipfile

EXCLUDED_DIRS={'.git','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache'}
EXCLUDED_SUFFIXES={'.pyc','.pyo'}
FIXED_DT=(1980,1,1,0,0,0)

def iter_files(root: Path):
    for p in sorted(root.rglob('*')):
        if not p.is_file() or p.is_symlink():
            continue
        rel=p.relative_to(root)
        if any(part in EXCLUDED_DIRS for part in rel.parts):
            continue
        if p.suffix in EXCLUDED_SUFFIXES:
            continue
        yield p, rel

def build(root: Path, out: Path) -> None:
    root=root.resolve(); out=out.resolve()
    out.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as zf:
        for p, rel in iter_files(root):
            zi=zipfile.ZipInfo((root.name+'/'+rel.as_posix()), date_time=FIXED_DT)
            zi.create_system=3
            mode=0o755 if (p.stat().st_mode & stat.S_IXUSR) else 0o644
            zi.external_attr=(mode & 0xFFFF) << 16
            zi.compress_type=zipfile.ZIP_DEFLATED
            with p.open('rb') as src, zf.open(zi,'w') as dst:
                while True:
                    chunk=src.read(1024*1024)
                    if not chunk: break
                    dst.write(chunk)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[2])
    ap.add_argument('--out',type=Path,required=True)
    ns=ap.parse_args(); build(ns.root,ns.out)
if __name__=='__main__': main()
