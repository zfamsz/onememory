"""Meko MCP client for OneMemory.

Two transport modes, selected from the environment:

* Direct HTTP -- when ``MEKO_API_KEY`` is set. The key is sent as a
  ``Bearer`` header to ``https://mcp.mekodata.ai/mcp`` using the Streamable
  HTTP MCP protocol (version ``2025-11-25``), ``User-Agent:
  meko-mcp-installer/1.0``, no redirects, 45 s timeout, no retries.
* Helper subprocess -- when ``MEKO_HELPER`` points at a ``client.py``
  (the registered Meko connector helper). Tool arguments are written to a
  temporary JSON file and the helper is run as
  ``python3 <helper> call-tool --name <tool> --arguments-file <file>``.
  The credential is handled entirely by the helper; this module never
  sees, logs or passes a key in this mode.

No API key, token or secret is ever written to a file, an argument list
or a log by this module.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

ENDPOINT = "https://mcp.mekodata.ai/mcp"
PROTOCOL_VERSION = "2025-11-25"
USER_AGENT = "meko-mcp-installer/1.0"
TIMEOUT_SECONDS = 45

DEFAULT_DATAPACK_ID = "7b383175-4aa8-4678-886e-56dd18b006bc"
AGENT_ID = "onememory"

# Keys that may hold a presigned upload URL in a
# knowledgebase_upload_document result (checked in this order).
_UPLOAD_URL_KEYS = ("upload_url", "presigned_url", "uploadUrl", "presignedUrl", "url")


class MekoError(RuntimeError):
    """A Meko transport, protocol or tool failure (no automatic replay)."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise MekoError("MCP endpoint redirected; verify the endpoint before continuing")


