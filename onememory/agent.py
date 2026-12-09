"""OneMemory agent loop: recall -> plan -> act -> record -> report.

Session flow (see DESIGN.md):

1. Start a Meko conversation (``agent_id`` ``onememory``) in the project
   datapack, then run ``datapack_list`` as a sanity check (it needs a
   conversation id).
2. Recall the project standard from Meko with ``context_search`` (task
   text) plus ``memory_search`` (targeted second query). In learn mode the
   5 rules are also given in the prompt (a developer teaching the agent);
   in recall mode they are NOT -- the agent must retrieve them.
3. Plan + act: the LLM returns file edits as JSON; the agent applies them
   with :mod:`onememory.tools`, runs pytest, and on failure does one retry
   round with the test output.
4. Record every session in Meko: decisions via ``memory_add``, the task +
   outcome via ``conversation_add_message``, a decision log via
   ``artifact_put`` and ``knowledgebase_upload_document``, one
   ``track_token_usage`` observation per LLM call, and a final
   ``memory_get_all`` audit. Recall mode additionally fetches the learn
   session's decision-log artifact by content hash (when its hash is
   supplied) and searches the knowledge base for the standard document.
5. Report a JSON summary (also returned by :func:`run_session`).
"""

from __future__ import annotations

import json
import math
import re
import time
from datetime import datetime, timezone

from .llm import LlmError
from .meko import MekoError, extract_memories_list, normalize_search_results
from .selfcheck import check_project
from .tools import ProjectTools, ToolError

AGENT_ID = "onememory"

# The project standard: the 5 rules, exact text (DESIGN.md). In learn mode
# these are given to the agent in its prompt; in recall mode they must be
# retrieved from Meko.
PROJECT_STANDARD = (
    "Project standard:\n"
    "1. Errors: every new public function validates its inputs and raises "
    "ValueError with a message starting 'cart: '.\n"
    "2. Money: amounts are integer cents only, never float.\n"
    "3. Tests: every new behavior gets a test in tests/.\n"
    "4. Logging: no print() in library code; use logging.\n"
    "5. Size: functions stay under 20 lines; split helpers when longer."
)

BASE_INSTRUCTIONS = """You are OneMemory, a coding agent working in a Python project.
You receive the task, the current project files, and any project standard
recalled from shared memory. Implement the task by returning complete new
contents for every file you create or change.

Reply with JSON only, no other text, in exactly this shape:
{
  "files": [{"path": "relative/path.py", "content": "<complete file contents>"}],
  "decisions": ["one short sentence per decision you made"],
  "summary": "one short paragraph describing what you did"
}
Rules for the reply:
- "path" is relative to the project root.
- "content" is the COMPLETE file, not a diff.
"""

def _rank_recalled(recalled):
    """Rank recalled memories for the prompt.

    Dedupe by text (keep the highest score), then split out the project
    standard (stored text starting with "Project standard") from the
    other decision memories. The standard goes first and separately
    labeled; the other memories are capped at the 5 highest-scored, so
    the standard is not buried under a long list of past decisions.
    The full recalled list is still recorded in the session report.
    """
    by_text = {}
    for entry in recalled:
        text = entry.get("text") or ""
        prev = by_text.get(text)
        if prev is None or (entry.get("score") or 0) > (prev.get("score") or 0):
            by_text[text] = entry
    unique = list(by_text.values())
    standard = [e for e in unique if "Project standard" in (e.get("text") or "")]
    others = [e for e in unique if e not in standard]
    others.sort(key=lambda e: (e.get("score") or 0), reverse=True)
    return standard, others[:5]


def _format_memory(entry):
    return f"- (memory {entry['id']}, score {entry['score']}): {entry['text']}"


RECALL_QUERY = "project standard rules for new code in this project"


def estimate_tokens(text):
    """Rough token estimate for user-supplied text (~4 chars per token).

    Used only for the user-supplied prompt-token count in the report
    (learn mode = the rules text; recall mode = 0). Provider-reported
    usage is used everywhere else.
    """
    if not text:
        return 0
    return int(math.ceil(len(text) / 4))


def _timestamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _strip_fences(text):
    match = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return text.strip()


