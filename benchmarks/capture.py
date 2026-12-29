"""Capture actual local MCP tool traffic. Only this producer needs mcp 2.3.0."""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from mcp import ClientSession
from mcp.client._memory import InMemoryTransport
from mcp.server import MCPServer


class Capture:
    def __init__(self, stream, write):
        self.stream, self.write = stream, write

    def __getattr__(self, name):
        return getattr(self.stream, name)

    async def __aenter__(self):
        await self.stream.__aenter__()
        return self

    async def __aexit__(self, *exc):
        return await self.stream.__aexit__(*exc)

    async def send(self, message):
        self.write(message)
        await self.stream.send(message)

    async def receive(self):
        message = await self.stream.receive()
        self.write(message)
        return message

    def __aiter__(self):
        return self

    async def __anext__(self):
        message = await self.stream.__anext__()
        self.write(message)
        return message


async def run(dest, count):
    server = MCPServer("read-only")
    root = Path(__file__).resolve().parents[1]
    files = sorted(root.glob("*.md"))
    if not files or count < 1:
        raise ValueError("use a positive call count and a checkout with Markdown files")
    dest.mkdir()
    receipts = []
    pending = {}

    @server.tool()
    async def file_size(index: int) -> int:
        """Observe the byte count of a file in a fixed local list."""
        size = files[index].stat().st_size
        receipts.append(len(receipts) + 1)
        return size

    start = perf_counter()
    with (
        (dest / "calls.jsonl").open("x") as trace,
        (dest / "evidence.jsonl").open("x") as evidence,
    ):

        def save(message):
            row = message.message.model_dump(
                mode="json", by_alias=True, exclude_none=True
            )
            if row.get("method") == "tools/call":
                pending[row["id"]] = datetime.now(UTC).isoformat()
            elif row.get("id") not in pending:
                return
            elif "result" not in row:
                raise RuntimeError("no tool result")
            else:
                key = row["id"]
                record = {
                    "call_id": key,
                    "tool": "file_size",
                    "at": pending.pop(key),
                    "grant_revoked_at": None,
                    "revision": 1,
                    "required_revision": 1,
                    "idempotency_key": operation,
                    "receipt_id": str(receipts[-1]),
                }
                print(json.dumps(record), file=evidence)
            print(json.dumps(row), file=trace)

        async with (
            InMemoryTransport(server) as (read, write),
            ClientSession(Capture(read, save), Capture(write, save)) as session,
        ):
            await session.initialize()
            for n in range(count):
                operation = f"stat-{n}"
                result = await session.call_tool("file_size", {"index": n % len(files)})
                if result.is_error or len(receipts) != n + 1 or pending:
                    raise RuntimeError(
                        "expected one observed read and one reply per call"
                    )
    print(
        f"{count} calls over {len(files)} local files in {perf_counter() - start:.4f} s"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path, help="new directory outside the checkout")
    cli.add_argument("--count", type=int, default=10_000)
    args = cli.parse_args()
    asyncio.run(run(args.directory, args.count))