class _DirectClient:
    """Minimal Streamable-HTTP MCP client (direct HTTP mode)."""

    def __init__(self, api_key: str):
        self._api_key = api_key
        self._opener = urllib.request.build_opener(_NoRedirect())
        self._session = None
        self._sequence = 0
        self._protocol = PROTOCOL_VERSION
        self._initialized = False

    def _send(self, method, params, *, notification=False):
        self._sequence += 1
        request_id = None if notification else self._sequence
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if request_id is not None:
            body["id"] = request_id
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": self._protocol,
            "User-Agent": USER_AGENT,
            "Authorization": "Bearer " + self._api_key,
        }
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        request = urllib.request.Request(
            ENDPOINT, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
        )
        try:
            with self._opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                if session := response.headers.get("Mcp-Session-Id"):
                    if not all(33 <= ord(c) <= 126 for c in session):
                        raise MekoError("MCP server returned an invalid session header")
                    self._session = session
                if notification:
                    if response.status == 202:
                        return None
                    raise MekoError("MCP server did not accept the initialization notification")
                return self._read_result(response, request_id)
        except urllib.error.HTTPError as error:
            raise MekoError(f"MCP returned HTTP {error.code}; the operation was not replayed") from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise MekoError("MCP request did not complete; check any write before retrying") from error

    @staticmethod
    def _decode(payload, request_id):
        message = json.loads(payload)
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            raise MekoError("MCP returned an invalid JSON-RPC message")
        if type(message.get("id")) is not int or message["id"] != request_id:
            return None
        if "error" in message:
            detail = message["error"]
            raise MekoError(f"MCP returned a JSON-RPC error: {detail!r}")
        if not isinstance(message.get("result"), dict):
            raise MekoError("MCP returned no result object")
        return message["result"]

    @classmethod
    def _read_result(cls, response, request_id):
        content_type = response.headers.get_content_type()
        if content_type == "application/json":
            result = cls._decode(response.read(), request_id)
            if result is None:
                raise MekoError("MCP returned the wrong request ID")
            return result
        if content_type != "text/event-stream":
            raise MekoError("MCP returned an unsupported content type")
        data = []
        while True:
            line = response.readline()
            if not line:
                raise MekoError("MCP event stream ended before the matching result")
            line = line.rstrip(b"\r\n")
            if line.startswith(b"data:"):
                data.append(line[5:].lstrip(b" "))
            elif not line and data:
                result = cls._decode(b"\n".join(data), request_id)
                data.clear()
                if result is not None:
                    return result

    def initialize(self):
        result = self._send("initialize", {
            "protocolVersion": self._protocol,
            "capabilities": {},
            "clientInfo": {"name": "onememory", "version": "1"},
        })
        protocol = result.get("protocolVersion")
        capabilities = result.get("capabilities")
        if (
            not isinstance(protocol, str)
            or protocol not in {"2025-11-25", "2025-06-18", "2025-03-26"}
            or not isinstance(capabilities, dict)
            or not isinstance(capabilities.get("tools"), dict)
        ):
            raise MekoError("MCP server did not negotiate a supported tool protocol")
        self._protocol = protocol
        self._send("notifications/initialized", {}, notification=True)
        self._initialized = True

    def call_tool(self, name, arguments):
        if not self._initialized:
            self.initialize()
        result = self._send("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            raise MekoError(f"Meko tool {name} returned an error: {result!r}")
        return result


class _HelperClient:
    """Meko access through the registered connector helper (subprocess mode)."""

    def __init__(self, helper_path: str):
        self._helper = helper_path

    def call_tool(self, name, arguments):
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", prefix="onememory-meko-args-", delete=False
        )
        try:
            json.dump(arguments, tmp)
            tmp.close()
            proc = subprocess.run(
                [sys.executable, self._helper, "call-tool",
                 "--name", name, "--arguments-file", tmp.name],
                capture_output=True, text=True, timeout=180,
            )
        finally:
            try:
                os.unlink(tmp.name)
            except OSError:
                pass
        if proc.returncode != 0:
            raise MekoError(
                f"Meko helper failed for tool {name} (exit {proc.returncode}): "
                f"{proc.stderr.strip()[:500]}"
            )
        try:
            result = json.loads(proc.stdout)
        except json.JSONDecodeError as error:
            raise MekoError(f"Meko helper returned unparsable output for {name}: {error}") from error
        if isinstance(result, dict) and result.get("isError"):
            raise MekoError(f"Meko tool {name} returned an error: {result!r}")
        return result


def _tool_text(result):
    """Extract the text payload of a tools/call result.

    Prefers ``structuredContent`` when present, otherwise concatenates the
    ``text`` parts of ``content``. Returns the parsed JSON value when the
    text is JSON, else the raw string.
    """
    if not isinstance(result, dict):
        return result
    if isinstance(result.get("structuredContent"), dict):
        return result["structuredContent"]
    parts = []
    for item in result.get("content") or []:
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(item.get("text", ""))
    text = "".join(parts).strip()
    if not text:
        return result
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _first_id(payload, *keys):
    """Return the first string value found under any of ``keys`` (top level)."""
    if isinstance(payload, dict):
        for key in keys:
            value = payload.get(key)
            if isinstance(value, str) and value:
                return value
    return None


def _find_upload_url(payload):
    """Defensively locate a presigned upload URL anywhere in ``payload``."""
    if isinstance(payload, dict):
        for key in _UPLOAD_URL_KEYS:
            value = payload.get(key)
            if isinstance(value, str) and value.startswith("http"):
                return value
        for value in payload.values():
            found = _find_upload_url(value)
            if found:
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = _find_upload_url(value)
            if found:
                return found
    return None


def _top_level_keys(payload):
    if isinstance(payload, dict):
        return sorted(payload.keys())
    return []


