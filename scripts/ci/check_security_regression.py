#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""SEC-016 — security regression corpus (fail-closed gate).

Seeded from the SEC-010 attack-surface review. It ratchets the dangerous-primitive surface so a
NEW instance cannot slip in silently: the review established the *current* safe baseline, this
gate keeps it. Fails closed (RED) when first-party code introduces:

  * ``os.system(``                          — never allowed (use subprocess list-argv)
  * unsafe ``yaml.load(`` (not safe_load, no SafeLoader) — YAML code-exec
  * a NEW ``shell=True`` site not in the allowlist — shell injection surface
  * a NEW ``pickle.load``/``Unpickler(...).load()`` site not in the allowlist — deserialize RCE

The allowlist (``.github/security_regression_allowlist.json``) records the KNOWN, reviewed sites
(the 2 committed-config ``shell=True`` runners and the 2 restricted-unpickler loads). A site that
disappears is fine (surface shrank); a NEW one is a regression → RED.

**Detection is AST-based, not line-based.** A line scanner reads prose: it fired on
``tools/evidence_protocol/sandbox.py:23``, a docstring paragraph explaining which commands the
module's own hygiene screen fails to catch. Documenting an attack is not committing one, and a
gate that cannot tell the two apart trains its owner to route around it — the failure mode the
whole corpus exists to prevent. The AST sees calls, so a primitive named in a docstring, a
comment, or a string literal is invisible, while a primitive *invoked* is caught under any alias
(``from os import system``, ``import pickle as p``). A file that will not parse is itself a
violation: fail-closed means an unreadable file is never assumed clean.

Scope: first-party source only (excludes tests/, .git/, vendored/build dirs). Pure stdlib.
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALLOW = ROOT / ".github" / "security_regression_allowlist.json"
FIRST_PARTY = [
    "geosync",
    "core",
    "execution",
    "runtime",
    "application",
    "scripts",
    "tools",
    "coherence_bridge",
    "research",
]

#: Loader names that make ``yaml.load`` safe. Anything else (or no Loader at all) is code-exec.
SAFE_LOADERS = frozenset({"SafeLoader", "CSafeLoader", "BaseLoader", "CBaseLoader"})

#: Call targets that hand a string to a shell or a deserialiser. ``os.system`` was the
#: only one the line-regex named; the AST pass can carry the rest at no extra cost.
FORBIDDEN_CALLS: dict[str, str] = {
    "os.system": "os.system( — forbidden (use subprocess list-argv)",
    "os.popen": "os.popen( — forbidden (use subprocess list-argv)",
    "yaml.unsafe_load": "yaml.unsafe_load( — use yaml.safe_load",
}

#: Substrings that make a string passed to exec()/eval() a smuggled primitive.
#: Moving to the AST deliberately stopped reading prose — which also stopped reading
#: ``exec("os.system('...')")``, a case the line-regex DID catch. Executing a string
#: is not prose: the literal is checked, the docstring beside it is not.
SMUGGLED_IN_EXEC = (
    "os.system",
    "os.popen",
    "subprocess.",
    "pickle.load",
    "yaml.load",
    "__import__",  # `eval("__import__('os').popen('id')")` names no module statically
)

#: Stated boundary, so nobody reads this gate as more than it is. A static AST pass
#: sees call TARGETS. It does not see a primitive reached dynamically —
#: ``getattr(os, "system")(...)``, or a module rebound through an intermediate name
#: (``import os as a; b = a; b.system(...)``). Neither did the line-regex this
#: replaced, so nothing regressed; both remain out of reach of any detector that does
#: not execute the code. The isolation in tools/evidence_protocol/sandbox.py is the
#: boundary; this corpus is the ratchet on what is written plainly.


def _iter_py() -> list[Path]:
    # exclude this gate itself: it names every primitive it detects, and a
    # detector must not flag its own vocabulary.
    me = Path(__file__).resolve()
    out: list[Path] = []
    for top in FIRST_PARTY:
        d = ROOT / top
        if d.is_dir():
            out.extend(p for p in d.rglob("*.py") if "/tests/" not in str(p) and p.resolve() != me)
    return out


def _dotted(node: ast.expr) -> str:
    """Render a call target as a dotted name (``a.b.c``); '' when not a plain name path."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return ""
    parts.append(node.id)
    return ".".join(reversed(parts))


class _Aliases(ast.NodeVisitor):
    """Resolve ``import x as y`` / ``from x import y as z`` so an alias cannot hide a call."""

    def __init__(self) -> None:
        self.modules: dict[str, str] = {}  # local name -> real module ("p" -> "pickle")
        self.symbols: dict[str, str] = {}  # local name -> "module.symbol"

    def visit_Import(self, node: ast.Import) -> None:
        for a in node.names:
            self.modules[a.asname or a.name.split(".")[0]] = a.name
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        for a in node.names:
            self.symbols[a.asname or a.name] = f"{module}.{a.name}"
        self.generic_visit(node)


def _resolve(target: str, aliases: _Aliases) -> str:
    """Map a dotted call target onto its canonical ``module.symbol`` form."""
    if not target:
        return ""
    head, _, rest = target.partition(".")
    if not rest and head in aliases.symbols:
        return aliases.symbols[head]
    if head in aliases.modules:
        return f"{aliases.modules[head]}.{rest}" if rest else aliases.modules[head]
    return target


def _yaml_load_is_safe(call: ast.Call) -> bool:
    """True when a ``yaml.load`` call pins a non-executing Loader."""
    for kw in call.keywords:
        if kw.arg == "Loader":
            name = (
                kw.value.attr
                if isinstance(kw.value, ast.Attribute)
                else (kw.value.id if isinstance(kw.value, ast.Name) else "")
            )
            return name in SAFE_LOADERS
    # Positional Loader (yaml.load(text, SafeLoader)) is equally explicit.
    if len(call.args) >= 2:
        arg = call.args[1]
        name = (
            arg.attr
            if isinstance(arg, ast.Attribute)
            else (arg.id if isinstance(arg, ast.Name) else "")
        )
        return name in SAFE_LOADERS
    return False


def scan_source(rel: str, source: str) -> tuple[list[str], set[str], set[str]]:
    """Return (line-level violations, files with shell=True, files with a pickle load).

    A ``SyntaxError`` is reported as a violation rather than skipped: a file the
    gate cannot read is a file the gate cannot clear.
    """
    viol: list[str] = []
    shell_sites: set[str] = set()
    pickle_sites: set[str] = set()
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        viol.append(
            f"{rel}:{exc.lineno or 0}  unparseable — the gate cannot clear it (fail-closed)"
        )
        return viol, shell_sites, pickle_sites

    aliases = _Aliases()
    aliases.visit(tree)

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        target = _resolve(_dotted(node.func), aliases)

        if target in FORBIDDEN_CALLS:
            viol.append(f"{rel}:{node.lineno}  {FORBIDDEN_CALLS[target]}")

        if target in ("exec", "eval", "builtins.exec", "builtins.eval"):
            for arg in node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    hit = next((p for p in SMUGGLED_IN_EXEC if p in arg.value), None)
                    if hit is not None:
                        viol.append(
                            f"{rel}:{node.lineno}  {hit} smuggled through "
                            f"{target}( — the string IS the code"
                        )

        if target in ("yaml.load", "ruamel.yaml.load") and not _yaml_load_is_safe(node):
            viol.append(f"{rel}:{node.lineno}  unsafe yaml.load( — use yaml.safe_load")

        for kw in node.keywords:
            if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                shell_sites.add(rel)

        if target in ("pickle.load", "pickle.loads", "cPickle.load", "cPickle.loads"):
            pickle_sites.add(rel)
        # `Unpickler(...).load()` — the attribute's value is the constructor call.
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "load"
            and isinstance(node.func.value, ast.Call)
            and _resolve(_dotted(node.func.value.func), aliases).endswith("Unpickler")
        ):
            pickle_sites.add(rel)

    return viol, shell_sites, pickle_sites


def main() -> int:
    allow = json.loads(ALLOW.read_text()) if ALLOW.exists() else {}
    allow_shell = set(allow.get("shell_true", {}))
    allow_pickle = set(allow.get("pickle_load", {}))

    viol: list[str] = []
    for p in _iter_py():
        rel = str(p.relative_to(ROOT))
        text = p.read_text(encoding="utf-8", errors="ignore")
        lines, shell_sites, pickle_sites = scan_source(rel, text)
        viol.extend(lines)
        if rel in shell_sites and rel not in allow_shell:
            viol.append(f"{rel}  NEW shell=True site not in allowlist")
        if rel in pickle_sites and rel not in allow_pickle:
            viol.append(
                f"{rel}  NEW pickle load site not in allowlist "
                f"(add a restricted unpickler + allowlist entry)"
            )

    if viol:
        print(
            f"[-] security-regression gate RED: {len(viol)} new dangerous-primitive site(s) "
            f"vs the SEC-010 baseline:",
            file=sys.stderr,
        )
        for v in viol:
            print(f"    {v}", file=sys.stderr)
        print(
            "    Remove the primitive, or (if reviewed + genuinely required) add it to "
            ".github/security_regression_allowlist.json with a reason.",
            file=sys.stderr,
        )
        return 1
    print(
        f"[+] security-regression gate GREEN: no unallowlisted os.system/unsafe-yaml/"
        f"shell=True/pickle-load in {len(FIRST_PARTY)} first-party trees "
        f"({len(allow_shell)} shell + {len(allow_pickle)} pickle allowlisted)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
