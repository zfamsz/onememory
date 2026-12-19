# OneMemory

**One Memory, Every Coding Agent** — a coding agent whose shared memory
lives in [Meko](https://mekodata.ai). A new agent session recalls the
project standard from Meko and follows it without being told.

Built for ContextCon, theme 01: *"One Memory, Every Coding Agent"*.

## Fastest demo — offline, no keys, under a minute

```bash
python3 -m onememory.offline_demo
python3 -m unittest discover -s tests -v
```

A deterministic local simulation: session 1 learns the 5-rule standard,
session 2 recalls it without being re-taught, a newer rule version
supersedes the old one, and a stale conflicting write is rejected and
recorded. **This is not live Meko and makes no LLM or network calls** —
it proves the memory mechanics. The live proof is below.

## Judge paths

- **1 minute:** run the offline demo above; open `index.html` for the
  one-story landing page with the measured evidence.
- **5 minutes:** read [JUDGES.md](JUDGES.md) and
  `verify/verification-report.md` (recall TRUE, 19/19 memories matched,
  checklist 6/6 in both sessions, user prompt tokens 128 → 0).
- **15 minutes:** read [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and
  [docs/MEKO_USAGE.md](docs/MEKO_USAGE.md), then run the live demo with
  your own Meko + LLM keys (`bash scripts/run_demo.sh`,
  `python3 verify/verify.py`).

## The idea

Coding agents forget. Every new session starts from zero: the project
conventions, the decisions, the hard-learned rules — all of it has to be
re-explained in the prompt, eating tokens and still getting lost.

OneMemory flips that. The agent stores what it learns in Meko — a shared
datapack of conversations, memories, knowledge, artifacts, decision
traces and token usage. The next session, possibly a different agent on
a different machine, recalls the project standard from Meko and applies
it on its own. The prompt stays small; the memory does the work.

## The demo: two sessions, one standard

The demo project is a tiny shopping cart (`demo/shopcart/`): a `total()`
function exists, but there is no discount support yet. Both sessions get
the exact same task:

> In shopcart/cart.py, add an apply_discount(total_cents, code) function:
> code SAVE10 gives 10% off, code SAVE20 gives 20% off, unknown codes are
> rejected; then wire it into total() via an optional discount_code
> parameter. Follow the project standard.

The project standard is 5 rules (`demo/standards.md`): validate inputs
with `ValueError("cart: ...")`, integer cents only, a test for every new
behaviour, no `print()` in library code, functions under 20 lines.

| | Session 1 — learn | Session 2 — recall |
|---|---|---|
| Project copy | fresh copy of `demo/` | fresh copy of `demo/` (no session-1 code) |
| Rules in the prompt | yes — a developer teaches the agent | **no** |
| Stores in Meko | the 5-rule standard + decisions | its own decisions |
| Must prove | it can learn and store the standard | it can recall the standard from Meko and follow it |

Session 2 proves the point: the agent was never told the rules, yet its
code passes the same 5-rule checklist — because it recalled them from
Meko. See [docs/DEMO.md](docs/DEMO.md).

## Quickstart

Requirements: Python 3.10+, no pip dependencies (standard library only).
The Python that runs the agent also needs `pytest` installed, because the
agent runs the demo project's tests (e.g. `python3 -m venv .venv &&
.venv/bin/pip install pytest`).

You need two things:

1. **A Meko API key** — set `MEKO_API_KEY` for direct HTTP mode, or point
   `MEKO_HELPER` at a Meko MCP client helper (subprocess mode). Never put
   a key in code, arguments or logs.
2. **An OpenAI-compatible LLM key** — set `LLM_BASE_URL`, `LLM_API_KEY`
   and `LLM_MODEL` for direct HTTP mode, or set `LLM_COMMAND` to a
   command implementing the stdin/stdout JSON protocol (see
   `scripts/llm_via_seek.py`), e.g.:

```bash
export MEKO_HELPER=/path/to/meko/client.py
export LLM_COMMAND="python3 scripts/llm_via_seek.py"
```

## Run the demo

```bash
bash scripts/run_demo.sh            # runs learn + recall, writes demo-output/
python3 verify/verify.py            # full end-to-end check, writes reports
```

`verify/verify.py` runs both sessions on fresh temp copies, then checks:
recall hit in session 2, the 5-rule checklist on both sessions' code
(including actually running the new code and `pytest`), and token counts.
It writes `verify/verification-report.json` and
`verify/verification-report.md`, and exits non-zero if any check fails.

## How the agent works

1. **Recall** — `context_search` the task text (+ `memory_search` as a
   targeted second query) in the shared Meko datapack.
2. **Plan** — the system prompt is base instructions + recalled memories
   only. In learn mode the 5 rules are in the prompt; in recall mode they
   are not.
3. **Act** — the LLM returns file edits as JSON tool calls; the agent
   applies them, runs `pytest`, and retries once on failure.
4. **Record** — decisions, the standard (learn mode), conversation
   messages, decision-log artifacts, knowledge-base documents and token
   usage are all stored back in Meko.
5. **Report** — a JSON report: mode, conversation id, memories recalled,
   decisions recorded, token counts, user-supplied tokens, test results.

Full details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
Every Meko tool used, and why: [docs/MEKO_USAGE.md](docs/MEKO_USAGE.md).

## Repo layout

```
onememory/
  README.md  JUDGES.md  LICENSE  .gitignore  pyproject.toml
  index.html  styles.css  app.js   # one-story landing page (static)
  assets/frames/        # captioned frames from the recorded demo video
  tests/                # offline tests, no keys (unittest)
  .github/workflows/ci.yml, .github/dependabot.yml
  onememory/            # the agent package
    meko.py             # Meko MCP client (direct HTTP + helper modes)
    llm.py              # OpenAI-compatible chat client (direct + LLM_COMMAND)
    tools.py            # file tools scoped to a project dir
    agent.py            # agent loop: recall -> plan -> act -> record -> report
    offline_demo.py     # deterministic offline demo, no keys/network
    cli.py              # python3 -m onememory.cli run ... | offline-demo
  demo/                 # the demo project (stays pristine; sessions use copies)
    shopcart/cart.py    # total() exists, no discount yet
    shopcart/__init__.py
    tests/test_cart.py  # tests for existing total() behaviour only
    standards.md        # the 5 project rules
    TASK.md             # the exact task text (same for both sessions)
  scripts/
    llm_via_seek.py     # LLM_COMMAND adapter (stdin JSON -> seek.py -> stdout JSON)
    run_demo.sh         # runs session 1 (learn) + session 2 (recall)
  verify/
    verify.py           # end-to-end harness, writes verification reports
  docs/
    ARCHITECTURE.md  DEMO.md  MEKO_USAGE.md
```

## Notes

- Meko FREE quotas apply (10 datapacks, 1,000 conversations, 10M
  Workbench tokens, 100 MB knowledge base). Verification runs use a
  handful of conversations and under 100 memory operations.
- The LLM provider inflates prompt-token counts server-side (a tiny
  message was measured at ~630 prompt tokens). Both sessions use the
  same endpoint, so comparisons between them are apples-to-apples.
- No secrets anywhere in this repo: no API keys, no tokens.

## License

MIT. Author: zfamsz.
