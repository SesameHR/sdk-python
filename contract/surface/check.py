"""Surface check: does the Python SDK expose the same public methods as the TS SDK?

Walks a TS `SesameSDK` instance (contract/surface/ts_surface.mjs) and a Python one, maps TS
camelCase to Python snake_case (`as` -> `as_`), applies contract/exclusions.json and reports:

  (a) TS methods missing in Python          -> fails
  (b) Python methods with no TS counterpart  -> fails
  (c) TS methods with no contract case       -> fails unless --report-only

Run from the repo root (needs `npm ci --prefix contract/js` and the package importable):

  .venv/bin/python contract/surface/check.py [--report-only] [--sdk <path|version|dist-tag>]
                                             [--prefix <ts path prefix>] [--list]
"""

from __future__ import annotations

import argparse
import dataclasses
import enum
import fnmatch
import functools
import inspect
import json
import keyword
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

CONTRACT_DIR = Path(__file__).resolve().parent.parent
TS_SURFACE = CONTRACT_DIR / "surface" / "ts_surface.mjs"
PY_ONLY_PREFIX = "py:"
# Exists on both sides but cannot be an HTTP contract case (pure helpers); covered by pytest.
NO_CASE_PREFIX = "nocase:"


# --- TS side -------------------------------------------------------------------------------------


def ts_surface(sdk: str | None) -> dict[str, Any]:
    command = ["node", str(TS_SURFACE)] + (["--sdk", sdk] if sdk else [])
    completed = subprocess.run(command, check=True, capture_output=True, text=True)
    return json.loads(completed.stdout)


def to_snake(segment: str) -> str:
    snake = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", segment)
    snake = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", snake).lower()
    return f"{snake}_" if keyword.iskeyword(snake) else snake


def to_python_path(ts_path: str) -> str:
    head, *rest = ts_path.split(".")
    if head in ("SesameSDK", "module"):
        return ".".join([head, *(to_snake(part) for part in rest)])
    return ".".join(to_snake(part) for part in ts_path.split("."))


# --- Python side ---------------------------------------------------------------------------------


def py_surface() -> set[str]:
    import sesamehr
    from pydantic import BaseModel
    from sesamehr import SesameSDK
    from sesamehr.bi import BiClient
    from sesamehr.http import HttpClient

    def is_module(value: Any) -> bool:
        cls = type(value)
        if not cls.__module__.startswith("sesamehr"):
            return False
        if isinstance(value, (type, BaseModel, enum.Enum, HttpClient, BiClient)):
            return False
        return not dataclasses.is_dataclass(value)

    methods: set[str] = set()

    def walk(obj: Any, prefix: str, stack: set[int]) -> None:
        if id(obj) in stack:
            return
        stack.add(id(obj))
        names = set(vars(obj)) if hasattr(obj, "__dict__") else set()
        for klass in type(obj).__mro__:
            if klass is not object:
                names.update(vars(klass))
        for name in sorted(names):
            if name.startswith("_"):
                continue
            static = inspect.getattr_static(obj, name)
            if isinstance(static, (staticmethod, classmethod)):
                owner = "SesameSDK." if obj is sdk else prefix
                methods.add(f"{owner}{name}")
            elif isinstance(static, (property, functools.cached_property)):
                value = getattr(obj, name)
                if is_module(value):
                    walk(value, f"{prefix}{name}.", stack)
            elif inspect.isfunction(static):
                methods.add(f"{prefix}{name}")
            elif is_module(static):
                walk(static, f"{prefix}{name}.", stack)
            elif callable(static) and not isinstance(static, type):
                methods.add(f"{prefix}{name}")
        stack.discard(id(obj))

    sdk = SesameSDK(token="test-token", region="EU1", company_id="company-1", employee_id="employee-1")
    try:
        walk(sdk, "", set())
    finally:
        sdk.close()

    for name in getattr(sesamehr, "__all__", []):
        if inspect.isfunction(getattr(sesamehr, name)):
            methods.add(f"module.{name}")
    return methods


# --- Cases and exclusions ------------------------------------------------------------------------


