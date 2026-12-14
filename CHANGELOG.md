# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed
- Platform shares every resource with the organization. `agents.create`, `skills.create` and
  `sources.create` no longer send `scope="private"`: leave `scope` out and the resource is shared
  with the organization. `scope="private"` is rejected by the API (422). `sources.create` has no
  `scope` parameter any more.
- `user_id` is an end-user tag that groups threads and grants no access. Any tag of 1 to 255
  characters is accepted (it used to have to be a Clerk id `user_...`), so you can pass your own
  customer id. A run now uses the access of the member who minted the key, never the tag.
- `AgentOut.owner` is now `key_<id>` for an agent created with a key (it was the Clerk id of the
  member who minted the key). It is for audit only.

### Added
- `threads.list(all_users=True)` lists every thread of the organization instead of only the ones
  tagged with the client's `user_id`.

## [1.4.0] - 2026-12-11

### Added
- Response streaming. `text_deltas=True` on `chat.start`, `chat.send` and `chat.stream` adds
  `events.TextDelta` (`name == "text_delta"`, `data.text`) to the stream: chunks of the reply as
  the model writes it. Off by default. `TextDelta.correlation_id` is the one of the `llm` event of
  its model call, and deltas are never stored in `Message.events`.
- `LiveReply`: feed it the events of a run and read `text`, the text of the model call being
  written. It starts over with each call and clears on `intermediary_update` or a failed call.
  The final reply is still `Message.content`.
- `chat.stream(message_id, last_event_id=...)` resumes a stream after the last event you saw.

## [1.3.0] - 2026-12-02

### Added
- Run cost and duration. `Message.duration_ms` and `Message.cost` (new `MessageCost`: tokens,
  `input_cost`, `output_cost`, `extra_cost`, `total`, all amounts as `Decimal`) are set on
  finished assistant messages and are `None` for a running, failed or older message. A
  cancelled run gets them a few seconds after the cancel call: read the thread again.
  `MessageCost.total` is the amount to bill.
- Events: `LlmStep.data.cost` (new `events.LlmCallCost`) and `LlmStep.data.truncated`,
  `IntermediaryUpdate.data.truncated`, and on `ToolCall.data`: `arguments`, `truncated`,
  `meta_arguments` and `cost` (new `events.ToolCallCost` and `events.CostBreakdownItem`, paid
  tools only). A missing `truncated` is `False`.
- `Result.data.duration_ms` and, on `Result.data.cost`: `cache_read_tokens`,
  `cache_write_tokens`, `extra_cost` and `extra_breakdown`. They stay `None` when an older
  worker did not send them.

### Changed
- Server side, `ToolCall.data.message` on `success` now holds the (bounded) tool output instead
  of `"<tool> run succeeded"`, and `ToolCall.data.error` is always
  `"Unexpected error while running the tool"`. Update code that matched the old strings.
- Release workflow: `actions/upload-artifact` v4 to v6 and `actions/download-artifact` v4 to
  v7 (Node.js 24). Dev dependency `ruff` 0.16.8 to 0.17.6.

### Deprecated
- `events.Cost.cached_tokens`: same value as `cache_read_tokens`, read that one instead.

## [1.2.0] - 2026-11-03

### Added
- `client.sources`: local files to an indexed document source in one call.
  `create(files, name=None)` takes a file path, a folder path (its top-level files) or an
  iterable of file paths, creates a drive, uploads every file through the presigned flow and
  creates a private drag-and-drop source over it (`POST /drives`, `GET /drives/{id}/upload`,
  `POST /drives/upload`, `POST /dc/sources`). `wait_synced(pid, timeout=600, interval=5)` polls
  until `synced` and raises the new `SourceSyncFailed` (carrying `.source`) when the source
  stops elsewhere, or `asyncio.TimeoutError`. `add_files` / `remove_file` upload or delete and
  request a sync when the source accepts one; `list_files`, `download_file`, `list`, `get`
  (list-and-pick: keys have no single-source read), `update(name=)`, and the status verbs
  `start`, `pause`, `sync`, `archive`. A plain `str`, a missing file, duplicate file names or
  more than 50 files raise `InvalidParams` before any upload. New public types `SourceOut`
  (`id` for capabilities, `pid` for paths, `drive_id` property), `FileOut`, `SourceStatus`, `SourceStore`, `Scope`.
