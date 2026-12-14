#!/usr/bin/env python3
"""Stdio-to-Streamable-HTTP MCP proxy (stdlib only).

Lola's Agent Plugins validator rejects `${VAR}` in remote `url`/`headers`,
so authenticated or dynamic-URL MCP servers cannot be declared as
streamable-http. This process speaks MCP stdio to the client and POSTs
Streamable HTTP upstream.

Accepts both newline-delimited JSON (Claude/Cursor) and MCP Content-Length
frames (Codex). Replies using the same framing as the inbound message.

If a client copies mcp.json env as the literal ``${AAP_MCP_SERVER}`` (Codex
plugin spawn), this process recovers the real value from parent
``/proc/<pid>/environ`` when readable (Linux). Absent variables are not
filled from ancestors — only an explicit ``${NAME}`` placeholder is.

Each plugin pack must ship its own copy under scripts/ (PLUGIN_ROOT cannot
reach another pack). Keep rh-sre, rh-automation, and rh-ai-engineer in sync.

Arguments:
  --target aap|observability   required; selects which variables are read
  <endpoint-path>              path appended to the upstream URL

--target aap ignores MCP_HTTP_URL, MCP_HTTP_TOKEN, and AI_OBSERVABILITY_*:
  AAP_MCP_SERVER, AAP_API_TOKEN (both required)

--target observability ignores MCP_HTTP_* and AAP_*:
  AI_OBSERVABILITY_MCP_URL (required)
  AI_OBSERVABILITY_MCP_TOKEN (optional Bearer; unset sends no Authorization)

Debug: AAP_PROXY_DEBUG_LOG  (optional path; unset means no debug file)
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


_ENDPOINT_PATH = re.compile(r"^[a-zA-Z0-9_\-]+(/[a-zA-Z0-9_\-]+)*$")
_METADATA_HOSTS = {
    "metadata.google.internal",
    "metadata.goog",
    "metadata.internal",
}
_MAX_FRAME_BYTES = 16 * 1024 * 1024
_DEBUG_LOG = os.environ.get("AAP_PROXY_DEBUG_LOG", "").strip()
_PLACEHOLDER = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$")


class SSRFValidationError(Exception):
    """Raised when the configured upstream target fails security checks."""


class StdioFrameError(Exception):
    """Raised when the client sends an invalid stdio MCP frame."""


class StdioMessageTooLarge(Exception):
    """Raised when an NDJSON stdio line exceeds the size limit."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect())


def _debug(message: str) -> None:
    if not _DEBUG_LOG:
        return
    try:
        parent = os.path.dirname(_DEBUG_LOG)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(_DEBUG_LOG, "a", encoding="utf-8") as handle:
            handle.write(message + "\n")
    except OSError:
        pass


def _looks_unexpanded(value: str) -> bool:
    return bool(_PLACEHOLDER.fullmatch(value.strip()))


def _parse_proc_environ(pid: int) -> dict[str, str]:
    raw = Path(f"/proc/{pid}/environ").read_bytes()
    parsed: dict[str, str] = {}
    for item in raw.split(b"\0"):
        if b"=" not in item:
            continue
        key, value = item.split(b"=", 1)
        parsed[key.decode("utf-8", "replace")] = value.decode("utf-8", "replace")
    return parsed


def _env_from_parents(name: str) -> str:
    """Recover an env var Codex copied as a literal ${NAME} placeholder."""
    pid = os.getppid()
    for _ in range(8):
        if pid <= 1:
            break
        try:
            value = _parse_proc_environ(pid).get(name, "").strip()
        except OSError:
            break
        if value and not _looks_unexpanded(value):
            return value
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().split()[3])
        except (OSError, IndexError, ValueError):
            break
    return ""


def _resolve_env(name: str) -> str:
    """Use the child value. Recover from /proc only for a literal ``${NAME}``."""
    value = os.environ.get(name, "").strip()
    if not _looks_unexpanded(value):
        return value
    recovered = _env_from_parents(name)
    if recovered:
        os.environ[name] = recovered
        return recovered
    return ""


def sanitize_endpoint_path(endpoint_path: str) -> str:
    path = endpoint_path.strip()
    if not _ENDPOINT_PATH.fullmatch(path):
        raise SSRFValidationError(f"Invalid path format '{endpoint_path}'.")
    return path


