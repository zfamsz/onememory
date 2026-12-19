"""Deterministic offline demo of the OneMemory idea. No keys, no network.

This is a local simulation, NOT live Meko and NOT an LLM run. It exists so
anyone can check the core claim in under a minute: a standard learned in
session 1 is recalled in session 2 without being re-taught, and a stale
conflicting memory cannot overwrite a newer version of a rule.

Run it with either of:

    python3 -m onememory.offline_demo
    python3 -m onememory.cli offline-demo

Exit code is 0 only when every check passes.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# The same 5-rule project standard the live demo uses (demo/standards.md).
STANDARD = [
    ("errors", "raise ValueError with a message starting 'cart: '"),
    ("money", "amounts are integer cents only, never float"),
    ("tests", "every new behavior gets a test in tests/"),
    ("logging", "no print() in library code; use logging"),
    ("size", "functions stay under 20 lines"),
]


@dataclass
class Memory:
    key: str
    text: str
    version: int
    source: str


@dataclass
class MemoryStore:
    """Versioned key/value memory with explicit conflict handling.

    A write wins only when its version is strictly newer than the stored
    one. A stale or equal-version conflicting write is rejected and the
    attempt is kept in ``rejected`` so the conflict stays auditable.
    Superseded versions stay in ``history`` instead of being erased.
    """

    current: dict = field(default_factory=dict)
    history: list = field(default_factory=list)
    rejected: list = field(default_factory=list)

    def write(self, key, text, version, source):
        existing = self.current.get(key)
        if existing is not None and version <= existing.version:
            self.rejected.append(
                {"key": key, "text": text, "version": version,
                 "source": source, "kept_version": existing.version})
            return False
        if existing is not None:
            self.history.append(existing)
        self.current[key] = Memory(key, text, version, source)
        return True

    def recall(self, key):
        memory = self.current.get(key)
        return memory.text if memory else None


def apply_discount(total_cents, code):
    """The demo task, implemented the way the recalled standard demands."""
    if not isinstance(total_cents, int) or isinstance(total_cents, bool):
        raise ValueError("cart: total_cents must be integer cents")
    rates = {"SAVE10": 10, "SAVE20": 20}
    if code not in rates:
        raise ValueError(f"cart: unknown discount code: {code!r}")
    return total_cents - (total_cents * rates[code] + 50) // 100


def run_offline_demo():
    """Run learn -> recall -> conflict and return a JSON-able report."""
    store = MemoryStore()
    checks = []

    def check(name, passed, detail):
        checks.append({"name": name, "passed": bool(passed),
                       "detail": detail})

    # Session 1 (learn): a developer teaches the 5 rules once.
    for key, text in STANDARD:
        store.write(key, text, version=1, source="session-1-learn")
    check("learn_stores_5_rules", len(store.current) == 5,
          f"{len(store.current)} rules stored")

    # Session 2 (recall): no rules in the prompt; recall from memory only.
    recalled = {key: store.recall(key) for key, _ in STANDARD}
    check("recall_all_5_rules",
          all(recalled[key] == text for key, text in STANDARD),
          "5/5 rules recalled without re-teaching")

    # The recalled money+errors rules, applied to the demo task.
    check("discount_integer_cents", apply_discount(1000, "SAVE10") == 900,
          "SAVE10 on 1000 cents -> 900 cents (int, no float)")
    try:
        apply_discount(1000, "NOPE")
        check("unknown_code_rejected", False, "no error raised")
    except ValueError as exc:
        check("unknown_code_rejected", str(exc).startswith("cart: "),
              str(exc))

    # Conflict: a newer money rule supersedes v1; history keeps v1.
    store.write("money", "amounts are integer cents only, never float; "
                "round half up", version=2, source="session-3-update")
    check("newer_version_wins", "round half up" in store.recall("money"),
          "money rule is now v2")
    check("history_keeps_superseded",
          any(m.key == "money" and m.version == 1 for m in store.history),
          "v1 kept in history, not erased")

    # A stale agent tries to write the old rule back at v1: rejected.
    accepted = store.write("money", "floats are fine for money",
                           version=1, source="stale-agent")
    check("stale_conflict_rejected",
          accepted is False and "integer cents" in store.recall("money"),
          "stale v1 write rejected, v2 kept")
    check("rejection_is_auditable", len(store.rejected) == 1,
          "rejected write recorded with its source")

    return {
        "demo": "offline-deterministic",
        "live_meko": False,
        "llm_calls": 0,
        "network_calls": 0,
        "passed": all(c["passed"] for c in checks),
        "checks": checks,
    }


def main():
    logging.basicConfig(level=logging.WARNING)
    report = run_offline_demo()
    for item in report["checks"]:
        mark = "PASS" if item["passed"] else "FAIL"
        print(f"{mark} {item['name']}: {item['detail']}")
    print(json.dumps({k: report[k] for k in
                      ("demo", "live_meko", "llm_calls", "passed")}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
