#!/usr/bin/env python3
"""LLM_COMMAND adapter: stdin prompt JSON -> seek.py chat -> stdout JSON.

Implements the protocol ``onememory.llm`` expects in command mode:

* stdin:  ``{"messages": [{"role": ..., "content": ...}, ...],
  "max_tokens": N}``
* stdout: ``{"content": "...", "usage": {"prompt_tokens": N,
  "completion_tokens": N, "total_tokens": N}}``

The call goes through the registered 100milionseek helper using ONLY
connection ``custom.100milionseek-zfamsz`` (famsz's personal key). It
never uses the seven group-share keys (those are for Crypton API sales
only). No key appears in this script, in arguments or in logs; the
credential is held by the registered connection and attached by the
helper.

``seek.py chat`` takes a single user message plus an optional system
message, so a multi-turn history is folded into one user message with
``role: content`` lines. ``--json-mode`` is passed because the agent
expects a JSON reply.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

CONNECTION = "custom.100milionseek-zfamsz"
DEFAULT_MODEL = "deepseek-v4.1-flash-free"


def _seek_path():
    override = os.environ.get("SEEK_HELPER")
    if override:
        return override
    workspace = Path(__file__).resolve().parents[3]
    return str(workspace / "custom-connectors" / "custom.100milionseek" / "bin" / "seek.py")


def main():
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError as error:
        print(f"error: invalid JSON on stdin: {error}", file=sys.stderr)
        return 1
    messages = payload.get("messages") or []
    max_tokens = payload.get("max_tokens") or 4096
    model = os.environ.get("LLM_MODEL") or DEFAULT_MODEL

    system_parts = []
    user_lines = []
    for message in messages:
        role = message.get("role", "user")
        content = message.get("content", "")
        if role == "system":
            system_parts.append(content)
        else:
            user_lines.append(f"{role}: {content}")
    user_message = "\n\n".join(user_lines) if user_lines else ""
    if not user_message.strip():
        print("error: no user message in payload", file=sys.stderr)
        return 1

    argv = [
        sys.executable, _seek_path(),
        "--connection", CONNECTION,
        "chat",
        "--message", user_message,
        "--model", model,
        "--temperature", "0",
        "--max-tokens", str(int(max_tokens)),
        "--json-mode",
    ]
    if system_parts:
        argv += ["--system", "\n\n".join(system_parts)]
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"error: seek.py failed to run: {error}", file=sys.stderr)
        return 1
    if proc.returncode != 0:
        print(f"error: seek.py exited {proc.returncode}: {proc.stderr.strip()[:500]}",
              file=sys.stderr)
        return 1
    try:
        envelope = json.loads(proc.stdout)
    except json.JSONDecodeError as error:
        print(f"error: seek.py returned unparsable output: {error}", file=sys.stderr)
        return 1
    result = envelope.get("result") or {}
    if envelope.get("status") != 200 or "error" in result:
        print(f"error: seek.py call failed: {json.dumps(envelope)[:500]}", file=sys.stderr)
        return 1
    try:
        message = result["choices"][0]["message"]
        content = message.get("content")
    except (KeyError, IndexError, TypeError):
        print(f"error: no message content in seek.py result: {json.dumps(result)[:500]}",
              file=sys.stderr)
        return 1
    if not isinstance(content, str):
        # Diagnose a transient empty reply: show which fields the message
        # actually carried (e.g. reasoning_content) without dumping secrets.
        keys = sorted(message.keys()) if isinstance(message, dict) else []
        print(f"error: seek.py message has no string content; message keys: {keys}",
              file=sys.stderr)
        return 1
    usage = result.get("usage") or {}
    print(json.dumps({
        "content": content,
        "usage": {
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0),
            "total_tokens": int(usage.get("total_tokens") or 0),
        },
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
