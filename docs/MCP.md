# REQL MCP Server

REQL exposes bounded repository context and shared engineering work through
stdio or HTTP JSON-RPC. `mcp.tools` owns handlers and schemas; `mcp.server` owns
the standard-library transports. The core system does not require MCP.

Successful tool content is compact JSON text. Formatting preserves field values,
source whitespace and Unicode; clients decode it with a standard JSON parser.
Shared retrieval behavior is documented in [CLI retrieval](CLI.md#retrieval-commands),
and work semantics in [Engineering coordination](COORDINATION.md).

- `reql_tests_for` accepts a `symbol_id` or a project-relative `file`, plus
  `include_candidates` and `limit`. It returns the same associations as the
  Python API.
- `reql_tests_import` accepts `path`, `input`, `storage_path` and
  `confirm: true`. The server hides it and rejects calls in read-only mode.
- `reql_work_context` accepts optional `kinds`. Use `["failure"]` for focused
  active-failure recovery. `reql_work_record` accepts optional
  `fields.failure_evidence` on failure records.
- `reql_project_status` compares project files with the last REQL revision and reports changed paths.
  `query_context` keeps its schema-version-2 envelope and reports stale
  checkout context through the existing freshness field. Graph, explore
  and memory retrieval also report a stale checkout and withhold its results.

## Start the Server

After installing REQL and its dependencies:

```bash
reql-mcp --read-only
reql-mcp --config ./reql.conf --set scan.max_file_size_mb=2 --read-only
```

From a source checkout:

```bash
PYTHONPATH=src python -m mcp.server --read-only
```

On PowerShell:

```powershell
$env:PYTHONPATH = "src"
python -m mcp.server --read-only
```

Generate a Bearer key before you start the HTTP server. Bind to the loopback
address for local access.

```bash
REQL_MCP_API_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(32))')
export REQL_MCP_API_KEY
reql-mcp --transport http --host 127.0.0.1 --port 8765 --read-only
```

`--api-key-env NAME` selects another environment variable; `--api-key` supplies
the key directly. Requests go to `/mcp`; `/health` is the health endpoint.
The `mcp.host` and `mcp.port` settings supply the HTTP address when their flags
are omitted. Explicit CLI flags take precedence.

`initialize` returns the requested protocol version when supported. Otherwise
it offers `2025-11-25`. The server also accepts `2025-06-18` and `2025-03-26`
for its handshake-based tool surface. `serverInfo.version` identifies the REQL
package release. HTTP callers can send their negotiated version in the
`MCP-Protocol-Version` header. Unsupported header values receive HTTP 400.
Binding `0.0.0.0` exposes all interfaces; see [Security notes](#security-notes).

## Tools

| Read tool | Result |
| --- | --- |
| `query_context` | Working set, owners, tests, impact and bounded source spans |
| `query_explore` | Selected dependency views such as owners, callers and serialization paths |
| `query_graph` | Seeds, expanded nodes/edges, source records and graph diagnostics |
| `query_memories` | Ranked memory/source texts |
| `reql_query` | REQL columns, rows capped by the server and diagnostics. Use the CLI for `ACTIVATE`, `COMMUNITIES`, and `HUBS`. |
| `reql_project_status` | Registered project and last-compilation status |
| `reql_work_context` | Focused shared work without opening the canonical project graph |
| `reql_work_overview` | Project direction, workstreams, execution and next steps |

Write tools are available unless the server starts with `--read-only`:

| Write tool | Effect |
| --- | --- |
| `reql_compile_project` | Incrementally compiles a project |
| `reql_hubs` | Calculates and persists hub scores |
| `reql_work_record` | Writes a revision-checked shared record with explicit provenance |
| `reql_work_claim_next` | Atomically assigns ready work or resumes the caller's existing claim |

Read-only mode hides and rejects write tools. The client controls authorization;
the server does not provide an interactive approval step.

`reql_work_claim_next` accepts `storage_path`, `agent_id`, `session_id`, and an
optional exact `workstream`. It returns the assignment, causal work context,
and any file overlaps. Without ready work it returns `blocked` or `no_ready_task`.
Use the same agent and session IDs to retry. Use `query_context` with the returned
task ID for code evidence. To hand off from an MCP-only session, use
`reql_work_record` to record a checkpoint and reopen unfinished claims with
the observed revision, status `open`, and a handoff reason. CLI session finish
handles this automatically for its own claims.

Every tool accepts `storage_path` and optional `config_path`/`config_overrides`.
Configuration uses the same owner and precedence as the CLI; see
[Configuration](CONFIGURATION.md#overrides). Project tools discover `reql.conf`
from their project path upward when no explicit config is supplied.
The server also honors `REQL_CONFIG`, `REQL_CONFIG_OVERRIDES`, `--config` and
repeated `--set` overrides. Work tools use the target project's `workspace`
paths. Work context and overview return all matching records by default.
Pass `limit` to restrict the returned rows.

The server uses the startup `mcp` settings for maximum depth, seed and item
counts, graph nodes and edges, REQL rows and memory text length. `tools/list`
advertises those limits and adjusts advertised defaults when a limit is lower.
The same limits apply to tool execution. Per-request configuration still
controls project behavior within the server's startup limits. The default
query-context budget is `20/3/20` for `top_k`, `max_depth` and `max_items`.
[Configuration options](CONFIGURATION.md#behavior)

Both transports return JSON-RPC parse errors for malformed input, invalid
request or parameter errors for invalid messages and an internal error for
unexpected tool failures. Internal errors retain the request ID and log the
exception locally.

## Codex `config.toml`

```toml
[mcp_servers.reql]
command = "reql-mcp"
args = ["--read-only"]
```

Run the server from an allowed workspace root and pass storage paths explicitly.
Client-specific configuration controls the server's working directory and permissions.

## HTTP JSON-RPC

HTTP uses the same JSON-RPC messages as stdio. POST sends a single message.
Notifications receive an empty HTTP 202 response. GET on the MCP endpoint
returns HTTP 405 because this transport responds with JSON to POST requests.
Set `REQL_MCP_API_KEY` in the client shell to the key used by the server.

```bash
curl -s http://127.0.0.1:8765/mcp \
  -H @- \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"example","version":"1.0"}}}' <<EOF
Authorization: Bearer ${REQL_MCP_API_KEY}
EOF
```

## Claude Desktop

```json
{
  "mcpServers": {
    "reql": {
      "command": "reql-mcp",
      "args": ["--read-only"]
    }
  }
}
```

## Workflow

Compile or refresh through `reql_compile_project` when write tools are enabled
and the operation is authorized by the client:

```json
{
  "tool": "reql_compile_project",
  "arguments": {
    "storage_path": ".reql/memory.reql",
    "path": ".",
    "cache_enabled": true
  }
}
```

Then retrieve the working set:

```json
{
  "tool": "query_context",
  "arguments": {
    "storage_path": ".reql/memory.reql",
    "query": "incremental compilation deleted files",
    "scopes": ["code"]
  }
}
```

`query_context` returns the shared `ContextResult` envelope. Set `include_source`
to `true` with explicit code or test scopes for verified bodies. Use the
returned paths and line ranges for any remaining source reads. Source limits,
statuses and freshness are the [same across Python, CLI and MCP](CLI.md#retrieval-commands).

Request only missing `query_explore` views, such as `owners`, `callers`,
`public_surface`, `serialization_paths`, `docs_mentions`, `structural_duplicates`
or `code`. Use `query_graph` for graph diagnostics and `query_memories` for short
ranked texts. Drill into selected graph records with REQL:

```json
{
  "tool": "reql_query",
  "arguments": {
    "storage_path": ".reql/memory.reql",
    "statement": "FRAGMENTS WHERE relative_path CONTAINS 'compiler' LIMIT 20",
    "limit": 20
  }
}
```

After source changes and checks, refresh the graph with `reql_compile_project`.

Shared work tools use the same record owner as the CLI. `reql_work_record`
requires `kind`, `content`, `agent_id` and `session_id` in addition to storage;
updates carry `record_id` and `expected_revision`. MCP-only clients write
explicit checkpoints at session boundaries. See
[work records](COORDINATION.md#work-records).

## Security Notes

`storage_path`, project `path` and `config_path` must resolve inside an allowed
MCP root. The default root is the server's current working directory.
`REQL_MCP_ALLOWED_ROOTS` accepts an `os.pathsep`-separated list of absolute roots
for servers intentionally exposing more than one workspace or storage directory.
The server provides no shell execution or arbitrary filesystem-operation tool.

HTTP requires a Bearer key. Use trusted networks and TLS or a trusted reverse
proxy before exposing it outside a private network. Prefer `--read-only` for
shared contexts.

MCP bounds user-controlled strings, strips control characters and neutralizes
chat-template delimiters before returning results. Use specific queries and
limits; intentional full graph export belongs to the [CLI](CLI.md#html-and-json-graph-export).