def normalize_search_results(raw, source=""):
    """Flatten a context/memory search result into a list of memories.

    Each entry is ``{"id": ..., "text": ..., "score": ..., "source": ...}``.
    The server shape is not fully documented, so this walks the payload
    recursively and collects every object that carries an id plus text.
    """
    found = []

    def walk(node, bucket):
        if isinstance(node, dict):
            node_id = node.get("id") or node.get("memory_id")
            node_text = node.get("text") or node.get("content") or node.get("memory")
            if isinstance(node_id, str) and isinstance(node_text, str):
                score = node.get("score")
                if score is None:
                    score = node.get("similarity")
                found.append({
                    "id": node_id,
                    "text": node_text,
                    "score": score if isinstance(score, (int, float)) else None,
                    "source": bucket or source,
                })
                return
            for key, value in node.items():
                walk(value, bucket or key if key in ("memory", "knowledge_base", "conversation") else bucket)
        elif isinstance(node, list):
            for item in node:
                walk(item, bucket)

    walk(raw, source)
    seen = set()
    unique = []
    for entry in found:
        if entry["id"] not in seen:
            seen.add(entry["id"])
            unique.append(entry)
    return unique


def extract_memories_list(raw):
    """Extract the memory list (and total, when reported) from memory_get_all."""
    if isinstance(raw, dict):
        for key in ("memories", "results", "items", "data"):
            value = raw.get(key)
            if isinstance(value, list):
                total = raw.get("total")
                return value, (total if isinstance(total, int) else len(value))
        # A bare list-shaped payload is unlikely; fall back to normalized walk.
        memories = normalize_search_results(raw)
        return memories, len(memories)
    if isinstance(raw, list):
        return raw, len(raw)
    return [], 0


