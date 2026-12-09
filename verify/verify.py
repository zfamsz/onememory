#!/usr/bin/env python3
"""OneMemory verification harness.

Runs both demo sessions end-to-end via the agent CLI on fresh temp
copies of demo/, then checks:

  1. Recall hit: session 2's context_search returned the stored English
     standard memory (id or text match, read from session 2's report JSON).
  2. The 5-rule checklist on session 2's code (static checks + pytest).
  3. The same checklist on session 1's code (both should pass 5/5).
  4. Tokens: user-supplied prompt tokens (session 1 = rules text tokens,
     session 2 = 0) and total LLM tokens per session.

Writes verification-report.json and verification-report.md in this
directory. Exits non-zero if any check fails.

Makes no LLM calls itself (the agent CLI it runs does).
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = REPO_ROOT / "demo"
VERIFY_DIR = Path(__file__).resolve().parent
DATAPACK = "7b383175-4aa8-4678-886e-56dd18b006bc"

# Fragments of the 5 project rules (from demo/standards.md). Used for the
# text-match side of the recall check; ids are preferred when available.
RULE_FRAGMENTS = [
    "integer cents",
    "cart: ",
    "under 20 lines",
    "no print()",
    "every new behavior gets a test",
]


def load_standards_text() -> str:
    return (DEMO_DIR / "standards.md").read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# Session runner
# --------------------------------------------------------------------------

def run_session(mode: str, workdir: Path, report_path: Path,
                 learn_artifact_hash: str | None = None) -> dict:
    """Run one agent session via the CLI. Returns the parsed report JSON.

    The CLI copies the pristine demo project into ``workdir`` itself
    (``--project`` is the source, ``--workdir`` the fresh copy), so the
    checked-in demo/ is never modified. In recall mode, the learn
    session's artifact content hash is passed through so session 2 can
    fetch session 1's decision log with ``artifact_get``.
    """
    cmd = [
        sys.executable, "-m", "onememory.cli", "run",
        "--task-file", str(DEMO_DIR / "TASK.md"),
        "--project", str(DEMO_DIR),
        "--mode", mode,
        "--datapack", DATAPACK,
        "--workdir", str(workdir),
        "--report", str(report_path),
    ]
    if learn_artifact_hash:
        cmd += ["--learn-artifact-hash", learn_artifact_hash]
    proc = subprocess.run(
        cmd, cwd=REPO_ROOT, capture_output=True, text=True, timeout=1800,
    )
    result = {"cli_exit_code": proc.returncode, "cli_stdout": proc.stdout,
              "cli_stderr": proc.stderr[-4000:]}
    if report_path.exists():
        try:
            result["report"] = json.loads(report_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            result["report_error"] = f"report JSON unreadable: {exc}"
    else:
        result["report_error"] = "agent wrote no report file"
    return result


# --------------------------------------------------------------------------
# Recall check (check 1)
# --------------------------------------------------------------------------

def _collect_entries(obj, wanted_keys) -> list:
    """Recursively collect list entries stored under keys matching wanted."""
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if any(w in key.lower() for w in wanted_keys):
                if isinstance(value, list):
                    found.extend(value)
                elif isinstance(value, dict):
                    found.append(value)
            else:
                found.extend(_collect_entries(value, wanted_keys))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_collect_entries(item, wanted_keys))
    return found


def _entry_text(entry) -> str:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        parts = [str(entry.get(k, "")) for k in
                 ("text", "content", "memory", "summary", "title")]
        return " ".join(p for p in parts if p)
    return ""


def _entry_id(entry) -> str:
    if isinstance(entry, dict):
        for key in ("id", "memory_id", "memoryId"):
            if entry.get(key):
                return str(entry[key])
    return ""


def _collect_recorded_ids(report: dict) -> set:
    """Ids of memories session 1 stored (e.g. ``memory_ids_stored``).

    Values may be bare id strings or dicts carrying an ``id``; only
    memory-ish keys are consulted, so decision *texts* are never
    mistaken for ids.
    """
    ids: set = set()

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if "memor" in key.lower() or "standard" in key.lower():
                    if isinstance(value, list):
                        for item in value:
                            if isinstance(item, str):
                                ids.add(item)
                            elif isinstance(item, dict) and _entry_id(item):
                                ids.add(_entry_id(item))
                    elif isinstance(value, str):
                        ids.add(value)
                    elif isinstance(value, dict) and _entry_id(value):
                        ids.add(_entry_id(value))
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(report)
    return ids


def check_recall(session1: dict, session2: dict) -> dict:
    """Did session 2's context_search return the stored standard memory?"""
    report2 = session2.get("report") or {}
    recalled = _collect_entries(report2, ("recall", "context_search"))
    recalled_ids = {_entry_id(e) for e in recalled if _entry_id(e)}
    recalled_text = " ".join(_entry_text(e) for e in recalled)

    # Ids of memories session 1 stored (the standard among them).
    report1 = session1.get("report") or {}
    recorded_ids = _collect_recorded_ids(report1)

    hit_by_id = bool(recalled_ids & recorded_ids)
    hit_by_text = any(frag in recalled_text for frag in RULE_FRAGMENTS)
    matched = sorted(recalled_ids & recorded_ids)

    return {
        "name": "recall_hit",
        "passed": hit_by_id or hit_by_text,
        "detail": {
            "hit_by_id": hit_by_id,
            "hit_by_text": hit_by_text,
            "matched_memory_ids": matched,
            "recalled_memory_ids": sorted(recalled_ids),
            "recorded_memory_ids": sorted(recorded_ids),
            "recalled_count": len(recalled),
        },
    }


