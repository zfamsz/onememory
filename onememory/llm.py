"""OpenAI-compatible chat client for OneMemory (standard library only).

Two modes, selected from the environment:

* Direct HTTP (default) -- POSTs to ``{LLM_BASE_URL}/chat/completions``
  with ``Authorization: Bearer <LLM_API_KEY>``. Defaults:
  ``LLM_BASE_URL=https://100milionseek.top/v1``,
  ``LLM_MODEL=deepseek-v4.1-flash-free``. Temperature is always 0 so the
  demo output is deterministic.
* Command mode -- when ``LLM_COMMAND`` is set, the command is run as a
  subprocess and given ``{"messages": [...], "max_tokens": N}`` as JSON on
  stdin; it must print ``{"content": "...", "usage": {"prompt_tokens": N,
  "completion_tokens": N}}`` on stdout. See ``scripts/llm_via_seek.py``
  for an adapter that implements this protocol.

No API key is ever written to a log. The key is sent only in the
``Authorization`` header of the direct-HTTP request (or held entirely by
the external command in command mode).
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import urllib.error
import urllib.request

DEFAULT_BASE_URL = "https://100milionseek.top/v1"
DEFAULT_MODEL = "deepseek-v4.1-flash-free"


class LlmError(RuntimeError):
    """An LLM transport or response failure."""


def _usage_from(payload):
    usage = payload.get("usage") if isinstance(payload, dict) else None
    if not isinstance(usage, dict):
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    total = int(usage.get("total_tokens") or (prompt + completion))
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": total}


class ChatClient:
    """A minimal chat-completion client with direct-HTTP and command modes."""

    def __init__(self, base_url=None, api_key=None, model=None, command=None):
        self.command = command if command is not None else os.environ.get("LLM_COMMAND")
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.api_key = api_key if api_key is not None else os.environ.get("LLM_API_KEY")
        self.model = model or os.environ.get("LLM_MODEL") or DEFAULT_MODEL

    def chat(self, messages, max_tokens=4096):
        """Send ``messages`` and return ``(content, usage)``.

        ``usage`` is ``{"prompt_tokens": N, "completion_tokens": N,
        "total_tokens": N}`` taken from the provider's usage block.
        """
        if self.command:
            return self._chat_via_command(messages, max_tokens)
        return self._chat_via_http(messages, max_tokens)

    def _chat_via_command(self, messages, max_tokens):
        payload = {"messages": messages, "max_tokens": max_tokens}
        argv = shlex.split(self.command)
        if not argv:
            raise LlmError("LLM_COMMAND is empty")
        try:
            proc = subprocess.run(
                argv,
                input=json.dumps(payload),
                capture_output=True, text=True, timeout=600,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise LlmError(f"LLM_COMMAND failed to run: {error}") from error
        if proc.returncode != 0:
            raise LlmError(
                f"LLM_COMMAND exited {proc.returncode}: {proc.stderr.strip()[:500]}"
            )
        try:
            result = json.loads(proc.stdout)
        except json.JSONDecodeError as error:
            raise LlmError(f"LLM_COMMAND returned unparsable output: {error}") from error
        content = result.get("content")
        if not isinstance(content, str):
            raise LlmError(f"LLM_COMMAND returned no string content: {result!r}")
        return content, _usage_from(result)

    def _chat_via_http(self, messages, max_tokens):
        if not self.api_key:
            raise LlmError(
                "No LLM credentials configured: set LLM_API_KEY for direct HTTP "
                "or LLM_COMMAND to use an external adapter."
            )
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": max_tokens,
            "stream": False,
        }
        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + self.api_key,
            },
            method="POST",
        )
        opener = urllib.request.build_opener()
        try:
            with opener.open(request, timeout=300) as response:
                payload = json.loads(response.read())
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:500]
            raise LlmError(f"LLM endpoint returned HTTP {error.code}: {detail}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise LlmError(f"LLM request did not complete: {error}") from error
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise LlmError(f"LLM response has no message content: {payload!r}") from error
        if not isinstance(content, str):
            raise LlmError(f"LLM response content is not text: {payload!r}")
        return content, _usage_from(payload)