class MekoClient:
    """OneMemory client for the Meko MCP server.

    Mode is chosen from the environment: ``MEKO_API_KEY`` selects direct
    HTTP; otherwise ``MEKO_HELPER`` (path to a ``client.py`` helper)
    selects subprocess mode. Raises :class:`MekoError` when neither is set.
    """

    def __init__(self, datapack_id=DEFAULT_DATAPACK_ID, api_key=None, helper=None):
        self.datapack_id = datapack_id
        api_key = api_key if api_key is not None else os.environ.get("MEKO_API_KEY")
        helper = helper if helper is not None else os.environ.get("MEKO_HELPER")
        if api_key:
            self._transport = _DirectClient(api_key)
            self.mode = "direct"
        elif helper:
            if not os.path.isfile(helper):
                raise MekoError(f"MEKO_HELPER does not point at a file: {helper}")
            self._transport = _HelperClient(helper)
            self.mode = "helper"
        else:
            raise MekoError(
                "No Meko credentials configured: set MEKO_API_KEY for direct HTTP "
                "or MEKO_HELPER to the path of a Meko client.py helper."
            )

    # -- low level ------------------------------------------------------
    def call_tool(self, name, arguments):
        """Call one Meko tool; returns the parsed (JSON-decoded) result."""
        return _tool_text(self._transport.call_tool(name, arguments))

    # -- datapacks ------------------------------------------------------
    def datapack_list(self, conversation_id=""):
        return self.call_tool("datapack_list", {
            "conversation_id": conversation_id,
            "datapack_id": self.datapack_id,
        })

    # -- conversations --------------------------------------------------
    def conversation_create(self, title, agent_id=AGENT_ID):
        result = self.call_tool("conversation_create", {
            "agent_id": agent_id,
            "datapack_id": self.datapack_id,
            "title": title,
        })
        conversation_id = _first_id(result, "id", "conversation_id")
        if not conversation_id:
            raise MekoError(f"conversation_create returned no id: {result!r}")
        return conversation_id

    def conversation_add_message(self, conversation_id, input_text, output_text,
                                 agent_id=AGENT_ID, reasoning=None):
        args = {
            "conversation_id": conversation_id,
            "input": input_text,
            "output": output_text,
            "agent_id": agent_id,
            "datapack_id": self.datapack_id,
        }
        if reasoning:
            args["reasoning"] = reasoning
        return self.call_tool("conversation_add_message", args)

    # -- search / memory ------------------------------------------------
    def context_search(self, query, conversation_id, limit=10):
        # agent_id is deliberately omitted: the prototype memory was stored
        # with no agent_id (server default) and is recalled the same way.
        return self.call_tool("context_search", {
            "query": query,
            "conversation_id": conversation_id,
            "datapack_id": self.datapack_id,
            "limit": limit,
        })

    def memory_search(self, query, conversation_id, limit=10):
        return self.call_tool("memory_search", {
            "query": query,
            "conversation_id": conversation_id,
            "datapack_id": self.datapack_id,
            "limit": limit,
        })

    def memory_add(self, text, conversation_id, metadata=None):
        args = {
            "text": text,
            "conversation_id": conversation_id,
            "datapack_id": self.datapack_id,
        }
        if metadata is not None:
            args["metadata"] = json.dumps(metadata) if not isinstance(metadata, str) else metadata
        result = self.call_tool("memory_add", args)
        # Verified 9 Dec 2026: the id is nested as results[0].id, e.g.
        # {"results": [{"id": "...", "memory": "...", "event": "ADD"}]}.
        memory_id = _first_id(result, "id", "memory_id")
        if not memory_id and isinstance(result, dict):
            results = result.get("results")
            if isinstance(results, list) and results and isinstance(results[0], dict):
                memory_id = _first_id(results[0], "id", "memory_id")
        return memory_id

    def memory_get_all(self, conversation_id, page_size=100):
        return self.call_tool("memory_get_all", {
            "conversation_id": conversation_id,
            "datapack_id": self.datapack_id,
            "page_size": page_size,
        })

    # -- knowledge base -------------------------------------------------
    def knowledgebase_search(self, query, conversation_id, limit=10):
        return self.call_tool("knowledgebase_search", {
            "query": query,
            "conversation_id": conversation_id,
            "datapack_id": self.datapack_id,
            "limit": limit,
        })

    def knowledgebase_upload_document(self, filename, data, conversation_id):
        """Upload a document; follows the presigned-upload second step.

        Verified 9 Dec 2026: the tool returns an S3 presigned **POST form**
        (``{"url": <bucket url>, "fields": {...}, "key": ..., "already_uploaded": bool}``),
        not a presigned PUT URL. The second step is therefore a
        ``multipart/form-data`` POST of the fields plus the file bytes to
        ``url``. (DESIGN.md assumed a PUT; the live server returns the POST
        form, so the POST is what is implemented. A legacy presigned PUT
        URL under ``upload_url``/``presigned_url``/``url`` with a key in it
        would still be honoured by the PUT fallback below.)

        Returns ``{"uploaded": bool, "upload_url_found": bool,
        "method": "POST"|"PUT"|None, "put_status"/"post_status": int|None,
        "warning": str|None, "raw_keys": [...]}``. A failed upload step is
        a warning, not an exception: memory and artifacts are the core, so
        the caller continues and records the warning in its report.
        """
        if not isinstance(data, (bytes, bytearray)):
            raise MekoError("knowledgebase_upload_document needs bytes")
        data = bytes(data)
        head = base64.b64encode(data[:3072]).decode("ascii")
        result = self.call_tool("knowledgebase_upload_document", {
            "filename": filename,
            "size": len(data),
            "content_hash": hashlib.sha256(data).hexdigest(),
            "conversation_id": conversation_id,
            "content_head_base64": head,
            "datapack_id": self.datapack_id,
        })
        outcome = {
            "uploaded": False,
            "upload_url_found": False,
            "method": None,
            "post_status": None,
            "put_status": None,
            "warning": None,
            "raw_keys": _top_level_keys(result),
        }
        if isinstance(result, dict) and result.get("already_uploaded"):
            outcome["uploaded"] = True
            outcome["warning"] = "server reports the document was already uploaded"
            return outcome
        fields = result.get("fields") if isinstance(result, dict) else None
        url = result.get("url") if isinstance(result, dict) else None
        if isinstance(fields, dict) and isinstance(url, str) and url.startswith("http"):
            outcome["upload_url_found"] = True
            outcome["method"] = "POST"
            return self._s3_post_upload(outcome, url, fields, filename, data)
        upload_url = _find_upload_url(result)
        if upload_url:
            outcome["upload_url_found"] = True
            outcome["method"] = "PUT"
            return self._s3_put_upload(outcome, upload_url, data)
        outcome["warning"] = (
            "knowledgebase_upload_document returned no presigned upload target; "
            f"raw top-level keys: {outcome['raw_keys']}"
        )
        return outcome

    @staticmethod
    def _s3_post_upload(outcome, url, fields, filename, data):
        """Multipart/form-data POST of a presigned S3 upload form."""
        import secrets

        boundary = "----OneMemoryFormBoundary" + secrets.token_hex(8)
        body = bytearray()
        for key, value in fields.items():
            body += f"--{boundary}\r\n".encode("ascii")
            body += f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode("ascii")
            body += str(value).encode("utf-8") + b"\r\n"
        body += f"--{boundary}\r\n".encode("ascii")
        body += (
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode("ascii")
        body += data + b"\r\n"
        body += f"--{boundary}--\r\n".encode("ascii")
        request = urllib.request.Request(url, data=bytes(body), method="POST")
        request.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
        opener = urllib.request.build_opener(_NoRedirect())
        try:
            with opener.open(request, timeout=60) as response:
                outcome["post_status"] = response.status
                outcome["uploaded"] = response.status in (200, 201, 204)
                if not outcome["uploaded"]:
                    outcome["warning"] = f"presigned POST returned HTTP {response.status}"
        except urllib.error.HTTPError as error:
            outcome["post_status"] = error.code
            outcome["warning"] = f"presigned POST returned HTTP {error.code}"
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            outcome["warning"] = f"presigned POST failed: {error}"
        return outcome

    @staticmethod
    def _s3_put_upload(outcome, upload_url, data):
        """Fallback: PUT file bytes to a presigned URL (legacy shape)."""
        request = urllib.request.Request(upload_url, data=data, method="PUT")
        request.add_header("Content-Type", "application/octet-stream")
        opener = urllib.request.build_opener(_NoRedirect())
        try:
            with opener.open(request, timeout=60) as response:
                outcome["put_status"] = response.status
                outcome["uploaded"] = response.status in (200, 201, 204)
                if not outcome["uploaded"]:
                    outcome["warning"] = f"presigned PUT returned HTTP {response.status}"
        except urllib.error.HTTPError as error:
            outcome["put_status"] = error.code
            outcome["warning"] = f"presigned PUT returned HTTP {error.code}"
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            outcome["warning"] = f"presigned PUT failed: {error}"
        return outcome

    # -- artifacts ------------------------------------------------------
    def artifact_put(self, filename, data, content_type, conversation_id):
        if isinstance(data, str):
            data = data.encode("utf-8")
        result = self.call_tool("artifact_put", {
            "filename": filename,
            "content_base64": base64.b64encode(data).decode("ascii"),
            "content_type": content_type,
            "conversation_id": conversation_id,
            "datapack_id": self.datapack_id,
        })
        content_hash = _first_id(result, "content_hash", "hash", "sha256")
        return {"content_hash": content_hash, "raw": result}

    def artifact_get(self, content_hash, conversation_id):
        return self.call_tool("artifact_get", {
            "content_hash": content_hash,
            "conversation_id": conversation_id,
            "datapack_id": self.datapack_id,
        })

    # -- token tracking -------------------------------------------------
    def track_token_usage(self, conversation_id, name, input_tokens, output_tokens,
                          model=None):
        args = {
            "conversation_id": conversation_id,
            "name": name,
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "total_tokens": int(input_tokens) + int(output_tokens),
            "datapack_id": self.datapack_id,
        }
        if model:
            args["model"] = model
        return self.call_tool("track_token_usage", args)