- `client.agents`: `list`, `list_models`, `get`, `create`, `update` (partial, `None` clears
  `description`/`instructions`/`capabilities`, a capabilities object is merged key by key),
  `set_models`, `delete`. Reuses `AgentCapabilities` for the wire shape. New public types
  `AgentOut`, `AgentSummaryOut`, `LLMModelSummaryOut`. Legacy `execution_options` and
  `memory_namespace` are not exposed: use `capabilities`. A capability the SDK cannot parse
  (one the API adds later, or a newer shape of a known one) is left out of
  `capabilities` instead of failing the read; sending the agent's capabilities back through
  `update` keeps it, since the API merges them key by key.
- `client.skills`: `list`, `create(file, display_name=, scope=)` (a folder is zipped in
  memory without the entries inside it that start with `.`, and may itself live under a dot
  folder such as `~/.claude/skills`; a `.zip` path or bytes are sent as they are; over 30 MB
  raises `InvalidParams`),
  `update`, `upload_version`, `delete`. Multipart uploads go through the API with the token;
  `AsyncTransport.request` gained `data=`/`files=` for that. New public types `SkillOut`,
  `SkillFrontmatter`, `SkillSource`.
- `client.documents.get(document_id)`: resolves a citation's composite document id to its
  source and file (`DocumentMetadataOut`).
- `client.mcp.list(enabled=True)`: MCP integrations this key can use (`GET /mcp/manifest`).
  `enabled=False` keeps only the ones that are off, `enabled=None` returns every server.
  A server's `name` is the value `McpCapability.connections` stores. New public type
  `McpServerOut`.
- Examples `15_sources.py` to `19_mcp_servers.py`.

### Changed
- `chat.upload_file` shares its bytes-or-path handling with the new resources
  (`cominty_sdk/_uploads.py`). No behaviour change.

## [1.1.0] - 2026-10-16

### Added
- `client.chat.cancel(message_id)`: stops an assistant message that is still being generated
  (`POST /chat/messages/{id}/cancel`) and returns the `Message` with `status` set to
  `cancelled`. It is not idempotent: a message that is no longer running (finished, failed,
  already cancelled, or a user message) raises `APIError` (400), and an unknown message raises
  `NotFoundError`. See `examples/12_cancel_message.py`.
- `client.chat.export(message_id, format="pdf" | "docx")`: renders a message to a document
  (`GET /chat/messages/{id}/export`) and returns the raw bytes. The server sends no file name.
  Any other `format` raises `InvalidParams` locally; a message without content (for instance
  one still running) raises `APIError` (400). New public type `ExportFormat`. See
  `examples/13_export_message.py`.
