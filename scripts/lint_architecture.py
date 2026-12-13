#!/usr/bin/env python3
"""Architectural lint. Enforces ADRs that tests cannot.

Playbook AP-19: every enforcement mechanism in the playbook reads *code*. An
ADR is the one artifact that can assert anything and never be contradicted.
This script is how ADR-010 stops being prose.

Rule 1 (ADR-010) -- provider SDKs and HTTP clients are imported only inside
src/dynaflows/gateway/.

Rule 2 (ADR-017) -- the filesystem is touched only inside the packages listed
below. "No other module calls write_text" is a property a parser can check.

Rule 3 (ADR-016) -- nothing in src/ imports `subprocess`. The two modules that
could were archived with the pipelines that needed them (ADR-029), so the ban
has no exceptions left. `experiments/` is not part of the package.

The rule that kept LangGraph interrupt nodes pure (ADR-007) is in
`history/read_pipeline/scripts/`: there are no such nodes any more, and a rule
with no subject is untested by construction (AP-11).

Usage:  lint_architecture.py [PATH ...]      (default: the whole src tree)
Exit:   0 clean, 1 violations, 2 bad invocation.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterable
from pathlib import Path

GATEWAY_ONLY_MODULES = frozenset({"httpx", "openai", "langchain_openai", "requests", "aiohttp"})
GATEWAY_PACKAGE = Path("src") / "dynaflows" / "gateway"

# ADR-016/ADR-017. `store` owns run artifacts and input resolution; `playbook`
# and `gateway` own their SQLite files and the corpus they index; `settings`
# resolves the project root and reads .env. Every one of these is a deliberate,
# reviewed exception, which is why they are listed by name rather than by a
# pattern that would quietly admit the next module too.
FILESYSTEM_PACKAGES = (
    Path("src") / "dynaflows" / "store",
    Path("src") / "dynaflows" / "playbook",
    Path("src") / "dynaflows" / "gateway",
    # Owns its fixtures and manifest the way `playbook` owns its corpus
    # (ADR-022). Added with the same justification as the others rather than
    # as a convenience: this package's whole job is reading files it ships.
    Path("src") / "dynaflows" / "calibration",
)

# ADR-016. The filesystem rule cannot see `subprocess.run("rm -rf ...")`: an AST
# walk sees the attribute `run`, an ordinary method name. So the IMPORT is banned.
BANNED_MODULES = frozenset({"subprocess"})

# Data, not code. The calibration fixtures are deliberately defective by
# design -- planted exception swallowing, a logged credential, a retry of a
# non-retryable error -- so every rule here would fire on them correctly and
# every fire would be noise.
NOT_SOURCE = (Path("src") / "dynaflows" / "calibration" / "fixtures",)
FILESYSTEM_MODULES = frozenset({"settings.py", "cli.py", "doctor.py"})
# Write calls first: these are what ADR-016 forbids. Reads are listed too,
# because ADR-017's whole point is that reading happens in ONE place.
#
# NOT listed, deliberately: `replace` and `copy`. `Path.replace` renames a file,
# but `dataclasses.replace` and `dict.copy` are ordinary code and appear all
# over this repo. An AST walk sees only the attribute name, so including them
# made the linter fire four times on correct code the first time it ran -- and
# a gate that fires on ordinary work is a gate people disable (playbook 5.2,
# Pattern 5). `rename` and `unlink` cover the same ground unambiguously. This
# is a real hole in the rule and it is named here rather than left to be
# discovered.
FILESYSTEM_CALLS = frozenset(
    {
        "write_text",
        "write_bytes",
        "mkdir",
        "touch",
        "unlink",
        "rmdir",
        "rename",
        "chmod",
        "symlink_to",
        "rmtree",
        "remove",
        "makedirs",
        "copytree",
        "read_text",
        "read_bytes",
        "iterdir",
        "rglob",
        "glob",
        "walk",
    }
)


def _root_module(name: str) -> str:
    return name.split(".", 1)[0]


def _imports(tree: ast.AST) -> Iterable[tuple[str, int]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield _root_module(alias.name), node.lineno
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield _root_module(node.module), node.lineno


def _call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def _filesystem_violations(tree: ast.AST, relative: Path) -> list[str]:
    """ADR-016 and ADR-017, enforced instead of asserted."""
    if any(package in relative.parents for package in FILESYSTEM_PACKAGES):
        return []
    if relative.name in FILESYSTEM_MODULES:
        return []
    problems = []
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
        name = _call_name(call)
        if name in FILESYSTEM_CALLS:
            problems.append(
                f"{relative}:{call.lineno}: ADR-016/ADR-017 violation -- "
                f"'{name}()' touches the filesystem outside "
                f"{FILESYSTEM_PACKAGES[0]}/ and the packages listed beside it"
            )
    return problems


def check_file(path: Path, project_root: Path) -> list[str]:
    try:
        relative = path.resolve().relative_to(project_root.resolve())
    except ValueError:
        relative = path
    if any(directory in relative.parents for directory in NOT_SOURCE):
        return []
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError as exc:
        return [f"{path}:{exc.lineno}: syntax error, cannot lint: {exc.msg}"]

    violations: list[str] = []
    if GATEWAY_PACKAGE not in relative.parents:
        violations += [
            f"{relative}:{lineno}: ADR-010 violation -- '{module}' may only be imported "
            f"inside {GATEWAY_PACKAGE}/"
            for module, lineno in _imports(tree)
            if module in GATEWAY_ONLY_MODULES
        ]
    violations += [
        f"{relative}:{lineno}: ADR-016 violation -- '{module}' may not be imported in src/; "
        "code that can spawn a process can do anything the filesystem rule forbids"
        for module, lineno in _imports(tree)
        if module in BANNED_MODULES
    ]
    return violations + _filesystem_violations(tree, relative)


def find_project_root(start: Path) -> Path:
    for candidate in (start.resolve(), *start.resolve().parents):
        if (candidate / "pyproject.toml").is_file():
            return candidate
    raise SystemExit("pyproject.toml not found; run inside the project")


def main(argv: list[str]) -> int:
    project_root = find_project_root(Path(__file__).parent)
    targets = [Path(a) for a in argv] if argv else sorted((project_root / "src").rglob("*.py"))

    violations: list[str] = []
    checked = 0
    for target in targets:
        if target.suffix != ".py" or not target.is_file():
            continue
        checked += 1
        violations.extend(check_file(target, project_root))

    for violation in violations:
        print(violation, file=sys.stderr)
    if violations:
        print(f"\n{len(violations)} violation(s) in {checked} file(s).", file=sys.stderr)
        return 1
    print(f"lint_architecture: {checked} file(s) clean (ADR-010, ADR-016/017).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
