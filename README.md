# Cominty Python SDK

[![PyPI](https://img.shields.io/pypi/v/cominty-sdk.svg)](https://pypi.org/project/cominty-sdk/)
[![Python versions](https://img.shields.io/pypi/pyversions/cominty-sdk.svg)](https://pypi.org/project/cominty-sdk/)
[![CI](https://github.com/cominty/python-sdk/actions/workflows/ci.yml/badge.svg)](https://github.com/cominty/python-sdk/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Official async Python client for the Cominty managed agent chat API.

Start a conversation with an agent, stream its progress live, manage threads, and set
up agents, skills and indexed sources with a small, fully-typed surface that's the same on Python 3.9 through 3.13.

```python
import asyncio
from cominty_sdk import AsyncCominty


async def main() -> None:
    async with AsyncCominty() as client:  # reads COMINTY_API_KEY + COMINTY_USER_ID
        run = await client.chat.start(
            agent_id="__cominty_agents::agent.chat", message="What is Cominty?"
        )
        print(await run.text())


asyncio.run(main())
```

- **Async-first**, built on `httpx`.
- **Fully typed**: ships `py.typed`; strict-checked with pyright. Pydantic models everywhere.
- **One handle for streaming *and* awaiting**: iterate a run for live progress
  events, or just `await run.text()` for the final answer.
- **Fail-fast validation**: bad parameters raise locally, before any request.
- **Typed errors**: every failure is a `ComintyError` subclass.

---

## Requirements

- **Python 3.9+**
- A Cominty API key and your user id (see [Authentication](#authentication))

## Installation

```bash
pip install cominty-sdk
# or
uv add cominty-sdk
```

## Authentication

You need two things, both from [platform.cominty.ai](https://platform.cominty.ai):

1. **API key** → [platform.cominty.ai/api-keys](https://platform.cominty.ai/api-keys) (shown once: copy it).
2. **Your user id** → avatar (top right) → **Profile**. It looks like `user_31HPTBuBvX20xlQNAbvxjOxPbKB`.

The user id identifies the end user every request acts on behalf of. It's set
**once on the client** (or via `COMINTY_USER_ID`) and applied to every call.

The simplest setup is environment variables:

```bash
export COMINTY_API_KEY="<your API key>"
export COMINTY_USER_ID="user_..."
```

```python
async with AsyncCominty() as client:  # picks both up from the environment
    ...
```

…or pass them explicitly (explicit arguments win over the environment):

```python
client = AsyncCominty(api_token="<your API key>", user_id="user_...")
```

A malformed `user_id` is rejected at construction, not as a server error later.

### Picking an agent

`chat.start` takes an `agent_id`. Browse your agents and copy an id at
[platform.cominty.ai/agents](https://platform.cominty.ai/agents): they look
like `__cominty_agents::agent.chat`.

## Quick start

Every conversation starts with `chat.start`, which returns a **run**: a handle
to the assistant's in-progress reply. From there, pick the style you need.

### Just get the answer

```python
run = await client.chat.start(agent_id=AGENT_ID, message="Give me one fun fact.")
print(await run.text())  # blocks until the agent finishes
```

`await run.result()` gives the full `Message` (status, files, structured output,
questions). `text()` is shorthand for `result().content`.

### Stream progress events

Iterating a run yields **progress events** (tool calls, LLM steps, the result
event) as they happen. The finished reply is captured for you; to see it as it is
written, see the next section.

```python
from cominty_sdk import events

run = await client.chat.start(agent_id=AGENT_ID, message="Research X and summarize.")

async for event in run:
    if isinstance(event, events.ToolCall):
        print(f"tool {event.data.name} -> {event.status}")
    elif isinstance(event, events.LlmStep):
        print(f"llm  {event.data.description}")
    elif isinstance(event, events.Result):
        print(f"cost {event.data.cost.total} in {event.data.duration_ms} ms")

print("FINAL:", await run.text())  # available after the stream drains
```

Tool calls carry what they received and returned: `ToolCall.data.arguments` on
`running`, `ToolCall.data.message` (the output) on `success`. Both are bounded
before they reach you: check `data.truncated` to know whether you see the full
content. Paid tools (image, video, music) also carry `data.cost`.

### Stream the reply as it is written

Pass `text_deltas=True` to `chat.start`, `chat.send` or `chat.stream` and the stream
also carries `TextDelta` events: chunks of the reply, sent at most every 250 ms per
model call. They are off by default.

Not every chunk ends up in the reply: a model call can fail after it started writing,
and a model can write a few words before it calls a tool. `LiveReply` keeps only the
text of the call being written and drops the rest: feed it every event and read `text`
(`""` while nothing is being written).

```python
from cominty_sdk import LiveReply, events

run = await client.chat.start(agent_id=AGENT_ID, message="Explain X.", text_deltas=True)

live = LiveReply()
async for event in run:
    live.apply(event)
    if isinstance(event, events.TextDelta):
        print(live.text)

print(await run.text())  # the reply itself, once the run is over
```

`TextDelta.correlation_id` is the one of the `llm` event of the call the text comes
from. Deltas are never stored: a finished message has none in `Message.events`.

To resume a stream after a disconnect, pass the `id` of the last event you received:

```python
run = client.chat.stream(message_id, last_event_id=last_id, text_deltas=True)
```

Deltas you already saw are not sent again.

### Read the cost of a run

The finished message holds the cost and the duration of the run. Amounts are
`Decimal`, never `float`.

```python
message = await run.result()
if message.cost is not None:
    print(message.cost.total, message.duration_ms)  # `total` is the amount to bill
```

`cost` and `duration_ms` are `None` while a message is running, when it failed,
and on messages created before this feature. A cancelled run gets them a few
seconds after `chat.cancel`: read the thread again to see them.

> A run's stream is single-use: iterate it **or** await its result: the result
> is cached, so calling `text()`/`result()` after iterating is free.

### Continue the conversation

`chat.send(thread_id, ...)` is the mirror of `start` for an existing thread:
same streamable run. The agent keeps the thread's context.

```python
first = await client.chat.start(agent_id=AGENT_ID, message="Pick a language.")
await first.text()

second = await client.chat.send(
    first.thread.id,
    message="Now show hello-world in it.",
)
print(await second.text())
```

`agent_id` is optional on a follow-up. Without it, the thread goes on with its agent,
capabilities and memory. Passing the thread's own agent does the same. Passing another agent
hands the thread over to it: the thread then has that agent's capabilities and memory.

### Answer the agent's questions

When an agent needs more input, it ends its turn with clarifying **questions**
(a `prompt` plus suggested `options`) instead of a final answer. Read them, then
answer with a normal follow-up:

```python
run = await client.chat.start(agent_id=AGENT_ID, message="Book me a room.")
await run.text()

for q in await run.questions():
    print(q.prompt, q.options)

# answer = the chosen option (or free text)
reply = await client.chat.send(run.thread.id, message="Tomorrow 10am")
print(await reply.text())
```

### Cap the agent's tool rounds

`max_steps` limits how many tool rounds (web search, file write, ...) the agent
may run for **one message**. Reaching it is not an error: the agent stops using
tools, recaps, and asks whether to continue, and the message ends with
`status="success"`. Continue with a normal follow-up.

```python
run = await client.chat.start(
    agent_id=AGENT_ID, message="Research X, then write it up.", max_steps=5
)
await run.text()

# The cap is per message: pass it again to keep it. Leaving it out runs with
# the server default (60 today).
reply = await client.chat.send(run.thread.id, message="Yes, continue.", max_steps=10)
print(await reply.text())
```

Leave `max_steps` unset (or pass `SERVER_DEFAULT`) to omit it from the request.
There is no "unlimited": `None` and integers below 1 raise `InvalidParams`. No
field tells you the cap was hit, and the reply wording is model-written, so don't
parse it. See [`examples/10_max_steps.py`](examples/10_max_steps.py).

### Stop a message

`chat.cancel(message_id)` stops an assistant message that is still being generated
and returns it with `status` set to `cancelled`. It takes effect immediately, and
what the agent produced so far stays in `events`.

```python
run = await client.chat.start(agent_id=AGENT_ID, message="Write a very long report.")

async with run:  # closes the event stream when we leave the block
    async for event in run:
        if user_clicked_stop():
            message = await client.chat.cancel(run.message_id)
            print(message.status)  # MessageStatus.cancelled
            break
```

Cancelling is not idempotent: a message that already finished, failed, or was
already cancelled raises `APIError` (status 400, `"Message is not live"`), so a
"stop" button should treat that error as "too late". An unknown message raises
`NotFoundError`. See [`examples/12_cancel_message.py`](examples/12_cancel_message.py).

### Export a message as a document

`chat.export(message_id, format=...)` renders a finished message to a file and
returns its bytes. `format` is `"pdf"` or `"docx"` (any other value raises
`InvalidParams` before a request is sent).

```python
from pathlib import Path

run = await client.chat.start(agent_id=AGENT_ID, message="Write a short product brief.")
reply = await run.result()

pdf = await client.chat.export(reply.id, format="pdf")
Path("brief.pdf").write_bytes(pdf)
```

The server sends no file name, so pick one when you write the bytes. A message
without content (for instance one still running) raises `APIError` (status 400,
`"Message has no content"`). See
[`examples/13_export_message.py`](examples/13_export_message.py).

### Give the agent files

`chat.upload_file` registers a file, and its `id` goes in `file_ids` (5 files per message at
most). Pass raw bytes (then `filename` is required) or a `pathlib.Path` (the name and the
mimetype are inferred from it, and both can still be overridden).

```python
from pathlib import Path

report = await client.chat.upload_file(Path("q3-report.pdf"))
data = await client.chat.upload_file(b"a,b\n1,2\n", filename="data.csv")

run = await client.chat.start(
    agent_id=AGENT_ID, message="Compare these two files.", file_ids=[report.id, data.id]
)
reply = await run.result()

# Download any conversation file by id, including the ones the agent produced.
# Keep only the last path segment: file names are not under your control.
for file in reply.files:
    Path(Path(file.name).name).write_bytes(await client.chat.download_file(file.id))
```

A plain `str` is rejected (`InvalidParams`): it would be ambiguous between a path and text, so
wrap a path in `Path(...)`. The bytes go straight to the storage backend through a presigned
URL: your API key is only ever sent to the Cominty API. A file is at most 500 MiB: a bigger one
raises `InvalidParams` before anything is sent. The server also caps the number of uploads per
day per organization, and another deployment may set a lower size limit; such a refusal raises
`APIError` with the storage reason (for instance `EntityTooLarge`). The API has no way to delete or list uploaded files.
Files are held in memory, in both directions. Error messages never show a presigned URL's
signature, but `httpx` itself logs full request URLs at `INFO`: keep its logger at `WARNING`.
See [`examples/14_upload_files.py`](examples/14_upload_files.py).

### Manage threads

`client.threads` is scoped to the client's `user_id` automatically.

```python
# List & search the user's conversations (summaries: no messages)
for t in await client.threads.list(limit=20):
    print(t.created_at, t.name, t.id)

await client.threads.list(terms=["invoice"])  # free-text search
await client.threads.list(limit=10, page=1)  # paginate (zero-based)

# Load one thread's full history
thread = await client.threads.get(thread_id)
print(len(thread.messages))

# Partial update: only the fields you pass change (returns a ThreadSummary)
await client.threads.update(thread_id, name="Renamed", starred=True)

# Archive (soft-delete)
await client.threads.archive(thread_id)
```

### Memory files

`client.memory` stores files an agent can read back later, scoped to a
**namespace**: a bag name you choose. There's no call to create a namespace;
the first `create()` against a new name brings that bag into existence.

```python
# Create a file. namespace is required on every call below.
file = await client.memory.create(
    path="tone.md", namespace="support-bot", purpose="writing style", content="Keep it casual."
)

# List files in one bag (summaries: no content). Omit namespace to list
# every bag visible to this API key.
for f in await client.memory.list(namespace="support-bot"):
    print(f.path, f.purpose, f.version)

# List every namespace that already has at least one file.
await client.memory.list_namespaces()

# Read one file's content
file = await client.memory.get("tone.md", namespace="support-bot")

# Partial update: only the fields you pass change. `version` guards against
# overwriting a concurrent change: pass back the value from your last read,
# and a stale one raises ConflictError (409).
file = await client.memory.update(
    "tone.md", namespace="support-bot", version=file.version, content="Keep it upbeat."
)

# Delete
await client.memory.delete("tone.md", namespace="support-bot")
```

`version` is an opaque token: never parse or compare it, just round-trip
whatever the API last gave you.

There's currently no way to clear `content` or `purpose` once set: the API
ignores an explicit `null` (leaves the existing value untouched), so
`memory.update(..., content=None)` raises `InvalidParams` locally rather than
sending a request that looks like it succeeded but did nothing.

A few other things worth knowing:
- `namespace` may be at most 128 characters. It's never trimmed: an empty or
  whitespace-only value is sent to the API exactly as given.
- `path` may have at most one folder segment: `"preferences/tone.md"` is
  fine, `"a/b/tone.md"` isn't (raises `InvalidParams` locally).
- `content` may be an empty string; there's no minimum length.
- `memory.delete()` is not idempotent: deleting an already-deleted path
  raises `NotFoundError`, not a repeated success.
- A thread is attached to a bag with `MemoryCapability` in `chat.start(thread_capabilities=...)`;
  the thread keeps the bag until another agent takes it over (see [Capabilities](#capabilities)).

### Index local files for an agent

`client.sources` turns files on disk into a searchable document source in one call. Pass a
file, a folder (its top-level files), or a list of files. The SDK creates the drive, uploads
every file with a presigned URL (your API key never reaches the storage backend), creates a
private drag-and-drop source over it, and the first sync starts.

```python
from pathlib import Path

source = await client.sources.create(Path("./knowledge"), name="Product docs")
source = await client.sources.wait_synced(source.pid)  # polls until status == "synced"

# Give an agent access: capabilities take the numeric `id`, every method takes `pid`.
# (source.drive_id names the drive behind it; you never need it.)
agent = await client.agents.create(
    name="Docs assistant",
    capabilities=AgentCapabilities(
        indexed_documents=IndexedDocumentsCapability(activation="always", source_ids=[source.id])
    ),
)

# Add or remove files later: the source is re-synced for you.
await client.sources.add_files(source.pid, [Path("faq.md"), Path("pricing.pdf")])
for f in await client.sources.list_files(source.pid):
    print(f.name, f.size)
await client.sources.remove_file(source.pid, f.id)

await client.sources.pause(source.pid)  # ... start(), sync(), archive()
```

A source holds at most 50 files, checked before the first upload. `wait_synced` raises
`SourceSyncFailed` (with `.source`) if the source stops in `error`, `paused`, `archived`
or `daily_quota_reached`, and `asyncio.TimeoutError` after `timeout` seconds (600 by default).

> **Known limitation.** Sources created with an API key are private to the admin who minted
> the key. A chat that searches them must use that admin's Clerk id as the client's `user_id`:
> it is `agent.owner` on any agent the key created. With another `user_id`, the agent's
> document tool reports no authorized source.

### Agents

`client.agents` lists the agents a key can use (built-in Cominty agents, organization agents,
and the key owner's own) and manages custom ones.

```python
for a in await client.agents.list():
    print(a.id, a.name, a.managed, a.scope)

models = await client.agents.list_models()  # selectable model catalog

agent = await client.agents.create(
    name="Support",
    instructions="Answer from the docs. Be brief.",
    scope="organization",  # default "private"
    capabilities=AgentCapabilities(web=WebCapability(activation="never")),
    model_ids=[models[0].id],  # failover chain; omit for the default
)

# Partial update: only the arguments you pass are sent. None clears description,
# instructions or capabilities; a capabilities object is merged key by key.
agent = await client.agents.update(agent.id, instructions=None, capabilities=None)
agent = await client.agents.set_models(agent.id, model_ids=[models[1].id, models[0].id])
await client.agents.delete(agent.id)  # permanent
```

### Skills

A skill is a folder with a `SKILL.md` (YAML frontmatter per the
[agentskills.io](https://agentskills.io/specification) specification) plus any supporting
files. `client.skills.create` zips a folder in memory; a `.zip` path or raw bytes are sent
as they are.

```python
skill = await client.skills.create(Path("./skills/release-notes"), display_name="Release notes")
print(skill.frontmatter.name, skill.source)  # parsed by the server; "custom"

# Give it to an agent
await client.agents.update(
    agent.id,
    capabilities=AgentCapabilities(
        skills=SkillsCapability(activation="always", include=[skill.id])
    ),
)

await client.skills.update(skill.id, active=False)  # or display_name=, scope=
await client.skills.upload_version(skill.id, Path("./skills/release-notes"))  # becomes default
await client.skills.delete(skill.id)  # permanent, every version
```

Frontmatter and zip-layout errors come back from the server as `APIError` (422) with the
reason. Two `upload_version` calls on the same skill within one second collide: space them out.

### Documents

Agent citations carry a composite document id. `client.documents.get(document_id)` resolves it
to its source (`source_pid`, `source_type`) and file (`document_name`, `document_mime_type`).

### MCP servers

`client.mcp.list()` reads `GET /mcp/manifest`: the MCP integrations this key can use.
A server's `name` is what `McpCapability.connections` and `McpScope.connections` store.
The endpoint returns every server; `enabled` filters on `is_enabled` in the SDK.

```python
servers = await client.mcp.list()  # turned on for this key
for server in servers:
    print(server.title, server.name, server.requires_oauth_connect)

everything = await client.mcp.list(enabled=None)  # disabled ones too
off = await client.mcp.list(enabled=False)

agent = await client.agents.create(
    name="Linear helper",
    capabilities=AgentCapabilities(
        mcp=McpCapability(
            activation="always",
            connections=[server.name for server in servers],
        ),
    ),
)
```

`title` and `description` are what to show. Pass `enabled=None` to see servers this key
has not turned on, and leave those out of `connections`. Optional fields
(`connection_status`, `icon_uri`, `mcp_url`, `owner_id`, `created_at`, `updated_at`)
are `None` when the API omits them.

### Capabilities

A capability is something the agent may use: `web`, `indexed_documents`, `mcp`, `skills`,
`image_generation`, `video_generation`, `music_generation`, plus `memory`. Each one is an
explicit object, and the keyword name tells you the scope:

```python
from cominty_sdk import (
    ALL,
    AgentCapabilities,
    ImageGenerationCapability,
    ImageGenerationScope,
    IndexedDocumentsCapability,
    IndexedDocumentsScope,
    McpCapability,
    McpScope,
    MemoryCapability,
    MessageScope,
    SkillsCapability,
    WebCapability,
    WebScope,
)

run = await client.chat.start(
    agent_id=AGENT_ID,
    message="Summarize every board deck",
    thread_capabilities=AgentCapabilities(  # for the thread, start only
        web=WebCapability(activation="always"),
        # document_ids omitted: defaults to ALL
        indexed_documents=IndexedDocumentsCapability(activation="always", source_ids=[101]),
        # explicit ALL, same as omitting connections
        mcp=McpCapability(activation="on_request", connections=ALL),
        skills=SkillsCapability(activation="always"),
        image_generation=ImageGenerationCapability(activation="on_request"),
        memory=MemoryCapability(activation="always", namespace="support-bot"),
    ),
    message_scope=MessageScope(  # this message only
        image_generation=ImageGenerationScope(enabled=True)
    ),
)

await client.chat.send(
    run.thread.id,
    message="Only deck 2024",
    message_scope=MessageScope(
        indexed_documents=IndexedDocumentsScope(enabled=True, source_ids=[101]),
        mcp=McpScope(enabled=True, connections=["linear"]),
        web=WebScope(enabled=False),
    ),
)
```

- There are no shortcuts: no `web=True`, no `web="on_request"`. Thread capabilities are
  `<Name>Capability(activation=...)` objects, message scopes are `<Name>Scope(enabled=...)`
  objects, and the activation is always required.
- Activation is `"always"` (on by default), `"on_request"` (off until a message enables it) or
  `"never"` (not installed). `SkillsCapability` and `MemoryCapability` have no `"on_request"`.
  A capability you do not pass keeps the agent's value.
- Filters (`source_ids`, `document_ids`, `connections`, `include`) default to `ALL` (the string
  `"*"`, no restriction), so passing `ALL` only makes the intent explicit. A capability you send
  replaces the stored one, so an omitted filter resets to `ALL`. Otherwise pass a non-empty
  list: `None`, `[]` and a `"*"` inside a list raise `InvalidParams`.
- `connections` on `McpCapability` and `McpScope` takes `McpServerOut.name`, from
  `client.mcp.list()`.
- `"never"` and `enabled=False` send nothing else: passing a filter with them raises
  `InvalidParams`.
- `MemoryCapability(activation="always", namespace=...)` attaches the thread to a memory bag,
  `MemoryCapability(activation="never")` runs it without memory. A message has no memory scope.
  Without a `memory` entry, the thread uses the agent's namespace, or no memory if the agent
  has none. The thread keeps its capabilities and its bag until a follow-up passes another
  agent: it then has those of that agent.
- `MessageScope` has no `skills` or `memory`.
- A message can only narrow what the thread allows. The server answers 422 (`APIError`)
  when it widens an allowlist or targets a capability the thread does not have.

## Examples

Runnable scripts for each scenario live in [`examples/`](examples/):

| Script | Shows |
|--------|-------|
| [`01_stream_events.py`](examples/01_stream_events.py) | Stream progress events live |
| [`02_await_result.py`](examples/02_await_result.py) | Fire and await the final answer |
| [`03_follow_up.py`](examples/03_follow_up.py) | Continue in the same thread |
| [`04_answer_questions.py`](examples/04_answer_questions.py) | Read & answer agent questions |
| [`05_list_threads.py`](examples/05_list_threads.py) | List and search threads |
| [`06_manage_thread.py`](examples/06_manage_thread.py) | Get, rename/star, archive |
| [`07_custom_agent.py`](examples/07_custom_agent.py) | Call a custom managed agent (your own model + instructions) |
| [`08_mcp_linear.py`](examples/08_mcp_linear.py) | Custom agent pulls live context from an MCP server (Linear) |
| [`10_max_steps.py`](examples/10_max_steps.py) | Cap tool rounds per message, then continue past the cap |
| [`11_capabilities.py`](examples/11_capabilities.py) | Thread and message capabilities |
| [`12_cancel_message.py`](examples/12_cancel_message.py) | Stop a message that is still being generated |
| [`13_export_message.py`](examples/13_export_message.py) | Export a finished message as a PDF or DOCX file |
| [`14_upload_files.py`](examples/14_upload_files.py) | Upload files, attach them to a message, download one back |
| [`15_sources.py`](examples/15_sources.py) | Index a local folder, give it to an agent, ask about it |
| [`16_agents.py`](examples/16_agents.py) | Create, update and delete a custom agent |
| [`17_skills.py`](examples/17_skills.py) | Upload a skill folder and attach it to an agent |
| [`19_mcp_servers.py`](examples/19_mcp_servers.py) | List MCP servers and attach the enabled ones to an agent |

They render colored, aligned output with [`rich`](https://github.com/Textualize/rich),
which ships in the dev extras:

```bash
uv sync --all-extras --dev                 # installs rich (or: pip install rich)
export COMINTY_API_KEY=... COMINTY_USER_ID=user_...
python examples/01_stream_events.py
```

## Message parameters

Both `chat.start` and `chat.send` accept:

| Argument | Type | Notes |
|----------|------|-------|
| `agent_id` | `str` | The agent to run. **Required** on `start`. Optional on `send`: leave it out to keep the thread's agent. |
| `message` | `str` | **Required.** The user's message (max 30,000 chars). |
| `name` | `str` | `start` only: names the new thread. |
| `file_ids` | `list[str]` | Ids of files uploaded with `chat.upload_file()` (max 5). |
| `thread_capabilities` | `AgentCapabilities` | `start` only: capability override, kept until another agent takes over the thread. Includes the memory bag (`MemoryCapability`). |
| `message_scope` | `MessageScope` | Turn capabilities on/off or narrow them for this message (sent as `message.scope`). |
| `max_steps` | `int` | Cap on tool rounds for **this message** (integer `>= 1`). Per message, not per thread. Unset (or `SERVER_DEFAULT`) means the server default, 60 today. |

Invalid values raise `InvalidParams` **before** any request is sent.

## Configuration

| Argument | Env var | Default |
|----------|---------|---------|
| `api_token` | `COMINTY_API_KEY` | (required) |
| `user_id` | `COMINTY_USER_ID` | (required) |
| `base_url` | `COMINTY_BASE_URL` | `https://ds.cominty.com` |
| `timeout` | none | `60` (seconds) |

Resolution order for each option: **explicit argument → environment variable →
default**. The SDK does **not** auto-load `.env`; export the vars or load the
file yourself (see [`.env.example`](.env.example)).

## Error handling

Every error is a subclass of `ComintyError`:

```python
from cominty_sdk import (
    ComintyError,  # base: catch-all
    APIError,  # any 4xx/5xx; carries .status_code and a typed .error body
    AuthError,  # 401
    PermissionError,  # 403
    NotFoundError,  # 404
    ConflictError,  # 409
    RateLimitError,  # 429: exposes .reset_at
    ServerError,  # 5xx
    APIConnectionError,  # network failure / timeout, no response
    StreamInterrupted,  # server shut down mid-stream: carries the .partial Message
    InvalidParams,  # client-side validation failed: .errors lists each problem
    SDKError,  # unexpected SDK-internal condition
)

try:
    run = await client.chat.start(agent_id=AGENT_ID, message="hi")
    print(await run.text())
except RateLimitError as e:
    print(f"slow down: retry after {e.reset_at}")
except APIError as e:
    print(f"API error {e.status_code}: {e.error}")
```

## Development

```bash
uv sync --all-extras --dev
uv run pytest          # tests
uv run ruff check .    # lint
uv run pyright         # type-check (strict)
```

Coverage (statements + branches) is measured with `pytest-cov`; CI fails under
100%:

```bash
uv run pytest --cov --cov-report=term-missing
```

Integration tests are opt-in (they hit the real API):

```bash
COMINTY_API_KEY=... COMINTY_USER_ID=... uv run pytest -m integration
```

See [AGENTS.md](AGENTS.md) for coding conventions (typing, versioning, models).

## Developer tasks

```bash
uv run invoke --list       # show all tasks, including the code.* namespace
uv run invoke code.format  # ruff format, then ruff check --fix
uv run invoke code.check   # ruff check, ruff format --check, pyright
uv run invoke code.test    # pytest --cov, same --cov-fail-under=100 floor as CI
uv run invoke code.all     # format, then check, then test: run before opening a PR
```

## Releasing

Publishing to PyPI uses **Trusted Publishing (OIDC)**: no tokens stored in
GitHub, triggered by publishing a **GitHub Release**
(`.github/workflows/release.yml`). The published version comes from
`pyproject.toml`.

**`uv run invoke release` modifies repository files and CREATES A GIT COMMIT
AND TAG.** It bumps `pyproject.toml`, regenerates `uv.lock`, runs the lint /
type-check / test / build gate, then commits and tags: it never pushes and
never creates the GitHub Release itself. It asks for confirmation before
writing any file, and again before committing and tagging; pass `--yes` to
skip both prompts.

```bash
# 1. bump, validate, commit, and tag locally: pick exactly one
uv run invoke release --patch            # X.Y.Z -> X.Y.(Z+1)
uv run invoke release --minor            # X.Y.Z -> X.(Y+1).0
uv run invoke release --major            # X.Y.Z -> (X+1).0.0
uv run invoke release --version X.Y.Z    # set an explicit version

# 2. push the commit and the tag it just created
git push origin HEAD --follow-tags

# 3. create the release: this triggers the publish workflow
gh release create vX.Y.Z --title vX.Y.Z --generate-notes
#    pre-release rehearsal (skips `invoke release`): tag and push manually,
#    then gh release create vX.Y.Zrc1 --prerelease --generate-notes
```

A local rehearsal to TestPyPI is available via `uv run invoke publish-test`.

## License

MIT