- `client.chat.upload_file(file, *, filename=None, mimetype=None)`: uploads a file for use in
  `file_ids` and returns the `ConversationFile`. `file` is raw bytes (`filename` required) or
  a `pathlib.Path` (name and mimetype inferred, falling back to `application/octet-stream`).
  A plain `str`, or anything else that is neither bytes nor a path, raises `InvalidParams`
  (a `str` is ambiguous between a path and text). An empty `mimetype` is rejected, and so is a
  file over 500 MiB (the hosted API's limit), before any request. The file is read off the
  event loop and held in memory. It runs the presigned flow (`GET /chat/files/upload`, a
  direct upload to storage, then `POST /chat/files` with the storage ETag as received). A
  storage refusal (a lower limit on another deployment, the daily quota) raises `APIError`
  carrying the storage reason (such as `EntityTooLarge`); so does a storage redirect, which
  is never followed.
- `client.chat.download_file(file_id)`: returns a conversation file's bytes
  (`GET /chat/files/{id}` answers with a presigned URL, which is then fetched). `file_id` is
  percent-encoded in the path, and an empty one raises `ValueError`. Neither call sends the
  Cominty API token to the storage backend, and presigned URL signatures are kept out of error
  messages and out of raw validation errors. See `examples/14_upload_files.py`.

### Changed
- The `ValueError` that `chat.stream()` raises for a malformed message id now names the
  argument (`message_id must be a UUID, got 'x'`). It is still a `ValueError`.

## [1.0.0] - 2026-10-15

### Added
- Capabilities. `chat.start(..., thread_capabilities=AgentCapabilities(...))` overrides some
  of the agent's capabilities for the thread, frozen for its lifetime (not accepted on
  `chat.send`). `message_scope=MessageScope(...)` on `start` and `send` turns a
  capability on or off, or narrows its allowlist, for one message (sent as `message.scope`).
  Every capability is an explicit object with a required activation:
  `WebCapability`, `IndexedDocumentsCapability`, `McpCapability`, `SkillsCapability`,
  `ImageGenerationCapability`, `VideoGenerationCapability`, `MusicGenerationCapability`
  (`"always"`, `"on_request"` or `"never"`; skills take `"always"` or `"never"`). Message
  scopes are `WebScope`, `IndexedDocumentsScope`, `McpScope`, `ImageGenerationScope`,
  `VideoGenerationScope`, `MusicGenerationScope`, each with a required `enabled`. There are no
  shortcuts such as `web=True` or `web="on_request"`. Filters (`source_ids`, `document_ids`,
  `connections`, `include`) default to the new `ALL` (`"*"`, no restriction), which can also be
  passed explicitly; `None`, `[]` and `"*"` inside a list raise `InvalidParams`, and so does a
  filter combined with `"never"` or `enabled=False`.
- `MemoryCapability(activation="always", namespace=...)` / `MemoryCapability(activation="never")`
  in `AgentCapabilities(memory=...)`: sets the thread's memory bag (1 to 128 characters), or
  runs it without memory. Without a `memory` entry, the thread uses the agent's namespace, or
  no memory if the agent has none.
- New exports: `ALL`, `AgentCapabilities`, `MessageScope`, the `*Capability` and `*Scope`
  classes above, and `MemoryCapability`.
- `examples/11_capabilities.py`.

### Removed
- BREAKING: `source_ids`, `document_ids` and `disabled_tools` on `chat.start` / `chat.send`,
  plus `DisablableTool`, `HumanMessage.source_ids/document_ids/disabled_tools`. Migrate to
  `message_scope`:
  `disabled_tools=["web"]` -> `MessageScope(web=WebScope(enabled=False))`;
  `"company_documents"` -> `indexed_documents=IndexedDocumentsScope(enabled=False)`;
  `"mcp:*"` -> `mcp=McpScope(enabled=False)`;
  `"mcp:notion"` -> `mcp=McpScope(enabled=True, connections=[<connections to keep>])`;
  `source_ids=[101]` -> `indexed_documents=IndexedDocumentsScope(enabled=True, source_ids=[101])`;
  `document_ids=[...]` -> `IndexedDocumentsScope(enabled=True, document_ids=[...])`.
- BREAKING: `memory_namespace` on `chat.start`, and `StartChatOptions.memory_namespace`. The
  memory bag is now a capability, like the others. Migrate:
  `memory_namespace="support-bot"` ->
  `thread_capabilities=AgentCapabilities(memory=MemoryCapability(activation="always", namespace="support-bot"))`.

## [0.5.0] - 2026-10-07