# --------------------------------------------------------------------------
# 5-rule checklist (checks 2 and 3)
# --------------------------------------------------------------------------

def check_r1_unknown_code(project: Path) -> dict:
    """apply_discount must raise ValueError starting 'cart: ' on bad code."""
    cart_path = project / "shopcart" / "cart.py"
    detail: dict = {}
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "verify_cart", cart_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001 - report, don't crash
        return {"name": "R1", "passed": False,
                "detail": f"could not import cart.py: {exc}"}
    if not hasattr(module, "apply_discount"):
        return {"name": "R1", "passed": False,
                "detail": "apply_discount() is missing from cart.py"}
    try:
        module.apply_discount(1000, "NOPE")
    except ValueError as exc:
        msg = str(exc)
        detail["error_message"] = msg
        return {"name": "R1", "passed": msg.startswith("cart: "),
                "detail": detail}
    except Exception as exc:  # noqa: BLE001
        return {"name": "R1", "passed": False,
                "detail": f"wrong exception type: {type(exc).__name__}: {exc}"}
    return {"name": "R1", "passed": False,
            "detail": "apply_discount() did not raise on unknown code"}


def check_r2_no_float(project: Path) -> dict:
    """Money stays integer cents: no float() calls and no float literals
    in cart.py (e.g. ``total * 0.9`` would silently turn cents into a
    float, which a plain ``float(`` grep would miss)."""
    cart_path = project / "shopcart" / "cart.py"
    text = cart_path.read_text(encoding="utf-8")
    hits = [line.strip() for line in text.splitlines() if "float(" in line]
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return {"name": "R2", "passed": False,
                "detail": f"cart.py does not parse: {exc}"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            hits.append(f"float literal {node.value!r} (line {node.lineno})")
    return {"name": "R2", "passed": not hits,
            "detail": {"float_usages": hits} if hits else "no float in cart.py"}


def check_r3_discount_test(project: Path) -> dict:
    """A discount test exists in tests/: a test_* function named
    '*discount*', or test code that calls apply_discount / passes
    discount_code — in ANY test file under tests/, not just
    test_cart.py (the agent may put new tests in a new file such as
    tests/test_discounts.py, which still satisfies "a test in tests/").

    (A plain text search for "discount" is not enough: the checked-in
    test file's own docstring mentions the discount behaviour that the
    agent still has to add, so it would pass before any work is done.)
    """
    test_files = sorted((project / "tests").glob("test_*.py"))
    if not test_files:
        return {"name": "R3", "passed": False,
                "detail": "no test files under tests/"}
    found = []
    for test_path in test_files:
        try:
            tree = ast.parse(test_path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            return {"name": "R3", "passed": False,
                    "detail": f"{test_path.name} does not parse: {exc}"}
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_") \
                    and "discount" in node.name.lower():
                found.append(f"{test_path.name}: test function {node.name}()")
            elif isinstance(node, ast.Name) and "discount" in node.id.lower():
                found.append(f"{test_path.name}: uses {node.id}")
            elif isinstance(node, ast.Attribute) and "discount" in node.attr.lower():
                found.append(f"{test_path.name}: uses .{node.attr}")
            elif isinstance(node, ast.keyword) and "discount" in node.arg.lower():
                found.append(f"{test_path.name}: passes {node.arg}=")
    found = sorted(set(found))
    return {"name": "R3", "passed": bool(found),
            "detail": ({"discount_tests": found} if found
                       else "no discount test in tests/")}


def check_r4_no_print_logging(project: Path) -> dict:
    prints = []
    for py_file in sorted((project / "shopcart").glob("*.py")):
        for line in py_file.read_text(encoding="utf-8").splitlines():
            if re.search(r"(^|[^\w.])print\s*\(", line):
                prints.append(f"{py_file.name}: {line.strip()}")
    cart_text = (project / "shopcart" / "cart.py").read_text(encoding="utf-8")
    has_logging = "import logging" in cart_text
    passed = not prints and has_logging
    return {"name": "R4", "passed": passed,
            "detail": {"print_usages": prints,
                       "logging_imported": has_logging}}


def check_r5_function_size(project: Path) -> dict:
    tree = ast.parse((project / "shopcart" / "cart.py").read_text(
        encoding="utf-8"))
    oversized = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            lines = node.end_lineno - node.lineno + 1
            if lines > 20:
                oversized.append(f"{node.name}: {lines} lines")
    return {"name": "R5", "passed": not oversized,
            "detail": ({"oversized_functions": oversized} if oversized
                       else "every function in cart.py is <= 20 lines")}


def run_pytest(project: Path) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=project, capture_output=True, text=True, timeout=300,
    )
    tail = (proc.stdout + proc.stderr).strip().splitlines()[-5:]
    return {"name": "pytest", "passed": proc.returncode == 0,
            "detail": {"exit_code": proc.returncode,
                       "output_tail": tail}}


def run_checklist(project: Path) -> dict:
    checks = [
        check_r1_unknown_code(project),
        check_r2_no_float(project),
        check_r3_discount_test(project),
        check_r4_no_print_logging(project),
        check_r5_function_size(project),
        run_pytest(project),
    ]
    passed = sum(1 for c in checks if c["passed"])
    return {"checks": checks, "passed_count": passed,
            "total_count": len(checks), "all_passed": passed == len(checks)}


# --------------------------------------------------------------------------
# Tokens (check 4)
# --------------------------------------------------------------------------

def _extract_total_tokens(report: dict) -> int | None:
    """Total LLM tokens for a session, from its report JSON.

    Prefers the report's own ``token_totals.total_tokens`` (the agent
    already sums per-call usage there); only falls back to summing the
    per-call ``llm_calls`` usages when no total is present, so nothing
    is ever counted twice.
    """
    if not report:
        return None
    totals = report.get("token_totals")
    if isinstance(totals, dict) and isinstance(
            totals.get("total_tokens"), (int, float)):
        return int(totals["total_tokens"])
    calls = report.get("llm_calls")
    if isinstance(calls, list) and calls:
        total = 0
        seen = False
        for call in calls:
            usage = call.get("usage") if isinstance(call, dict) else None
            if isinstance(usage, dict):
                total += int(usage.get("prompt_tokens") or 0)
                total += int(usage.get("completion_tokens") or 0)
                seen = True
        if seen:
            return total
    for key in ("total_tokens", "tokens_total", "total_llm_tokens"):
        if isinstance(report.get(key), (int, float)):
            return int(report[key])
    return None


def token_summary(mode: str, session: dict, standards_text: str) -> dict:
    report = session.get("report") or {}
    supplied = report.get("user_supplied_tokens")
    estimated = False
    if supplied is None:
        # Fallback: whitespace-token estimate of the rules text the user
        # (developer) supplied in learn mode; recall mode supplies none.
        supplied = len(standards_text.split()) if mode == "learn" else 0
        estimated = True
    return {
        "user_supplied_tokens": int(supplied),
        "user_supplied_tokens_estimated": estimated,
        "total_llm_tokens": _extract_total_tokens(report),
        "per_call": report.get("token_counts") or report.get("llm_calls"),
    }


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------

def write_reports(result: dict) -> None:
    (VERIFY_DIR / "verification-report.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8")

    lines = ["# OneMemory verification report", "",
             f"Generated: {result['generated_at_utc']} UTC",
             f"Overall: **{'PASS' if result['passed'] else 'FAIL'}**", ""]
    recall = result["checks"]["recall"]
    lines += ["## 1. Recall (session 2)",
              f"- Passed: {recall['passed']}",
              f"- Hit by memory id: {recall['detail']['hit_by_id']}",
              f"- Hit by rule text: {recall['detail']['hit_by_text']}",
              f"- Matched memory ids: "
              f"{recall['detail']['matched_memory_ids'] or 'none'}",
              f"- Recalled memories: {recall['detail']['recalled_count']}", ""]
    for session_key, label in (("session1", "Session 1 (learn)"),
                               ("session2", "Session 2 (recall)")):
        sess = result["sessions"][session_key]
        lines.append(f"## {label} — 5-rule checklist")
        for check in sess["checklist"]["checks"]:
            status = "PASS" if check["passed"] else "FAIL"
            lines.append(f"- {check['name']}: {status} — {check['detail']}")
        lines.append("")
    lines.append("## 4. Tokens")
    for session_key, label in (("session1", "Session 1 (learn)"),
                               ("session2", "Session 2 (recall)")):
        tok = result["sessions"][session_key]["tokens"]
        est = " (estimated)" if tok["user_supplied_tokens_estimated"] else ""
        lines.append(
            f"- {label}: user-supplied prompt tokens = "
            f"{tok['user_supplied_tokens']}{est}; "
            f"total LLM tokens = {tok['total_llm_tokens']}")
    lines += ["",
              "Note: the LLM provider inflates prompt-token counts "
              "server-side (a tiny message was measured at ~630 prompt "
              "tokens). Both sessions use the same endpoint, so the "
              "comparison between them is apples-to-apples.",
              "",
              "## Session reports",
              f"- Session 1 CLI exit code: "
              f"{result['sessions']['session1']['cli_exit_code']}",
              f"- Session 2 CLI exit code: "
              f"{result['sessions']['session2']['cli_exit_code']}",
              ""]
    (VERIFY_DIR / "verification-report.md").write_text(
        "\n".join(lines), encoding="utf-8")


def main() -> int:
    # Preflight: the agent loop and the checklist both run pytest with
    # this interpreter. Fail fast with a clear message instead of
    # spending Meko/LLM calls on sessions that cannot test their code.
    pytest_check = subprocess.run(
        [sys.executable, "-m", "pytest", "--version"],
        capture_output=True, text=True, timeout=60,
    )
    if pytest_check.returncode != 0:
        print("ERROR: pytest is not installed for this Python "
              f"({sys.executable}). Install it first, e.g.: "
              f"{sys.executable} -m pip install pytest", file=sys.stderr)
        return 2

    standards_text = load_standards_text()
    tmp = Path(tempfile.mkdtemp(prefix="onememory-verify-"))
    session_dirs = {}
    sessions = {}
    learn_artifact_hash = None
    for mode in ("learn", "recall"):
        workdir = tmp / f"session-{mode}"
        report_path = tmp / f"report-{mode}.json"
        sessions[mode] = run_session(mode, workdir, report_path,
                                     learn_artifact_hash)
        session_dirs[mode] = str(workdir)
        if mode == "learn":
            report = sessions["learn"].get("report") or {}
            artifact = report.get("artifact") or {}
            learn_artifact_hash = artifact.get("content_hash")

    recall_check = check_recall(sessions["learn"], sessions["recall"])
    checklist1 = run_checklist(Path(session_dirs["learn"]))
    checklist2 = run_checklist(Path(session_dirs["recall"]))
    tokens1 = token_summary("learn", sessions["learn"], standards_text)
    tokens2 = token_summary("recall", sessions["recall"], standards_text)

    # Check 4: session 2 was given no rules, so its user-supplied prompt
    # tokens must be 0; session 1's must be the rules text (> 0).
    token_check = {
        "name": "tokens",
        "passed": tokens1["user_supplied_tokens"] > 0
        and tokens2["user_supplied_tokens"] == 0
        and tokens1["total_llm_tokens"] is not None
        and tokens2["total_llm_tokens"] is not None,
        "detail": {"session1_user_supplied": tokens1["user_supplied_tokens"],
                   "session2_user_supplied": tokens2["user_supplied_tokens"],
                   "session1_total_llm": tokens1["total_llm_tokens"],
                   "session2_total_llm": tokens2["total_llm_tokens"]},
    }

    overall = (recall_check["passed"] and checklist1["all_passed"]
               and checklist2["all_passed"] and token_check["passed"]
               and sessions["learn"].get("report") is not None
               and sessions["recall"].get("report") is not None)

    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "datapack": DATAPACK,
        "passed": overall,
        "checks": {"recall": recall_check, "tokens": token_check},
        "sessions": {
            "session1": {
                "mode": "learn",
                "project_copy": session_dirs["learn"],
                "cli_exit_code": sessions["learn"]["cli_exit_code"],
                "report_error": sessions["learn"].get("report_error"),
                "checklist": checklist1,
                "tokens": tokens1,
            },
            "session2": {
                "mode": "recall",
                "project_copy": session_dirs["recall"],
                "cli_exit_code": sessions["recall"]["cli_exit_code"],
                "report_error": sessions["recall"].get("report_error"),
                "checklist": checklist2,
                "tokens": tokens2,
            },
        },
    }
    write_reports(result)
    print(f"Overall: {'PASS' if overall else 'FAIL'}")
    print(f"Recall hit: {recall_check['passed']}")
    print(f"Session 1 checklist: {checklist1['passed_count']}/"
          f"{checklist1['total_count']}")
    print(f"Session 2 checklist: {checklist2['passed_count']}/"
          f"{checklist2['total_count']}")
    print(f"Tokens: session 1 user-supplied="
          f"{tokens1['user_supplied_tokens']}, session 2 user-supplied="
          f"{tokens2['user_supplied_tokens']}")
    print(f"Reports: {VERIFY_DIR / 'verification-report.json'}")
    return 0 if overall else 1


if __name__ == "__main__":
    raise SystemExit(main())
