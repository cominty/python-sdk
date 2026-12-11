# Progress events and, when asked for, text_delta chunks of the reply. Lines without a
# correlation_id are not events.

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from typing_extensions import TypeAlias

from .models.chat import Question

__all__ = [
    "EventStatus",
    "File",
    "Cost",
    "CostBreakdownItem",
    "ToolCallCost",
    "LlmCallCost",
    "WaitingForStart",
    "SettingUpSandbox",
    "UploadingFile",
    "LlmStep",
    "IntermediaryUpdate",
    "TextDelta",
    "ToolCall",
    "Result",
    "UnknownEvent",
    "AnyEvent",
    "parse_event",
]

EventStatus: TypeAlias = Literal["running", "success", "error"]


class _EventBase(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    """Redis stream id, e.g. ``"1718000000000-0"``. Track the last one seen to
    resume via the ``last-event-id`` header on reconnect."""
    correlation_id: int
    at: datetime
    status: EventStatus


# --------------------------------------------------------------------------- #
# Data payloads
# --------------------------------------------------------------------------- #
class File(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    mimetype: str


class CostBreakdownItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    category: str
    """``media``, ``tool``, ``compute`` or ``service`` today. Left as ``str`` since
    the API can add categories."""
    provider: str
    resource: str
    amount: Decimal
    quantity: Decimal | None = None
    unit: str | None = None
    model_or_tier: str | None = None


class ToolCallCost(BaseModel):
    """Cost of one paid tool call (image, video and music generation)."""

    model_config = ConfigDict(extra="ignore")

    total: Decimal
    breakdown: list[CostBreakdownItem] = Field(default_factory=list[CostBreakdownItem])


class LlmCallCost(BaseModel):
    """Cost of one model call, for display. Bill ``Message.cost.total`` instead."""

    model_config = ConfigDict(extra="ignore")

    failed: bool
    """``True`` when the call could not be priced. Costs are then ``0``: do not
    read them as a free call."""
    input_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    input_cost: Decimal = Decimal(0)
    output_cost: Decimal = Decimal(0)
    total: Decimal = Decimal(0)


class Cost(BaseModel):
    model_config = ConfigDict(extra="ignore")

    failed: bool
    input_tokens: int = 0
    cached_tokens: int = 0
    """Deprecated: same value as ``cache_read_tokens``. Read that field instead."""
    cache_read_tokens: int | None = None
    """Absent on events written by an older worker."""
    cache_write_tokens: int | None = None
    """Absent on events written by an older worker."""
    output_tokens: int = 0
    # Wire sends these as strings (Decimal-serialized); pydantic coerces them.
    input_cost: Decimal = Decimal(0)
    output_cost: Decimal = Decimal(0)
    extra_cost: Decimal | None = None
    """Sum of paid tool costs. ``None`` when no paid tool ran."""
    extra_breakdown: list[CostBreakdownItem] | None = None
    """Items of the paid tool costs. ``None`` when no paid tool ran."""
    total: Decimal = Decimal(0)
    """All-in run cost: input, output and extras."""


class _UploadingFileData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    filename: str


class _LlmData(BaseModel):
    # protected_namespaces=() so the field literally named ``model`` does not
    # collide with pydantic's reserved ``model_*`` namespace.
    model_config = ConfigDict(extra="ignore", protected_namespaces=())

    description: str
    """Cut at 5,000 characters. See ``truncated``."""
    model: str
    truncated: bool = False
    """``True`` when ``description`` was cut. Only sent on ``success``."""
    cost: LlmCallCost | None = None
    """Cost of this model call. Only on ``success``, and absent when the provider
    reported no usage."""


class _IntermediaryUpdateData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message: str
    """Cut at 5,000 characters. See ``truncated``."""
    truncated: bool = False
    """``True`` when ``message`` was cut."""


class _TextDeltaData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str
    """A chunk of the reply, appended to the ones before it."""


class _ToolCallData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    description: str
    """Deprecated: always ``""``. Label a call from ``name`` and ``arguments``."""
    arguments: dict[str, object] | None = None
    """What the tool received, bounded. Present when ``status == "running"``."""
    truncated: bool = False
    """``True`` when ``arguments`` (``running``) or ``message`` (``success``) was
    cut. A missing value, on events written before this field existed, is ``False``."""
    meta_arguments: dict[str, object] | None = None
    """Describes every cut in ``arguments``. Only when ``truncated`` is ``True``."""
    message: str | None = None
    """The tool output, bounded. Present when ``status == "success"``."""
    error: str | None = None
    """Present when ``status == "error"``. Always
    ``"Unexpected error while running the tool"``."""
    cost: ToolCallCost | None = None
    """Present on ``success`` and ``error`` for paid tools only."""


class _ResultData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    reply: str
    files: list[File] = Field(default_factory=list[File])
    questions: list[Question] | None = None
    metadata: dict[str, Any] | None = None
    """Agent-specific. ``agent.planner`` -> ``{"canvas": str | None}``;
    ``agent.hive`` -> ``None``."""
    cost: Cost
    duration_ms: int | None = None
    """Agent run duration. Absent when served by an older worker."""


# --------------------------------------------------------------------------- #
# Events
# --------------------------------------------------------------------------- #
class WaitingForStart(_EventBase):
    name: Literal["waiting_for_start"]


class SettingUpSandbox(_EventBase):
    name: Literal["setting_up_sandbox"]


class UploadingFile(_EventBase):
    name: Literal["uploading_file"]
    data: _UploadingFileData


class LlmStep(_EventBase):
    name: Literal["llm"]
    data: _LlmData


class IntermediaryUpdate(_EventBase):
    name: Literal["intermediary_update"]
    data: _IntermediaryUpdateData


class TextDelta(_EventBase):
    """A chunk of the reply as the model writes it. Only sent when asked for with
    ``text_deltas=True``. ``status`` is always ``running``.

    ``correlation_id`` is the one of the ``llm`` event of the model call the text
    comes from. The text of a call that fails, and the text the model writes before
    a tool call, are not part of the final reply: :class:`~.streaming.LiveReply`
    applies that rule. Never stored in ``Message.events``: a finished message has none.
    """

    name: Literal["text_delta"]
    data: _TextDeltaData


class ToolCall(_EventBase):
    name: Literal["tool_call"]
    """``status`` discriminates the phase: ``running`` / ``success`` / ``error``."""
    data: _ToolCallData


class Result(_EventBase):
    name: Literal["result"]
    data: _ResultData


class UnknownEvent(_EventBase):
    """Forward-compat fallback for an event ``name`` this SDK version does not
    model yet. The server can add events without breaking old clients."""

    name: str
    data: dict[str, Any] | None = None


_Known: TypeAlias = Annotated[
    Union[
        WaitingForStart,
        SettingUpSandbox,
        UploadingFile,
        LlmStep,
        IntermediaryUpdate,
        TextDelta,
        ToolCall,
        Result,
    ],
    Field(discriminator="name"),
]
AnyEvent: TypeAlias = Union[_Known, UnknownEvent]

_known_adapter: TypeAdapter[_Known] = TypeAdapter(_Known)


def parse_event(obj: dict[str, Any]) -> AnyEvent:
    # Unknown names become UnknownEvent. Only correlation_id lines are events.
    try:
        return _known_adapter.validate_python(obj)
    except ValidationError:
        return UnknownEvent.model_validate(obj)