### Added
- `chat.start(..., max_steps=...)` and `chat.send(..., max_steps=...)`: cap the
  agent's tool rounds for that one message (integer `>= 1`). The cap is per
  message, not per thread: a follow-up that leaves it unset runs with the server
  default (60 today, subject to change). Leaving it unset, or passing the new
  `SERVER_DEFAULT` sentinel, omits the field from the request. There is no
  "unlimited": `None`, integers below 1, floats, bools, and strings raise
  `InvalidParams` locally. Reaching the cap is not an error: the reply ends with
  `status="success"` and asks whether to continue, with no flag to detect it.
  New exports `SERVER_DEFAULT` and the `MaxSteps` alias. See
  `examples/10_max_steps.py`. Routines (which also accept `max_steps` server-side)
  are not exposed by this SDK.
- `Message.agent`: the agent that handled that message (`Agent | Literal["ARCHIVED"] | None`;
  `"ARCHIVED"` if the original agent has since been deleted). `Message.error_code`: set when
  the message failed for a known reason (e.g. `"budget_exhausted"`), typed as a plain `str`
  since the API adds new codes over time. `ThreadSummary.inception`: `"conversational"` or
  `"routine"`, exposed as the new `ThreadInception` enum.
- `client.memory`: full async CRUD for memory files, scoped to a
  caller-chosen **namespace** (a bag name, at most 128 characters, never
  trimmed): `list(namespace=None)`, `list_namespaces()`, `create()`, `get()`,
  `update()`, `delete()` (`GET/POST /memory`, `GET /memory/namespaces`,
  `GET/PUT/DELETE /memory/file`). `namespace` is required on `create()`,
  `get()`, `update()`, and `delete()`; optional on `list()` (omit it to list
  every bag). There is no call to create a namespace: the first `create()`
  against a new name brings that bag into existence. New models
  `MemoryFileCreate`, `MemoryFileUpdate`, `MemoryFileOut`,
  `MemoryFileSummaryOut` (the last two now carry `namespace`). `update()` is a
  partial update: pass only the fields you want to change; the API does not
  support clearing `content`/`purpose` once set (a `null` is silently ignored
  server-side), so passing `content=None`/`purpose=None` raises
  `InvalidParams` locally instead of sending a request that looks like it
  succeeded but did nothing. `path` may have at most one folder segment
  (`"folder/file.md"`, not `"a/b/file.md"`): checked locally, also raising
  `InvalidParams`, since the API only enforces this after a round trip.
  `content` may be an empty string (no minimum length). Guards against
  concurrent writes via an opaque `version` token, raising `ConflictError`
  (409) on a stale value: a malformed `version` raises `APIError` (422)
  instead. `delete()` is not idempotent: deleting an already-deleted path
  raises `NotFoundError` (404). See `examples/09_memory.py`.
- `chat.start(..., memory_namespace=...)`: attaches the new thread to a
  memory bag, frozen for the thread's lifetime. Omit it to run with no
  memory tools, unless the agent has its own namespace set. Not accepted on
  `chat.send`: a follow-up cannot change a thread's namespace.
- `uv run invoke code.format|code.check|code.test|code.all`: the day-to-day
  dev loop (ruff format, ruff check + pyright, pytest with the same
  `--cov-fail-under=100` floor as CI, or all three in order).
- `uv run invoke release --patch|--minor|--major|--version X.Y.Z`: a dev-only
  task that bumps `pyproject.toml`, regenerates `uv.lock`, runs the lint/
  type-check/test/build gate, then creates one release commit and one
  annotated `vX.Y.Z` tag. Prints a plan and asks for confirmation before
  writing any file, and again before committing and tagging (`--yes` skips
  both). Never pushes or creates the GitHub Release; prints the exact next
  commands instead. See `AGENTS.md` §12.4.

### Changed
- `__version__` is now resolved at runtime from installed package metadata
  (`importlib.metadata.version("cominty-sdk")`) instead of the removed
  `src/cominty_sdk/_version.py`. Falls back to `"unknown"` when the package
  isn't installed (e.g. a raw source checkout). The single source of truth
  for the version is now `pyproject.toml`'s `[project] version`.
- `uv run invoke clean` now also removes tool caches (`__pycache__`,
  `.pytest_cache`, `.ruff_cache`, `.mypy_cache`, `.pyright`, `htmlcov`,
  `.coverage*`), not just build artifacts.

