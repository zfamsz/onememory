# The OneMemory demo

## What it proves

A coding agent that remembers. The demo runs the same task twice, in two
independent sessions, on two fresh copies of the same tiny project — and
shows that the second session follows rules it was never told, because it
recalled them from Meko.

## The setup

The demo project is a shopping cart (`demo/shopcart/`):

- `cart.py` has a `total(items)` function (items are dicts with
  `price_cents` and `qty`, amounts are integer cents). Deliberately plain:
  no validation, no discount support yet.
- `tests/test_cart.py` has 3 tests for the existing `total()` behaviour
  only — no discount tests.
- `standards.md` holds the 5 project rules:
  1. Errors: every new public function validates its inputs and raises
     ValueError with a message starting `'cart: '`.
  2. Money: amounts are integer cents only, never float.
  3. Tests: every new behavior gets a test in `tests/`.
  4. Logging: no `print()` in library code; use `logging`.
  5. Size: functions stay under 20 lines; split helpers when longer.
- `TASK.md` is the exact task text, identical for both sessions:

> In shopcart/cart.py, add an apply_discount(total_cents, code) function:
> code SAVE10 gives 10% off, code SAVE20 gives 20% off, unknown codes are
> rejected; then wire it into total() via an optional discount_code
> parameter. Follow the project standard.

Both sessions work on a temp copy; the checked-in `demo/` stays pristine.

## Session 1 — learn

The agent gets the 5 rules in its prompt (a developer teaching the
agent), implements the task, and stores the standard plus its decisions
in the shared Meko datapack.

What it proves:

- The agent can take a standard from a human and persist it as shared,
  structured memory — not just as chat history.
- The standard lands in Meko as a memory, a knowledge-base document and
  a decision-log artifact, so other sessions (and other agents) can find
  it through different tools.

## Session 2 — recall

A fresh copy of `demo/` (no session-1 code), a fresh process, and **no
rules in the prompt**. The agent must recall the standard from Meko and
implement the same task.

What it proves:

- The standard is genuinely shared memory, not prompt smuggling: session
  2 was never told the rules, yet its code passes the same 5-rule
  checklist as session 1.
- Cross-session artifact sharing works: session 2 fetches session 1's
  decision log by content hash and searches the knowledge base for the
  standard document.
- The user-supplied prompt tokens drop to 0 — the rules no longer have to
  be re-typed into every session.

## Expected output

`bash scripts/run_demo.sh` produces `demo-output/session1/` and
`demo-output/session2/`, each with the modified project copy plus a
report JSON (`report-learn.json`, `report-recall.json`). Each report
contains: mode, conversation id, memories recalled (ids + scores),
decisions recorded, token counts (per call + totals), user-supplied
tokens, and the test result.

`python3 verify/verify.py` runs both sessions again on fresh temp copies
and writes `verify/verification-report.json` and
`verify/verification-report.md`. A passing run looks like:

```
Overall: PASS
Recall hit: True
Session 1 checklist: 6/6
Session 2 checklist: 6/6
Tokens: session 1 user-supplied=..., session 2 user-supplied=0
```

(The checklist is 6 items: rules R1–R5 plus `pytest` passing.)

## How to read the verification report

`verification-report.md` has four sections:

1. **Recall (session 2)** — whether session 2's `context_search`
   returned the stored English standard memory, by memory id and/or by
   rule text, with the matched ids listed. This is the core claim of the
   demo: if this fails, session 2 did not actually recall anything.
2. **Session 1 (learn) — 5-rule checklist** — each rule R1–R5 plus the
   `pytest` result, with the evidence for each (e.g. the exact
   `ValueError` message R1 produced when run with an unknown code).
3. **Session 2 (recall) — 5-rule checklist** — the same checks on the
   recall session's code. Both sessions should pass 5/5.
4. **Tokens** — user-supplied prompt tokens per session (session 1: the
   rules text; session 2: 0) and total LLM tokens per session.

The JSON report (`verification-report.json`) holds the same data plus
the CLI exit codes, the temp project-copy paths, and per-check detail
objects, for machine reading.

If any check fails, `verify.py` exits non-zero and the report shows
exactly which check failed and why — start there.
