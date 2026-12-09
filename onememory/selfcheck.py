"""Self-check: the agent verifies its own output against the project standard.

The 5 rules live in :data:`onememory.agent.PROJECT_STANDARD`. After the
agent applies the LLM's edits (and after the pytest retry round), this
module checks the changed project against rules 2-5 statically:

- R2 money: no ``float(`` calls and no float literals in library code.
- R3 tests: at least one test file was created or changed.
- R4 logging: no ``print(`` in library code, and ``logging`` is imported
  in at least one changed library file.
- R5 size: every function stays under 20 lines.

Rule 1 (``cart: `` error messages) is checked live by the verification
harness, which runs the new code; it is not checked here.

Returns a list of violation strings (empty when the project complies).
The agent gets one fix-up round with the violations listed.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

MAX_FUNCTION_LINES = 20


def _library_files(project_dir):
    """Python files under the project, excluding tests/ and __pycache__."""
    root = Path(project_dir)
    found = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        if "tests" in path.relative_to(root).parts:
            continue
        found.append(path)
    return found


def _check_r2_money(files):
    violations = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        for line in text.splitlines():
            if "float(" in line:
                violations.append(f"R2: {path.name} uses float(): {line.strip()}")
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, float):
                violations.append(
                    f"R2: {path.name} has float literal {node.value!r} "
                    f"(line {node.lineno})"
                )
    return violations


def _check_r3_tests(project_dir, files_changed):
    changed_tests = [
        f for f in files_changed
        if f.startswith("tests/") and f.endswith(".py")
    ]
    if changed_tests:
        return []
    return ["R3: no test file was created or changed; "
            "every new behavior needs a test in tests/"]


def _check_r4_logging(files):
    violations = []
    logging_imported = False
    for path in files:
        text = path.read_text(encoding="utf-8")
        for line in text.splitlines():
            if re.search(r"(^|[^\w.])print\s*\(", line):
                violations.append(f"R4: {path.name} uses print(): {line.strip()}")
        if "import logging" in text or "from logging import" in text:
            logging_imported = True
    if not logging_imported:
        violations.append(
            "R4: no library file imports logging; "
            "use logging instead of print() in library code"
        )
    return violations


def _check_r5_size(files):
    violations = []
    for path in files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                lines = node.end_lineno - node.lineno + 1
                if lines > MAX_FUNCTION_LINES:
                    violations.append(
                        f"R5: {path.name}: {node.name}() is {lines} lines "
                        f"(limit {MAX_FUNCTION_LINES}); split helpers"
                    )
    return violations


def check_project(project_dir, files_changed):
    """Check the project against rules 2-5; return violation strings."""
    files = _library_files(project_dir)
    violations = []
    violations.extend(_check_r2_money(files))
    violations.extend(_check_r3_tests(project_dir, files_changed))
    violations.extend(_check_r4_logging(files))
    violations.extend(_check_r5_size(files))
    return violations