def covered_ts_calls() -> set[str]:
    calls: set[str] = set()
    for path in (CONTRACT_DIR / "cases").rglob("*.json"):
        for case in json.loads(path.read_text()):
            spec = case.get("js") or {}
            if spec.get("call"):
                calls.add(spec["call"])
            calls.update(step["call"] for step in spec.get("via", []) if step.get("call"))
    return calls


def load_exclusions() -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    raw: dict[str, str] = json.loads((CONTRACT_DIR / "exclusions.json").read_text())
    prefixes = (PY_ONLY_PREFIX, NO_CASE_PREFIX)
    ts = {key: reason for key, reason in raw.items() if not key.startswith(prefixes)}
    py = {key.removeprefix(PY_ONLY_PREFIX): reason for key, reason in raw.items() if key.startswith(PY_ONLY_PREFIX)}
    no_case = {key.removeprefix(NO_CASE_PREFIX): reason for key, reason in raw.items() if key.startswith(NO_CASE_PREFIX)}
    return ts, py, no_case


def matches(path: str, patterns: dict[str, str]) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


# --- Report --------------------------------------------------------------------------------------


LIST_LIMIT = 60


def show(lines: list[str], paths: list[str], full: bool) -> None:
    """Print every entry, or (long lists) the count per top-level accessor."""
    if full:
        for line in lines:
            print(f"      {line}")
    elif paths:
        counts = Counter(path.split(".")[0] for path in paths)
        print("      by accessor: " + ", ".join(f"{name} {count}" for name, count in counts.most_common()))
        print("      (--list or --prefix <accessor> to see them)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report-only", action="store_true", help="do not fail on (c) uncovered TS methods")
    parser.add_argument("--sdk", help="TS SDK to compare against: path, npm version or dist-tag (default: pinned)")
    parser.add_argument("--prefix", default="", help="only report TS paths starting with this prefix")
    parser.add_argument("--list", action="store_true", help="list every method in (a)/(b)/(c), never just counts")
    args = parser.parse_args()

    ts = ts_surface(args.sdk)
    ts_excluded, py_excluded, no_case = load_exclusions()
    ts_methods = sorted(m for m in ts["methods"] if m.startswith(args.prefix))
    py_methods = py_surface()

    expected = {to_python_path(m): m for m in ts_methods if not matches(m, ts_excluded)}
    py_scope = {m for m in py_methods if not args.prefix or m.startswith(to_python_path(args.prefix))}

    missing = sorted(ts_m for py_m, ts_m in expected.items() if py_m not in py_methods)
    extra = sorted(m for m in py_scope if m not in expected and not matches(m, py_excluded))
    covered = covered_ts_calls()
    uncovered = sorted(m for m in expected.values() if m not in covered and not matches(m, no_case))

    stale = sorted(
        [p for p in ts_excluded if not any(fnmatch.fnmatchcase(m, p) for m in ts["methods"])]
        + [PY_ONLY_PREFIX + p for p in py_excluded if not any(fnmatch.fnmatchcase(m, p) for m in py_methods)]
        + [NO_CASE_PREFIX + p for p in no_case if not any(fnmatch.fnmatchcase(m, p) for m in ts["methods"])]
    )

    print(f"TS @sesamehr/sdk {ts['version']} ({ts['source']}) vs Python sesamehr")
    print(f"TS methods: {len(ts_methods)} ({len(ts_methods) - len(expected)} excluded) | Python methods: {len(py_scope)}")
    print(f"(a) TS methods missing in Python:       {len(missing)}")
    show([f"{m}  ->  {to_python_path(m)}" for m in missing], missing, args.list or len(missing) <= LIST_LIMIT)
    print(f"(b) Python methods with no TS twin:     {len(extra)}")
    show(extra, extra, args.list or len(extra) <= LIST_LIMIT)
    print(f"(c) TS methods without a contract case: {len(uncovered)} of {len(expected)}")
    show(uncovered, uncovered, args.list)
    for entry in stale:
        print(f"WARN exclusions.json entry matches nothing: {entry}")

    failed = bool(missing or extra or (uncovered and not args.report_only))
    print("FAIL" if failed else "OK" + (" (report-only: (c) not enforced)" if uncovered else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
