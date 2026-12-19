# OneMemory — judge guide

**Claim:** a coding agent session can learn a project standard once, store
it in shared memory (Meko), and a later fresh session recalls and follows
it without the rules being re-pasted into the prompt.

## 1 minute — offline, no keys

```bash
python3 -m onememory.offline_demo
```

Expected: 8 PASS lines and `"passed": true`. This is a deterministic
local simulation (learn → recall → versioned conflict rejected). It is
**not live Meko** and makes no LLM/network calls.

Or open `index.html` — the landing page tells the same story with the
measured numbers and captioned frames from the recorded demo.

## 5 minutes — the recorded live evidence

`verify/verification-report.md` (2026-12-09, overall PASS):

- Recall hit in session 2: **TRUE**, by memory id and by rule text.
- **19/19** recalled memories matched the recorded standard set.
- Checklist **6/6** in both sessions (5 rules + pytest; 15 and 17 tests).
- User-supplied prompt tokens: **128 (learn) → 0 (recall)**.
- Total LLM tokens 4,464 vs 4,907 on the same endpoint — recall moves
  the rules out of the user's prompt; it is not token-free overall.

## 15 minutes — architecture + live run

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — agent loop and modules.
- [docs/MEKO_USAGE.md](docs/MEKO_USAGE.md) — every Meko tool used and why.
- [docs/DEMO.md](docs/DEMO.md) — the two-session demo in detail.
- Live run (your own keys, environment only, never in code/args/logs):

```bash
bash scripts/run_demo.sh
python3 verify/verify.py
```

## Honest limits

- Live proof = one small task, two sessions, one agent. Cross-agent
  recall ("every coding agent") is the design goal, not yet measured.
- Versioned conflict handling exists in the offline demo; the live Meko
  path does not enforce it yet.
- A wrong or poisoned memory will be recalled faithfully; access
  control and secret filtering belong to the datapack owner.
- Meko free quotas apply to live runs.
