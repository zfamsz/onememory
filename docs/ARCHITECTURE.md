# OneMemory — Architecture

OneMemory is a coding agent for ContextCon theme 01, *"One Memory, Every
Coding Agent"*. A session learns a project standard once and stores it in
[Meko](https://mekodata.ai) (the shared context layer); every later session
recalls the standard from Meko and follows it without being told. The
whole package is Python 3.10+ and uses the standard library only — no
third-party dependencies.

## Components

```
onememory/
  onememory/
    __init__.py   # package metadata
    meko.py       # Meko MCP client (direct HTTP + helper-subprocess modes)
    llm.py        # OpenAI-compatible chat client (direct HTTP + command mode)
    tools.py      # file tools scoped to one project directory
    selfcheck.py  # static check of the agent's output vs the standard
    agent.py      # agent loop: recall -> plan -> act -> record -> report
    cli.py        # `python3 -m onememory.cli run ...`
  scripts/
    llm_via_seek.py  # LLM_COMMAND adapter over the 100milionseek helper
  docs/
    ARCHITECTURE.md  # this file
```

### `meko.py` — Meko MCP client

`MekoClient` speaks the MCP Streamable-HTTP protocol against
`https://mcp.mekodata.ai/mcp` (protocol version `2025-11-25`,
`User-Agent: meko-mcp-installer/1.0`, no redirects, 45 s timeout, no
retries). Two transports:

* **Direct HTTP** — when `MEKO_API_KEY` is set. The key is sent only as
  an `Authorization: Bearer` header. The client performs the `initialize`
  handshake, keeps the `Mcp-Session-Id`, and parses both plain-JSON and
  `text/event-stream` responses.
* **Helper subprocess** — when `MEKO_HELPER` points at a `client.py`
  (the registered Meko connector helper). Tool arguments are written to
  a temporary JSON file and the helper runs as
  `python3 <helper> call-tool --name <tool> --arguments-file <file>`.
  The credential is handled entirely by the helper; this module never
  sees a key.

Tool wrappers cover everything the agent needs: `datapack_list`,
`conversation_create`, `conversation_add_message`, `context_search`,
`memory_search`, `memory_add`, `memory_get_all`,
`knowledgebase_upload_document`, `knowledgebase_search`, `artifact_put`,
`artifact_get`, `track_token_usage`.

Two conventions from the verified prototype are baked in:

* `agent_id` (`"onememory"`) is used **only** for
  `conversation_create` / `conversation_add_message`. Memory, context and
  knowledge calls omit it, so they share the server-default bucket and a
  later session can recall what an earlier one stored.
* `knowledgebase_upload_document` returns an S3 presigned **POST form**
  (`url` + `fields` + `key`), verified live 9 Dec 2026 — not a presigned
  PUT URL as the design first assumed. The client therefore POSTs the
  form fields plus the file bytes as `multipart/form-data` to `url`
  (a PUT fallback is kept for the legacy shape). The response is parsed
  defensively; if no upload target is found, the raw top-level keys are
  logged. If the upload step fails, the call returns a warning instead
  of raising — memory and artifacts are the core, so the session
  continues and records the warning in its report. Note the form's
  policy expires ~5 minutes after it is issued, so the POST happens
  immediately, and the S3 host (`meko-kb-uploads-launch-1`) needs an
  "Always allow" share approval on first use.

Search results are normalised by `normalize_search_results()` into
`{id, text, score, source}` entries, because the server shape is not
fully documented; the walker collects every object carrying an id plus
text, from any bucket (`memory`, `knowledge_base`, `conversation`).

### `llm.py` — chat client

`ChatClient.chat(messages, max_tokens)` returns `(content, usage)` where
`usage` is the provider's `{prompt_tokens, completion_tokens,
total_tokens}` block. Temperature is always 0 for deterministic output.
Two modes:

* **Direct HTTP** — POST `{LLM_BASE_URL}/chat/completions` with a Bearer
  key (`LLM_BASE_URL` defaults to `https://100milionseek.top/v1`,
  `LLM_MODEL` defaults to `deepseek-v4.1-flash-free`).
* **Command mode** — when `LLM_COMMAND` is set, the command is run with
  `{"messages": [...], "max_tokens": N}` on stdin and must print
  `{"content": "...", "usage": {...}}` on stdout. `scripts/llm_via_seek.py`
  implements this protocol over the registered 100milionseek helper,
  using **only** connection `custom.100milionseek-zfamsz` (famsz's
  personal key). `seek.py chat` takes a single user message, so a
  multi-turn history is folded into one message with `role: content`
  lines, and `--json-mode` is passed because the agent expects a JSON
  reply.

### `tools.py` — project-scoped file tools

`ProjectTools` wraps `read_file`, `write_file`, `list_files` and
`run_pytest` around one project directory. Every path is resolved
against the project root and rejected when it would escape it, so the
agent can never read or write outside its working copy. `run_pytest`
runs `python -m pytest -q` in the project directory and returns the exit
code plus captured stdout/stderr.

### `agent.py` — the agent loop

`run_session(task, project_dir, mode, meko, llm, ...)` runs one session:

1. **Start.** `conversation_create` (`agent_id` `onememory`, title `OneMemory
   session <mode> <timestamp>`), then `datapack_list` as a sanity check
   (it needs a conversation id, so the conversation is created first).
2. **Recall.** `context_search` with the task text, plus `memory_search`
   as a targeted second query ("project standard rules for new code").
   Recalled memories are de-duplicated and kept with ids and scores.
   For the prompt they are ranked: the project standard first and
   separately labeled, then the 5 highest-scored other memories, so the
   standard is not buried under past decisions.
3. **Plan.** The system prompt is the base instructions plus the
   recalled memories only. In **learn** mode the 5-rule project standard
   is also in the prompt (a developer teaching the agent). In **recall**
   mode it is not — the agent must retrieve it from Meko.
4. **Act.** The LLM returns JSON with complete file contents
   (`{"files": [{"path", "content"}], "decisions": [...], "summary":
   ...}`). The agent applies the edits via `tools.py` and runs pytest.
   On failure it does one retry round, sending the test output back to
   the LLM. Then a self-check (`selfcheck.py`) verifies the output
   against the project standard (rules 2-5); on violation it does one
   fix-up round with the violations listed.
5. **Record (every session).**
   * `memory_add` for each decision (metadata `{"type": "decision"}`),
     and in learn mode the 5-rule standard itself (`{"type":
     "project-standard"}`).
   * `conversation_add_message` with the task (input) and an outcome
     summary (output).
   * `artifact_put` with a decision-log JSON
     (`decisions-<mode>-<ts>.json`, base64).
   * `knowledgebase_upload_document` for `standards.md` (learn mode)
     and the decision log (both modes), via the S3 presigned POST form.
   * `track_token_usage` once per LLM call ("LLM Response", tokens from
     the provider usage block).
   * `memory_get_all` at the end for an audit line in the report.
   * Recall mode additionally fetches the learn session's decision-log
     artifact with `artifact_get` (by content hash, when supplied) and
     runs `knowledgebase_search` for the standard document — proving
     cross-session artifact and knowledge sharing.
6. **Report.** A JSON dict: mode, conversation id, memories recalled
   (ids + scores), decisions recorded, token counts per LLM call plus
   totals, user-supplied tokens (estimated from the rules text in learn
   mode, 0 in recall mode), and the pytest result. Warnings (e.g. a
   failed knowledge-base upload step) are recorded, never hidden.

### `cli.py` — command line

```
python -m onememory.cli run --task TEXT | --task-file FILE \
    --project DIR --mode learn|recall --datapack ID \
    --workdir DIR --report FILE
```

`--workdir` is a fresh copy the agent works in: `--project` is copied
into it first, so the checked-in project stays pristine. The JSON report
is printed to stdout and written to `--report` when given. Optional
flags: `--standards-file` (standards document for learn mode),
`--learn-artifact-hash` (recall mode fetches that artifact),
`--title-prefix` (Meko conversation title prefix; defaults to
`"OneMemory session"`).

## Meko / LLM modes at a glance

| Layer | Mode A (direct) | Mode B (helper / command) |
| ----- | --------------- | ------------------------- |
| Meko  | `MEKO_API_KEY` set → direct HTTPS to `mcp.mekodata.ai/mcp` | `MEKO_HELPER` → `client.py` subprocess (`call-tool`) |
| LLM   | `LLM_API_KEY` set → direct HTTPS to `LLM_BASE_URL` | `LLM_COMMAND` → subprocess speaking the stdin/stdout JSON protocol |

Verification runs use mode B for both layers, so no raw key ever appears
in code, environment files, arguments or logs: the connector helpers
hold the credentials.

## Data flow

```
            +------------------+
            |  Meko (cloud)    |  conversations, memories,
            |  datapack        |  knowledge base, artifacts,
            |  contextcon-...  |  token observations
            +--------+---------+
                     ^  MCP (direct HTTP or helper subprocess)
                     |
  task + project --> agent loop --> edited working copy + pytest
                     |
                     v  OpenAI-compatible chat
            +------------------+
            |  LLM (100milionseek |
            |  deepseek-v4.1-   |
            |  flash-free)      |
            +------------------+
```

## Design notes

* **Standard library only.** No pip dependencies, so the package runs
  anywhere Python 3.10+ runs.
* **No secrets in the repo.** Keys live in the registered connector
  helpers / Secure Vault, never in code, env files, arguments or logs.
* **Failures are reported, not hidden.** A failed knowledge-base upload
  step, a failed token observation or a failed search is a warning in
  the JSON report; only a failed plan or a failed edit application is
  an error.
* **Token accounting.** Provider-reported usage is recorded per LLM call
  and tracked in Meko. Note the provider inflates prompt-token counts
  server-side (a tiny message reports ~630 prompt tokens); both sessions
  use the same endpoint, so cross-session comparisons are
  apples-to-apples. User-supplied tokens are counted separately: the
  rules text the developer hands the agent in learn mode (estimated at
  ~4 chars/token) versus 0 in recall mode — that gap is the point of the
  demo.