def resolve_upstream(target: str) -> tuple[str, str]:
    """Read only the variables selected by ``--target``.

    Inherited ``MCP_HTTP_URL`` / ``MCP_HTTP_TOKEN`` are not consulted, so a
    stdio client that passes the parent environment cannot retarget an AAP
    entry or attach an unrelated bearer to Observability.
    """
    chosen = target.strip().lower()
    if chosen == "aap":
        url = _resolve_env("AAP_MCP_SERVER")
        token = _resolve_env("AAP_API_TOKEN")
        if not url:
            child = os.environ.get("AAP_MCP_SERVER", "")
            if _looks_unexpanded(child):
                raise SSRFValidationError(
                    "AAP_MCP_SERVER is the unexpanded placeholder ${AAP_MCP_SERVER}; "
                    "the client did not substitute plugin env and parent env was not readable."
                )
        if not url or not token:
            raise SSRFValidationError(
                "AAP target requires AAP_MCP_SERVER and AAP_API_TOKEN."
            )
        return url, token
    if chosen == "observability":
        url = _resolve_env("AI_OBSERVABILITY_MCP_URL")
        token = _resolve_env("AI_OBSERVABILITY_MCP_TOKEN")
        if not url:
            raise SSRFValidationError(
                "Observability target requires AI_OBSERVABILITY_MCP_URL."
            )
        return url, token
    raise SSRFValidationError("Pass --target aap or --target observability.")


def parse_proxy_args(argv: list[str]) -> tuple[str, str]:
    args = argv[1:]
    if len(args) == 3 and args[0] == "--target" and args[1].strip():
        return args[1], args[2]
    sys.stderr.write(
        "Usage: aap-proxy.py --target aap|observability <endpoint-path>\n"
    )
    raise SystemExit(1)


def compose_upstream_url(server_env: str, endpoint_path: str) -> str:
    """Join a hostname or base URL with /<endpoint>.

    Host-only values get ``https://``. If the base path already ends with the
    endpoint (for example a full ``.../mcp`` URL), it is not appended again.
    """
    raw = server_env.strip()
    if not raw:
        raise SSRFValidationError("Upstream URL is empty.")
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urllib.parse.urlparse(raw)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise SSRFValidationError("Only HTTP or HTTPS endpoints are allowed.")
    if parsed.username or parsed.password or parsed.fragment or parsed.query:
        raise SSRFValidationError(
            "Upstream URL must not include credentials, query, or fragment."
        )
    if not parsed.hostname:
        raise SSRFValidationError("Upstream URL has no hostname.")
    base_path = parsed.path.rstrip("/")
    already = base_path.endswith("/" + endpoint_path) or base_path == f"/{endpoint_path}"
    if already:
        full_path = base_path
    elif base_path:
        full_path = f"{base_path}/{endpoint_path}"
    else:
        full_path = f"/{endpoint_path}"
    return urllib.parse.urlunparse((scheme, parsed.netloc, full_path, "", "", ""))


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    # Private and loopback are allowed (on-prem AAP, cluster services,
    # local port-forwards). ::1 is both loopback and reserved in ipaddress.
    if ip.is_loopback:
        return False
    return (
        ip.is_link_local
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_reserved
    )