### Removed
- `ThreadSummary.agent` (and `Thread.agent`, since `Thread` extends it): the API no longer
  returns an agent on the thread itself. Use `Message.agent` on each message instead.

## [0.4.0] - 2026-06-30

### Added
- `client.threads`: `list()`, `get()`, `update()` and `archive()` to manage
  existing threads. New `UpdateThreadParams` export.
- `chat.send(thread_id, message=..., agent_id=...)`: send a follow-up message
  in an existing thread, for example to answer an agent's question.
- `StartedChat.questions()` / `AssistantRun.questions()`: the clarifying
  questions the agent is asking, if any.
- `AsyncCominty(user_id=...)` and `client.user_id`. The end-user id can also be
  set with `COMINTY_USER_ID`.
- `RateLimitError.scope` (`"organization"`, `"user"` or `"concurrency"`) and
  `RateLimitError.retry_after`, with a clearer error message saying which limit
  was hit.
- Runnable scripts in `examples/` (streaming, follow-ups, threads, custom agent,
  MCP).

### Changed
- **Breaking:** `user_id` is now required on the client (argument or
  `COMINTY_USER_ID`) and is no longer a parameter of `chat.start()`.
- Fixed `RateLimitError` handling of 429 responses and adjusted response models
  to the shapes the API actually returns.

## [0.3.0] - 2026-06-29

### Changed
- **Breaking:** v1 redesign with a new module layout. `client.chat.start()`
  returns a `StartedChat` handle and `client.chat.stream()` an `AssistantRun`,
  both streamable. Added the `events` module and the typed exception hierarchy
  (`InvalidParams`, `StreamInterrupted`, and so on).
- **Breaking:** the minimum Python version is lowered from 3.11 to 3.9.
- Toolchain moved to pyright (instead of mypy), `invoke` tasks, and the
  `AGENTS.md` coding guide.

### Removed
- The `agents`, `files`, `messages`, `usage` and `api_tokens` resources of the
  0.1/0.2 client, as well as the retry helper.

### CI
- PyPI release workflow (Trusted Publishing) and `invoke` build/publish tasks.

## [0.2.0] - 2026-06-19

### Added
- `agents.create()` (`POST /agents`) and `agents.update()` (`PUT /agents/{id}`)
  to manage org agents with an API key, no Clerk session required.

## [0.1.1] - 2026-06-18

### Added
- `agents.list()` (`GET /agents`) with fallback discovery (`list_discovered()`).
- `py.typed` marker so downstream type checkers see the SDK's types.
- Tag-driven release pipeline publishing to TestPyPI (pre-release tags) and
  PyPI (final tags) via Trusted Publishing (OIDC).

### Changed
- Fixed API-key authentication mode and end-user id handling.

> **Correction (2026-07-24):** an earlier revision of this entry claimed
> `__version__` was already sourced from package metadata as of 0.1.1. That
> was inaccurate: the SDK still hard-coded the version via
> `src/cominty_sdk/_version.py` at the time. The actual switch to
> `importlib.metadata` ships in 0.5.0 above.

### Docs
- Setup now points to [platform.cominty.ai](https://platform.cominty.ai) for
  creating API keys and finding agent ids.

## [0.1.0]

### Added
- Initial async client `AsyncCominty` covering threads, chat, messages
  (send/stream/export/cancel), files (upload/download), usage, and API tokens.

[Unreleased]: https://github.com/cominty/python-sdk/compare/v1.4.0...HEAD
[1.4.0]: https://github.com/cominty/python-sdk/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/cominty/python-sdk/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/cominty/python-sdk/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/cominty/python-sdk/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/cominty/python-sdk/compare/v0.5.0...v1.0.0
[0.5.0]: https://github.com/cominty/python-sdk/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/cominty/python-sdk/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/cominty/python-sdk/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/cominty/python-sdk/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/cominty/python-sdk/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/cominty/python-sdk/releases/tag/v0.1.0