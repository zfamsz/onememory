# Meko usage in OneMemory

Meko is 30% of the ContextCon score ("Use of Meko"), so OneMemory uses
it as its real memory layer — not as a wrapper around a prompt. Every
session reads from and writes to the same shared datapack
(`contextcon-coding-agent`, `7b383175-4aa8-4678-886e-56dd18b006bc`),
so what one session learns, the next one can recall.

## Tools used

| Meko tool | When it is called | Why |
|---|---|---|
| `datapack_list` | Once at startup, every session | Sanity check that the shared datapack is reachable before doing any work. |
| `conversation_create` | At the start of every session | Opens a traceable session (`agent_id: "onememory"`, title `OneMemory session <mode> <timestamp>`) that all later messages, decisions and token observations attach to. |
| `context_search` | Recall step, every session, with the task text | The core recall call: finds the stored project standard and relevant past decisions for this task. Session 2's recall hit is what the verification harness checks. |
| `memory_search` | Recall step, every session, as a targeted second query | A narrower search that complements `context_search` — catches memories the broad context query ranks lower. |
| `memory_add` | Record step, every session | Stores decisions made (metadata `type=decision`) and, in learn mode, the 5-rule standard itself as a new English memory. This is the write side of shared memory. |
| `conversation_add_message` | Record step, every session | Appends the task (input) and a short outcome summary (output) to the session conversation, so the session is replayable from Meko alone. |
| `artifact_put` | Record step, every session | Stores the decision log JSON (`decisions-<mode>-<ts>.json`, base64) as a durable artifact — the structured record another session can fetch by content hash. |
| `knowledgebase_upload_document` | Record step; `demo/standards.md` in learn mode, the decision log in both modes | Puts the standard and the decision log into the knowledge base as searchable documents, so recall works through document search too, not only through memory search. The tool returns an S3 presigned POST form (`{url, fields, key}`); the agent POSTs the fields + file bytes to it. |
| `track_token_usage` | Once per LLM call, every session | Records one observation per LLM call (name `"LLM Response"`, input/output tokens from the provider usage block) against the session conversation — token spend is visible in Meko, not just in the local report. |
| `memory_get_all` | At the end of every session | Audit line in the report: a final listing of the memories in the datapack, confirming what the session left behind. |
| `artifact_get` | Recall step, recall mode only | Fetches the learn session's decision log by content hash — proves cross-session artifact sharing, not just memory search. |
| `knowledgebase_search` | Recall step, recall mode only | Searches the knowledge base for the standard document — a second, independent recall path for the same standard. |

## What this maps to in the judging

| Judging aspect (30% "Use of Meko") | How OneMemory covers it |
|---|---|
| Conversations | `conversation_create` + `conversation_add_message` every session; each session is a traceable conversation in the shared datapack. |
| Memory | `memory_add` (standard + decisions), `memory_search`, `context_search`, `memory_get_all` — the standard is stored as memory and recalled as memory. |
| Knowledge | `knowledgebase_upload_document` + `knowledgebase_search` — the standard and decision logs are searchable documents. |
| Artifacts | `artifact_put` + `artifact_get` — decision logs are stored as artifacts and fetched across sessions by content hash. |
| Decision tracing | Decisions are recorded as memories (`type=decision`), in the conversation, and in the decision-log artifact — three linked traces of the same decisions. |
| Token tracking | `track_token_usage` per LLM call, plus per-call and total token counts in the session report. |

## Call conventions

- `agent_id: "onememory"` is used **only** for `conversation_create` /
  `conversation_add_message` (the two calls that require it to match).
  Memory, context and knowledge calls **omit** `agent_id` — the stored
  standard memory has no agent id (server default `meko_agent`), which
  is what makes it recallable by any later session.
- No new datapack is created: the shared `contextcon-coding-agent`
  datapack is reused (FREE quota: 10 datapacks total, 2 used).
- If the knowledge-base upload step fails, the agent logs a warning and
  continues — memory + artifacts are the core, the knowledge base is a
  second recall path, not a hard dependency.
