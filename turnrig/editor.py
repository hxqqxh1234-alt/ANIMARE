"""State-checked jobs and bounded transactions for our disposable editor session."""
from __future__ import annotations

from contextlib import contextmanager
import time
from uuid import uuid4

from .bridge import BridgeError, isolated


class Workspace:
    def __init__(self, tools):
        self.tools = tools

    def query(self, operation, **fields):
        result = self.tools.call(operation, request=fields)
        if not result.get("ok"):
            raise BridgeError(f"{operation}: {result.get('error')}")
        return result["data"]

    def edit(self, operation, **fields):
        start = self.query("workspace_inspect", scope="project")
        if start["busy"]:
            raise BridgeError("Editor unexpectedly busy")
        # Re-read the edit fence. A project load can invalidate the last one.
        row = self.query(operation, project_id=start["project_id"], state=start["state"],
                         request_id=uuid4().hex, **fields)
        if "terminal" not in row:
            return row
        deadline = time.monotonic() + 300
        while not row["terminal"]:
            if time.monotonic() >= deadline:
                raise BridgeError(f"{operation} did not complete within five minutes")
            row = self.query("job_wait", id=row["id"], timeout_ms=15000)
        if row["status"] != "completed":
            raise BridgeError(f"{operation}: {row.get('error') or row.get('message')}")
        return row["result"]

    def inspect(self, scope):
        result = []
        while True:
            page = self.query("workspace_inspect", scope=scope, offset=len(result), limit=64)
            result.extend(page["items"])
            if len(result) == page["total"]:
                return result
            if not page["items"] or len(result) > page["total"]:
                raise BridgeError(f"Invalid page boundary in {scope}")

    def apply(self, title, commands):
        """Limit both edit count and the size of a single request."""
        pending = []
        size = 0

        def flush():
            receipt = self.edit("workspace_apply_edits", edits=pending, summary=title)
            if receipt["edit_count"] != len(pending):
                raise BridgeError("Incomplete editor transaction")
            pending.clear()

        for op, args in commands:
            n = len(str(args))
            if pending and (len(pending) >= 96 or size + n > 500_000):
                flush()
                size = 0
            pending.append({"operation": op, "request": args})
            size += n
        if pending:
            flush()


@contextmanager
def editor(executable):
    with isolated(executable) as tools:
        yield Workspace(tools)
