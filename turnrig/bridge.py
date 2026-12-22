"""A short-lived MCP client for a dedicated, local PSD2Live 3.6.7 process.

This adapter owns the child and its temporary project store. It never looks for
desktop sessions, reads user configuration, or follows HTTP redirects.
"""
from __future__ import annotations

import contextlib
import http.client
import itertools
import json
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time


class BridgeError(RuntimeError):
    pass


def _result(envelope, serial):
    if envelope.get("jsonrpc") != "2.0" or envelope.get("id") != serial:
        raise BridgeError("Unexpected reply to editor request")
    if "error" in envelope:
        raise BridgeError(str(envelope["error"]))
    return envelope["result"]


def _decode(response, serial):
    if response.status == 202 and serial is None:
        return None
    if response.status != 200:
        raise BridgeError(f"Editor HTTP {response.status}")
    if serial is None:
        return None
    mime = response.getheader("Content-Type", "").partition(";")[0].lower()
    if mime == "application/json":
        return _result(json.load(response), serial)
    if mime != "text/event-stream":
        raise BridgeError(f"Unknown MCP response type {mime}")
    lines = []
    for raw in response:
        line = raw.decode("utf-8").rstrip("\r\n")
        if line.startswith("data:"):
            lines.append(line[5:].lstrip(" "))
        if not line and lines:
            event = json.loads("\n".join(lines))
            lines.clear()
            if "id" in event:
                return _result(event, serial)
    raise BridgeError("Editor ended the stream before sending its reply")


class Tools:
    def __init__(self, port, secret):
        self._port = port
        self._numbers = itertools.count(1)
        self._headers = {"Content-Type": "application/json",
                         "Accept": "application/json, text/event-stream",
                         "Authorization": "Bearer " + secret}

    def _post(self, method, arguments, notify=False):
        serial = None if notify else next(self._numbers)
        msg = {"jsonrpc": "2.0", "method": method, "params": arguments}
        if serial is not None:
            msg["id"] = serial
        body = json.dumps(msg, allow_nan=False, ensure_ascii=False).encode("utf-8")
        with contextlib.closing(http.client.HTTPConnection("127.0.0.1", self._port, timeout=150)) as conn:
            conn.request("POST", "/mcp", body, self._headers)
            with conn.getresponse() as reply:
                session = reply.getheader("Mcp-Session-Id")
                if session:
                    self._headers["Mcp-Session-Id"] = session
                return _decode(reply, serial)

    def connect(self):
        hello = self._post("initialize", {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "animare", "version": "0.2"},
        })
        self._headers["MCP-Protocol-Version"] = hello["protocolVersion"]
        self._post("notifications/initialized", {}, notify=True)
        return hello["serverInfo"]

    def describe(self):
        params = {}
        while True:
            page = self._post("tools/list", params)
            yield from page["tools"]
            if not page.get("nextCursor"):
                break
            params = {"cursor": page["nextCursor"]}

    def call(self, name, **arguments):
        response = self._post("tools/call", {"name": name, "arguments": arguments})
        data = response.get("structuredContent")
        info = "\n".join(part["text"] for part in response.get("content", [])
                         if part["type"] == "text")
        if response.get("isError"):
            raise BridgeError(f"{name}: {info[:900]}")
        if data is not None:
            return data
        try:
            return json.loads(info)
        except ValueError as error:
            raise BridgeError(f"{name} returned no structured result: {info[:200]}") from error


@contextlib.contextmanager
def isolated(executable):
    """Start only a caller-specified, trusted editor. Do not reuse a user's open project."""
    exe = Path(executable).expanduser().resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="animare-editor-") as work:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        key = secrets.token_urlsafe(32)
        client = Tools(port, key)
        command = [str(exe), "mcp", "--profile", "full", "--store", work,
                   "--port", str(port), "--token", key]
        child = subprocess.Popen(command, cwd=work, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            limit = time.monotonic() + 50
            while child.poll() is None:
                try:
                    client.connect()
                    break
                except ConnectionRefusedError:
                    if time.monotonic() > limit:
                        raise BridgeError("No response from the local editor") from None
                    time.sleep(0.1)
            else:
                raise BridgeError(f"Local MCP child exited with code {child.returncode}")
            yield client
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
