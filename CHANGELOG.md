# Changes

## Unreleased · v0.6 candidate

Audit OpenAI Agents SDK function spans and LangGraph tool events alongside MCP JSON-RPC and Responses items. Use `--html NEW_FILE` for a script-free, filterable replay of the decision. An error on a tool span describes its outcome. It does not settle whether a write committed.

### Migration from v0.5

Existing native, MCP and Responses commands still work. Keep `--format openai` for Responses. Choose `--format agents` for function spans and join application evidence by span ID. For `--format langgraph`, join by the tool run ID. Filter one trace before export and preserve start order. These formats count tool entries. Check the [input contract](ARCHITECTURE.md#read-one-connection) before comparing budgets.

Run `agent-lab audit examples/return.jsonl --budget 2 --html retry.html` from the checkout. Expect exit 1 for the revoked retry. Open the file offline. Use the original evidence for re-audit. The page omits private payloads and cannot reconstruct them.