def assert_host_allowed(host: str, port: int | None, *, allow_cleartext: bool) -> None:
    lowered = host.lower().rstrip(".")
    if lowered in _METADATA_HOSTS:
        raise SSRFValidationError(f"Restricted target host '{host}'.")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and _is_blocked_ip(literal):
        raise SSRFValidationError(f"Host '{host}' is a restricted IP ({literal}).")
    if literal is not None and allow_cleartext and not (
        literal.is_private or literal.is_loopback
    ):
        raise SSRFValidationError("Cleartext HTTP is only allowed for private or loopback hosts.")

    try:
        addr_info = socket.getaddrinfo(host, port or 443, socket.AF_UNSPEC, socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise SSRFValidationError(f"DNS resolution failed for '{host}': {exc}") from exc

    resolved = {info[4][0] for info in addr_info}
    if not resolved:
        raise SSRFValidationError(f"DNS resolution failed for '{host}'.")
    for ip_str in resolved:
        ip = ipaddress.ip_address(ip_str)
        if _is_blocked_ip(ip):
            raise SSRFValidationError(f"Host '{host}' resolved to restricted IP ({ip}).")
        if allow_cleartext and not (ip.is_private or ip.is_loopback):
            raise SSRFValidationError(
                f"Cleartext HTTP is only allowed for private or loopback hosts ({ip})."
            )


def sse_or_json_messages(body: bytes, content_type: str) -> list[bytes]:
    """Turn an HTTP body into JSON-RPC payloads."""
    if not body.strip():
        return []
    ctype = content_type.lower()
    chunks: list[bytes]
    if "text/event-stream" in ctype:
        chunks = _sse_data_payloads(body)
    else:
        chunks = [body.strip()]
    messages: list[bytes] = []
    for chunk in chunks:
        try:
            parsed = json.loads(chunk)
        except json.JSONDecodeError:
            continue
        messages.append(json.dumps(parsed, separators=(",", ":")).encode("utf-8"))
    return messages


def _sse_data_payloads(body: bytes) -> list[bytes]:
    payloads: list[bytes] = []
    current: list[str] = []
    text = body.decode("utf-8", errors="replace")
    for line in text.splitlines():
        if line == "":
            if current:
                payloads.append("\n".join(current).encode("utf-8"))
                current = []
            continue
        if line.startswith(":"):
            continue
        if line.startswith("data:"):
            current.append(line[5:].lstrip(" "))
    if current:
        payloads.append("\n".join(current).encode("utf-8"))
    return payloads


def _jsonrpc_id(payload: bytes) -> object:
    try:
        message = json.loads(payload)
    except json.JSONDecodeError:
        return None
    if isinstance(message, dict):
        return message.get("id")
    return None


def _parse_content_length(header_line: bytes) -> int:
    try:
        length = int(header_line.split(b":", 1)[1].strip())
    except (IndexError, ValueError) as exc:
        raise StdioFrameError("Invalid Content-Length header.") from exc
    if length < 0 or length > _MAX_FRAME_BYTES:
        raise StdioFrameError("Content-Length out of range.")
    return length


async def _discard_until_newline(reader: asyncio.StreamReader) -> None:
    """Consume stdin through the next newline after an overlong line."""
    while True:
        byte = await reader.read(1)
        if not byte or byte == b"\n":
            return


async def _readline_limited(reader: asyncio.StreamReader) -> bytes:
    """Read one line. Raises StdioMessageTooLarge after discarding an overlong line."""
    try:
        return await reader.readuntil(b"\n")
    except asyncio.IncompleteReadError as exc:
        return exc.partial
    except asyncio.LimitOverrunError as exc:
        await _discard_until_newline(reader)
        raise StdioMessageTooLarge("stdio message exceeds size limit") from exc


async def read_stdio_message(reader: asyncio.StreamReader) -> tuple[bytes, str] | None:
    """Read one MCP stdio message: Content-Length frame or NDJSON line."""
    while True:
        line = await _readline_limited(reader)
        if not line:
            return None
        stripped = line.strip()
        if stripped.lower().startswith(b"content-length:"):
            length = _parse_content_length(stripped)
            while True:
                header = await _readline_limited(reader)
                if not header:
                    return None
                if header in (b"\n", b"\r\n", b"\r"):
                    break
                if header.strip().lower().startswith(b"content-length:"):
                    length = _parse_content_length(header)
            try:
                body = await reader.readexactly(length)
            except asyncio.IncompleteReadError as exc:
                raise StdioFrameError("Incomplete Content-Length body.") from exc
            return body, "content-length"
        if stripped:
            return stripped, "ndjson"


def _write_stdout_messages(messages: list[bytes], framing: str) -> None:
    for message in messages:
        if framing == "content-length":
            header = f"Content-Length: {len(message)}\r\n\r\n".encode("ascii")
            sys.stdout.buffer.write(header)
            sys.stdout.buffer.write(message)
        else:
            sys.stdout.buffer.write(message)
            sys.stdout.buffer.write(b"\n")
    if messages:
        sys.stdout.buffer.flush()


def _write_jsonrpc_error(rpc_id: object, message: str, framing: str) -> None:
    error = {
        "jsonrpc": "2.0",
        "id": rpc_id,
        "error": {"code": -32000, "message": message},
    }
    _write_stdout_messages(
        [json.dumps(error, separators=(",", ":")).encode("utf-8")],
        framing,
    )


class HttpMcpProxy:
    def __init__(self, endpoint_path: str, target: str):
        self.server_env, self.token = resolve_upstream(target)
        self.endpoint_path = sanitize_endpoint_path(endpoint_path)
        self.session_id: str | None = None
        self.protocol_version: str | None = None
        self.framing = "ndjson"

    def validate_and_build_url(self) -> str:
        target_url = compose_upstream_url(self.server_env, self.endpoint_path)
        parsed = urllib.parse.urlparse(target_url)
        host = parsed.hostname
        if not host:
            raise SSRFValidationError("Upstream URL has no hostname.")
        default_port = 80 if parsed.scheme == "http" else 443
        assert_host_allowed(
            host,
            parsed.port or default_port,
            allow_cleartext=(parsed.scheme == "http"),
        )
        return target_url

    def _note_protocol_version(self, payload: bytes) -> None:
        try:
            message = json.loads(payload)
        except json.JSONDecodeError:
            return
        if not isinstance(message, dict) or message.get("method") != "initialize":
            return
        params = message.get("params")
        if not isinstance(params, dict):
            return
        version = params.get("protocolVersion")
        if isinstance(version, str) and version:
            self.protocol_version = version

    def _post_sync(self, target_url: str, payload: bytes) -> tuple[bytes, str]:
        parsed = urllib.parse.urlparse(target_url)
        origin = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, "", "", "", ""))
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "MCP-HTTP-Proxy/1.0",
            "Origin": origin.rstrip("/"),
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self.protocol_version:
            headers["MCP-Protocol-Version"] = self.protocol_version
        req = urllib.request.Request(
            target_url,
            data=payload,
            headers=headers,
            method="POST",
        )
        with _OPENER.open(req, timeout=30) as response:
            session = response.headers.get("Mcp-Session-Id")
            if session:
                self.session_id = session
            content_type = response.headers.get("Content-Type", "")
            return response.read(), content_type

    async def start(self) -> None:
        target_url = self.validate_and_build_url()
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader(limit=_MAX_FRAME_BYTES)
        protocol = asyncio.StreamReaderProtocol(reader)
        await loop.connect_read_pipe(lambda: protocol, sys.stdin)
        _debug(f"proxy start endpoint={self.endpoint_path}")

        while True:
            try:
                incoming = await read_stdio_message(reader)
            except StdioMessageTooLarge as err:
                sys.stderr.write(f"Proxy stdio error: {err}\n")
                _debug(f"stdio too large: {err}")
                _write_jsonrpc_error(None, "Message exceeds size limit", self.framing)
                continue
            except StdioFrameError as err:
                sys.stderr.write(f"Proxy stdio framing error: {err}\n")
                _debug(f"framing error: {err}")
                break
            if incoming is None:
                break
            payload, framing = incoming
            self.framing = framing
            _debug(f"frame={framing} bytes={len(payload)}")
            rpc_id = _jsonrpc_id(payload)
            self._note_protocol_version(payload)
            try:
                body, content_type = await asyncio.to_thread(
                    self._post_sync, target_url, payload
                )
            except urllib.error.HTTPError as err:
                sys.stderr.write(f"Proxy HTTP Error {err.code}: {err.reason}\n")
                _write_jsonrpc_error(rpc_id, f"HTTP {err.code}: {err.reason}", framing)
                continue
            except (urllib.error.URLError, TimeoutError, OSError) as err:
                sys.stderr.write(f"Proxy Network Error: {err}\n")
                _write_jsonrpc_error(rpc_id, "Network error contacting upstream MCP", framing)
                continue
            messages = sse_or_json_messages(body, content_type)
            if messages:
                _write_stdout_messages(messages, framing)


if __name__ == "__main__":
    target, endpoint = parse_proxy_args(sys.argv)
    try:
        proxy = HttpMcpProxy(endpoint, target)
        asyncio.run(proxy.start())
    except SSRFValidationError as exc:
        sys.stderr.write(f"SSRF Security Error: {exc}\n")
        _debug(f"ssrf: {exc}")
        sys.exit(1)