def _parse_llm_json(content):
    try:
        return json.loads(_strip_fences(content))
    except json.JSONDecodeError as error:
        raise LlmError(f"LLM reply is not valid JSON: {error}") from error


def _read_project_snapshot(tools):
    """Small text snapshot of the project files for the LLM prompt."""
    snapshot = []
    for rel in tools.list_files():
        if rel.endswith((".py", ".md", ".txt", ".toml", ".cfg")):
            try:
                content = tools.read_file(rel)
            except ToolError:
                continue
            if len(content) > 12000:
                content = content[:12000] + "\n... [truncated]"
            snapshot.append(f"--- {rel} ---\n{content}")
    return "\n\n".join(snapshot) if snapshot else "(empty project)"


def run_session(task, project_dir, mode, meko, llm, *,
                standards_text=PROJECT_STANDARD,
                standards_path=None,
                learn_artifact_hash=None,
                title_prefix="OneMemory session",
                timestamp=None):
    """Run one agent session and return its JSON report dict.

    ``mode`` is ``"learn"`` or ``"recall"``. ``meko`` is a
    :class:`onememory.meko.MekoClient`, ``llm`` an
    :class:`onememory.llm.ChatClient`. ``standards_path`` (when given)
    is uploaded to the knowledge base in learn mode; ``standards_text``
    is stored as a memory in learn mode and put in the prompt only in
    learn mode.
    """
    if mode not in ("learn", "recall"):
        raise ValueError(f"mode must be 'learn' or 'recall', got {mode!r}")
    timestamp = timestamp or _timestamp()
    tools = ProjectTools(project_dir)
    report = {
        "mode": mode,
        "timestamp": timestamp,
        "conversation_id": None,
        "memories_recalled": [],
        "decisions_recorded": [],
        "memory_ids_stored": [],
        "llm_calls": [],
        "token_totals": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        # The provider inflates prompt-token counts server-side (~630 tokens
        # for a tiny message, verified 9 Dec 2026). Both sessions use the
        # same endpoint, so cross-session comparisons are apples-to-apples.
        "user_supplied_tokens": estimate_tokens(standards_text) if mode == "learn" else 0,
        "user_supplied_tokens_note": "estimated (~4 chars/token) for the rules text in learn mode; 0 in recall mode",
        "tests": {"returncode": None, "passed": False, "stdout": "", "stderr": ""},
        "files_changed": [],
        "artifact": {},
        "knowledgebase_uploads": [],
        "memory_audit_total": None,
        "warnings": [],
        "errors": [],
    }

    def warn(message):
        report["warnings"].append(message)

    def track_llm_call(content, usage, label):
        call = {"label": label, "model": llm.model, "usage": usage}
        report["llm_calls"].append(call)
        for key in report["token_totals"]:
            report["token_totals"][key] += usage.get(key, 0)
        try:
            meko.track_token_usage(
                report["conversation_id"], "LLM Response",
                usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0),
                model=llm.model,
            )
        except MekoError as error:
            warn(f"track_token_usage failed for {label}: {error}")
        return content

    # -- 1. Start -------------------------------------------------------
    # datapack_list needs a conversation_id, so the conversation is
    # created first and the list call doubles as a sanity check.
    conversation_id = meko.conversation_create(
        f"{title_prefix} {mode} {timestamp}", agent_id=AGENT_ID
    )
    report["conversation_id"] = conversation_id
    try:
        meko.datapack_list(conversation_id=conversation_id)
    except MekoError as error:
        warn(f"datapack_list sanity check failed: {error}")

    # -- 2. Recall ------------------------------------------------------
    recalled = []
    try:
        raw = meko.context_search(task, conversation_id)
        recalled.extend(normalize_search_results(raw, source="context_search"))
    except MekoError as error:
        warn(f"context_search failed: {error}")
    try:
        raw = meko.memory_search(RECALL_QUERY, conversation_id)
        recalled.extend(normalize_search_results(raw, source="memory_search"))
    except MekoError as error:
        warn(f"memory_search failed: {error}")
    seen = set()
    for entry in recalled:
        if entry["id"] not in seen:
            seen.add(entry["id"])
            report["memories_recalled"].append(entry)

    # -- 3. Plan + act --------------------------------------------------
    system_prompt = BASE_INSTRUCTIONS
    if report["memories_recalled"]:
        standard, others = _rank_recalled(report["memories_recalled"])
        blocks = []
        if standard:
            blocks.append(
                "Project standard recalled from shared memory:\n"
                + "\n\n".join(_format_memory(m) for m in standard)
            )
        if others:
            blocks.append(
                "Other relevant memories from shared memory:\n"
                + "\n\n".join(_format_memory(m) for m in others)
            )
        system_prompt += "\n\n" + "\n\n".join(blocks)
    if mode == "learn":
        system_prompt += "\n\n" + standards_text

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": (
            f"Task: {task}\n\nCurrent project files:\n{_read_project_snapshot(tools)}"
        )},
    ]
    reply = None
    # The provider occasionally returns a response with no message content
    # (transient); retry the plan call once before giving up.
    for attempt in range(2):
        try:
            content, usage = llm.chat(messages, max_tokens=4096)
            track_llm_call(content, usage, "plan" if attempt == 0 else "plan-retry")
            reply = _parse_llm_json(content)
            break
        except (LlmError, MekoError) as error:
            if attempt == 0:
                report["llm_retries"] = report.get("llm_retries", 0) + 1
                warn(f"plan LLM call failed (retrying once): {error}")
                continue
            report["errors"].append(f"plan LLM call failed: {error}")

    def apply_reply(reply_dict):
        changed = []
        for item in reply_dict.get("files") or []:
            path = item.get("path")
            file_content = item.get("content")
            if not isinstance(path, str) or not isinstance(file_content, str):
                raise ToolError(f"bad file edit entry: {item!r}")
            tools.write_file(path, file_content)
            changed.append(path)
        return changed

    if reply is not None:
        try:
            report["files_changed"].extend(apply_reply(reply))
        except ToolError as error:
            report["errors"].append(f"applying LLM edits failed: {error}")
        report["tests"] = tools.run_pytest()
        if not report["tests"]["passed"]:
            # One retry round with the test output.
            messages.append({"role": "assistant", "content": json.dumps(reply)})
            messages.append({"role": "user", "content": (
                "The tests failed. Fix the code and return the full JSON reply again.\n\n"
                f"pytest stdout:\n{report['tests']['stdout']}\n"
                f"pytest stderr:\n{report['tests']['stderr']}"
            )})
            try:
                content, usage = llm.chat(messages, max_tokens=4096)
                track_llm_call(content, usage, "retry")
                retry_reply = _parse_llm_json(content)
                report["files_changed"].extend(apply_reply(retry_reply))
                reply = retry_reply
                report["tests"] = tools.run_pytest()
            except (LlmError, ToolError) as error:
                report["errors"].append(f"retry round failed: {error}")

    # -- 3b. Self-check -------------------------------------------------
    # The agent verifies its own output against the project standard
    # (rules 2-5; rule 1 is checked live by the harness). On violation
    # it gets one fix-up round with the violations listed.
    violations = check_project(project_dir, report["files_changed"])
    report["selfcheck"] = {
        "violations_before_fixup": violations,
        "fixup_attempted": False,
        "violations_after_fixup": violations,
    }
    if violations and reply is not None:
        report["selfcheck"]["fixup_attempted"] = True
        messages.append({"role": "assistant", "content": json.dumps(reply)})
        messages.append({"role": "user", "content": (
            "Your changes violate the project standard. Fix ONLY these "
            "violations and return the full JSON reply again:\n\n"
            + "\n".join(f"- {v}" for v in violations)
        )})
        try:
            content, usage = llm.chat(messages, max_tokens=4096)
            track_llm_call(content, usage, "selfcheck-fixup")
            fixup_reply = _parse_llm_json(content)
            report["files_changed"].extend(apply_reply(fixup_reply))
            reply = fixup_reply
            report["tests"] = tools.run_pytest()
        except (LlmError, ToolError) as error:
            report["errors"].append(f"self-check fix-up failed: {error}")
        report["selfcheck"]["violations_after_fixup"] = check_project(
            project_dir, report["files_changed"]
        )

    decisions = []
    if isinstance(reply, dict):
        decisions.extend(d for d in (reply.get("decisions") or []) if isinstance(d, str))
    if report["memories_recalled"]:
        decisions.append(
            f"Followed the project standard recalled from Meko "
            f"({len(report['memories_recalled'])} memor{'y' if len(report['memories_recalled']) == 1 else 'ies'})."
        )
    summary = ""
    if isinstance(reply, dict) and isinstance(reply.get("summary"), str):
        summary = reply["summary"]
    if not summary:
        summary = (
            f"{mode} session: changed {len(report['files_changed'])} file(s); "
            f"pytest {'passed' if report['tests']['passed'] else 'failed'}."
        )

    # -- 4. Record ------------------------------------------------------
    for decision in decisions:
        try:
            memory_id = meko.memory_add(
                decision, conversation_id,
                metadata={"type": "decision", "mode": mode},
            )
            report["decisions_recorded"].append(decision)
            if memory_id:
                report["memory_ids_stored"].append(memory_id)
        except MekoError as error:
            warn(f"memory_add (decision) failed: {error}")
    if mode == "learn":
        try:
            memory_id = meko.memory_add(
                standards_text, conversation_id,
                metadata={"type": "project-standard", "mode": "learn"},
            )
            if memory_id:
                report["memory_ids_stored"].append(memory_id)
        except MekoError as error:
            warn(f"memory_add (standard) failed: {error}")

    try:
        meko.conversation_add_message(
            conversation_id, task, summary, agent_id=AGENT_ID,
            reasoning="; ".join(decisions) if decisions else None,
        )
    except MekoError as error:
        warn(f"conversation_add_message failed: {error}")

    decision_log = {
        "mode": mode,
        "timestamp": timestamp,
        "conversation_id": conversation_id,
        "task": task,
        "decisions": decisions,
        "files_changed": report["files_changed"],
        "tests_passed": report["tests"]["passed"],
        "memories_recalled": report["memories_recalled"],
    }
    log_bytes = json.dumps(decision_log, indent=2, ensure_ascii=False).encode("utf-8")
    log_name = f"decisions-{mode}-{timestamp}.json"
    try:
        put = meko.artifact_put(log_name, log_bytes, "application/json", conversation_id)
        report["artifact"] = {"filename": log_name, "content_hash": put.get("content_hash")}
        if not put.get("content_hash"):
            warn(f"artifact_put returned no content_hash: {put.get('raw')!r}")
    except MekoError as error:
        warn(f"artifact_put failed: {error}")

    # Knowledge base: the standard document in learn mode, the decision
    # log in both modes. A failed upload step is a warning, not fatal.
    if mode == "learn" and standards_path:
        try:
            with open(standards_path, "rb") as handle:
                standards_bytes = handle.read()
            outcome = meko.knowledgebase_upload_document(
                "standards.md", standards_bytes, conversation_id
            )
            outcome["filename"] = "standards.md"
            report["knowledgebase_uploads"].append(outcome)
            if outcome.get("warning"):
                warn(f"standards.md KB upload: {outcome['warning']}")
        except (OSError, MekoError) as error:
            warn(f"standards.md KB upload failed: {error}")
    try:
        outcome = meko.knowledgebase_upload_document(log_name, log_bytes, conversation_id)
        outcome["filename"] = log_name
        report["knowledgebase_uploads"].append(outcome)
        if outcome.get("warning"):
            warn(f"decision-log KB upload: {outcome['warning']}")
    except MekoError as error:
        warn(f"decision-log KB upload failed: {error}")

    if mode == "recall":
        if learn_artifact_hash:
            try:
                fetched = meko.artifact_get(learn_artifact_hash, conversation_id)
                report["artifact"]["learn_log_fetched"] = True
                report["artifact"]["learn_log"] = fetched
            except MekoError as error:
                warn(f"artifact_get (learn log) failed: {error}")
        try:
            raw = meko.knowledgebase_search("project standard rules", conversation_id)
            report["knowledgebase_search"] = raw
        except MekoError as error:
            warn(f"knowledgebase_search failed: {error}")

    try:
        raw_all, total = extract_memories_list(meko.memory_get_all(conversation_id))
        report["memory_audit_total"] = total
        report["memory_audit_sample"] = [
            (m.get("id") or m.get("memory_id")) for m in raw_all[:5]
            if isinstance(m, dict)
        ]
    except MekoError as error:
        warn(f"memory_get_all audit failed: {error}")

    return report
