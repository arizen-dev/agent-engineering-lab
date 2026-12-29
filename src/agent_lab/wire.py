"""Correlate one connection or Responses item stream without running any tool."""

from dataclasses import dataclass


def label(value):
    return (
        isinstance(value, str)
        and value.isprintable()
        and value.strip() == value
        and bool(value)
    )


def identifier(value, protocol):
    if label(value) or (protocol == "mcp" and type(value) is int):
        return value
    raise ValueError("invalid or missing correlation ID")


@dataclass
class Call:
    name: str
    outcome: str | None = None


def mcp(row):
    if row.get("jsonrpc") != "2.0":
        raise ValueError("expected MCP JSON-RPC 2.0")
    call_id = identifier(row.get("id"), "mcp")
    if len({"method", "result", "error"}.intersection(row)) != 1:
        raise ValueError("ambiguous request or response")
    if "method" in row:
        params = row.get("params")
        if (
            row["method"] != "tools/call"
            or not isinstance(params, dict)
            or not isinstance(params.get("arguments", {}), dict)
        ):
            raise ValueError("export only tools/call requests and their replies")
        return call_id, "request", params.get("name")
    if "error" in row:
        err = row["error"]
        if (
            not isinstance(err, dict)
            or type(err.get("code")) is not int
            or not isinstance(err.get("message"), str)
        ):
            raise ValueError("malformed MCP error")
        return call_id, "error", None
    data = row["result"]
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("content"), list)
        or type(data.get("isError", False)) is not bool
    ):
        raise ValueError("malformed MCP tool result")
    return call_id, "error" if data.get("isError") else "ok", None


def response_item(row):
    call_id = identifier(row.get("call_id"), "openai")
    if (
        row.get("status", "completed") != "completed"
        or row.get("namespace") is not None
    ):
        raise ValueError("expected completed, unnamespaced function items")
    if row.get("type") == "function_call" and isinstance(row.get("arguments"), str):
        return call_id, "request", row.get("name")
    if row.get("type") == "function_call_output" and isinstance(
        row.get("output"), (str, list)
    ):
        return call_id, "ok", row.get("name")
    raise ValueError("expected function_call or function_call_output")


def project(messages, protocol, evidence, gaps):
    """Keep request order even when replies arrive in another order."""
    parse = mcp if protocol == "mcp" else response_item
    calls = {}
    for message in messages:
        key, kind, name = parse(message)
        if kind == "request":
            if key in calls or not label(name):
                raise ValueError("ambiguous request ID or tool")
            calls[key] = Call(name)
        elif key not in calls or calls[key].outcome is not None:
            raise ValueError("unmatched or repeated reply")
        elif name is not None and name != calls[key].name:
            raise ValueError("reply belongs to a different tool")
        else:
            calls[key].outcome = kind

    records = {}
    for row in evidence:
        key = identifier(row.get("call_id"), protocol)
        if key in records or key not in calls or row.get("tool") != calls[key].name:
            raise ValueError("ambiguous or unmatched application evidence")
        records[key] = row
    replies = sum(c.outcome is not None for c in calls.values())
    print(
        f"Requests {len(calls)} | replies {replies} | application records {len(records)}"
    )

    for step, (key, call) in enumerate(calls.items(), 1):
        row = dict(records.get(key, {}))
        if call.outcome is None:
            if protocol == "openai" and not row:
                # A model proposal alone cannot consume an execution budget.
                gaps.setdefault("verify dispatch of unmatched proposal", step)
                continue
            if row.get("status") != "timeout":
                gaps.setdefault("unmatched request, check outcome", step)
        # Arguments, returned text and transport IDs are never authority or receipts.
        row.update(step=step, tool=call.name, status=call.outcome or row.get("status"))
        yield row
