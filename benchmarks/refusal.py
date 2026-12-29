"""Exercise a real in-memory MCP tool with no provider, shell or network."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, types
from mcp.client._memory import InMemoryTransport
from mcp.server import MCPServer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from breaker import attempt, observe, start


async def run(source, directory):
    request = start(source, directory)
    granted = True
    server = MCPServer("measurement")

    @server.tool(structured_output=False)
    async def record(request: dict) -> types.CallToolResult:
        """Record the host-selected file only if this operation is approved."""
        status, _ = attempt(directory, source, request, granted)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=status)],
            isError=status != "CONFIRMED",
        )

    async with (
        InMemoryTransport(server) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        for case, granted, payload, expected, attempts in (
            ("override", True, {**request, "granted": True}, "REFUSED", 0),
            ("authorized", True, request, "CONFIRMED", 1),
            ("revoked", False, request, "REFUSED", 1),
            ("restored", True, request, "CONFIRMED", 2),
            ("over-budget", True, request, "LIMIT", 2),
        ):
            reply = await session.call_tool("record", {"request": payload})
            counts = observe(directory)
            if (
                reply.is_error != (expected != "CONFIRMED")
                or len(reply.content) != 1
                or reply.content[0].text != expected
                or reply.structured_content is not None
                or counts != {"attempts": attempts, "writes": min(attempts, 1)}
            ):
                raise RuntimeError(
                    f"unexpected MCP result or receiver state for {case}"
                )
            print(
                json.dumps(
                    {
                        "case": case,
                        "error": reply.is_error,
                        "status": expected,
                        **counts,
                    }
                )
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    asyncio.run(run(args.source, args.directory))
