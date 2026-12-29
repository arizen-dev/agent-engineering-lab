"""Correlate one connection or Responses item stream without running any tool."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime


def instant(value):
    """Compare offset-aware timestamps without silently rounding subsecond boundaries."""
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)",
        value,
        re.ASCII,
    ):
        raise ValueError("expected an ISO timestamp with seconds and UTC offset")
    try:
        return datetime.fromisoformat(value).astimezone(UTC)
    except (ValueError, OverflowError):
        raise ValueError("invalid timestamp") from None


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


def graph_event(row):
    # Filter astream_events v2 to tools before export. Nested runs have separate IDs.
    key = identifier(row.get("run_id"), "langgraph")
    name, data = row.get("name"), row.get("data")
    if not label(name) or not isinstance(data, dict):
        raise ValueError("invalid LangGraph tool event")
    if row.get("event") == "on_tool_start" and "input" in data:
        return key, "request", name
    if row.get("event") == "on_tool_end" and "output" in data:
        output = data["output"]
        failed = isinstance(output, dict) and output.get("status") == "error"
        return key, "error" if failed else "ok", name
    raise ValueError("expected LangGraph tool start or end")


def function_spans(messages):
    trace = previous = None
    for span in messages:
        data = span.get("span_data")
        if (
            span.get("object") != "trace.span"
            or not isinstance(data, dict)
            or data.get("type") != "function"
            or not label(span.get("trace_id"))
            or (trace is not None and trace != span["trace_id"])
        ):
            raise ValueError("expected function spans from one Agents SDK trace")
        trace = span["trace_id"]
        key = identifier(span.get("id"), "agents")
        start = instant(span.get("started_at"))
        if previous is not None and start < previous:
            raise ValueError("export function spans in start order")
        previous = start
        yield key, "request", data.get("name")
        if span.get("ended_at") is not None:
            if instant(span["ended_at"]) < start:
                raise ValueError("function span ends before it starts")
            yield (
                key,
                "error" if span.get("error") is not None else "ok",
                data.get("name"),
            )


def project(messages, protocol, evidence, gaps):
    """Keep request order even when replies arrive in another order."""
    if protocol == "agents":
        events = function_spans(messages)
    else:
        parse = {"mcp": mcp, "openai": response_item, "langgraph": graph_event}[
            protocol
        ]
        events = map(parse, messages)
    calls = {}
    for key, kind, name in events:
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
