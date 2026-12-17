"""The recording format (plan "walkthrough, stage 2", sections 2, 5 and 6).

Language-neutral: a recorder for any language writes the same events. Exported to
`schema/recording.schema.json` and generated into the frontend's `types.gen.ts`.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer

from pipelens.importer.tour import TourStop

# New recordings write "python", "node" or "rust" (the recorder used); "typescript" and "javascript"
# stay in the type for files written before stage 4.
Language = Literal["python", "node", "rust", "typescript", "javascript"]
Recorder = Literal["python", "node", "rust"]
RecordingStatus = Literal[
    "building", "running", "finished", "timeout", "stopped", "failed", "limit", "build_failed"
]

MAX_EVENTS = 20_000
MAX_DEPTH = 200
DEFAULT_TIMEOUT_S = 60
MIN_TIMEOUT_S = 5
MAX_TIMEOUT_S = 600
PREVIEW_CHARS = 80
DEFAULT_BUILD_TIME_S = 300
MIN_BUILD_TIME_S = 5
MAX_BUILD_TIME_S = 1800


def _leave_out(data: dict[str, Any], empty: dict[str, Any]) -> dict[str, Any]:
    """Drop the optional stage 4 fields while they have their default, so stage 2 files keep their bytes."""
    for key, default in empty.items():
        if key in data and data[key] == default:
            del data[key]
    return data


class RecordedEvent(BaseModel):
    """One call of a project function, or its end."""

    n: int = Field(description="1, 2, 3... order of arrival.")
    kind: Literal["call", "return", "error"] = Field(description="'error' = an exception left the function.")
    name: str = Field(description="Qualified name as the language reports it, e.g. 'route'.")
    file: str = Field(description="Path relative to the project root, with '/'.")
    line: int = Field(description="First line of the function (call), or the line where it ended (return, error).")
    t_us: int = Field(description="Microseconds since the recording started.")
    depth: int = Field(description="Call depth among recorded functions, 0 for the first.")
    thread: int = Field(default=0, description="0 = main thread; others are numbered in order of first use.")
    function: str | None = Field(default=None, description="Fact id, when the function is in the FactGraph.")
    error: str | None = Field(default=None, description="For 'error': the exception type only, never its message.")
    preview: str | None = Field(
        default=None, description="Only when previews are on: cut text of the arguments or the result."
    )
    repeats: int = Field(default=1, description="This call (and its whole subtree) happened this many times in a row.")
    call: int | None = Field(
        default=None, description="On a return or error: the n of its call event. Left out when not known (Python)."
    )
    parent: int | None = Field(
        default=None,
        description="On a call: the n of the call it was made from, when the recorder knows it. Left out otherwise.",
    )

    @model_serializer(mode="wrap")
    def _optional(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        return _leave_out(handler(self), {"call": None, "parent": None})


class ExternalCallSeen(BaseModel):
    """An HTTP request the program made (Node, previews on only): method, host and path, masked."""

    t_us: int
    text: str = Field(description="e.g. 'GET api.example.com/orders/1234', masked and cut.")
    caller: int | None = Field(description="The n of the recorded call it was made in, if any.")
    thread: int = 0


class RustBuild(BaseModel):
    """How a Rust recording was built."""

    args: list[str] = Field(default_factory=list, description="Extra cargo build arguments, as given.")
    time_limit_s: int = Field(default=DEFAULT_BUILD_TIME_S, description="Build time limit in seconds.")
    allow_network: bool = Field(default=False, description="False: cargo build --offline.")
    bin: str | None = Field(default=None, description="The binary that was run, when the package has several.")
    duration_ms: int | None = Field(default=None, description="How long the build took.")


class Recording(BaseModel):
    """One recorded run of an imported project."""

    id: str = Field(description="rec_<12 hex>")
    import_id: str
    language: Language
    command: str = Field(description="As the user typed it.")
    env_names: list[str] = Field(description="Names of the variables passed to the run. Values are never stored.")
    previews: bool
    status: RecordingStatus
    exit_code: int | None
    started_at: str = Field(description="ISO time, UTC.")
    duration_ms: int | None
    event_count: int
    dropped: int = Field(description="Events not kept because a limit was hit.")
    note: str | None = Field(description="One line for the user, e.g. 'Stopped after 60 s; kept 412 events.'")
    stderr_tail: str | None = Field(description="Last lines of the program's error output, keys masked.")
    events: list[RecordedEvent] = Field(description="Left empty in list answers.")
    warnings: list[str] = Field(
        default_factory=list, description="What was not recorded and why (files, functions). Left out when empty."
    )
    build_log_tail: str | None = Field(
        default=None, description="Rust: last lines of the build's output, keys masked. Left out when null."
    )
    build: RustBuild | None = Field(default=None, description="Rust: how it was built. Left out when null.")
    external_calls: list[ExternalCallSeen] = Field(
        default_factory=list,
        description="Node with previews on: HTTP requests the program made (fetch, http). Left out when empty.",
    )

    @model_serializer(mode="wrap")
    def _optional(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        return _leave_out(
            handler(self), {"warnings": [], "build_log_tail": None, "build": None, "external_calls": []}
        )


class LiveEvents(BaseModel):
    """What is new in a recording since the last time somebody asked, also while the program runs.

    Seen live, repeats are not joined and `n`, `call` and `parent` are numbers of the live view only."""

    status: RecordingStatus
    cursor: str = Field(description="Opaque. Pass it back as 'after' to get only what is new.")
    events: list[RecordedEvent]
    more: bool = Field(description="True when there is more to read right now.")


class RecordedStop(TourStop):
    """A stage 1 tour stop, plus what only a recording knows."""

    duration_us: int | None = Field(description="How long the call took (on its enter and return stops).")
    repeats: int = Field(description="1, or how many times in a row.")
    preview: str | None


class RecordedTour(BaseModel):
    """The tour of a recording: same shape as Tour, with source 'trace'."""

    import_id: str
    recording_id: str
    start: str = Field(description="Function id of the first stop; empty when nothing on the map was called.")
    source: Literal["trace"] = Field(description="'trace' = recorded from one real run.")
    stops: list[RecordedStop]
    cut: str | None = Field(description="What the tour does not show, if anything.")


class MissedCall(BaseModel):
    """A real call that the map does not have."""

    caller: str | None = Field(description="Fact id, or None when the caller is not in the FactGraph.")
    caller_name: str
    callee: str | None
    callee_name: str
    file: str = Field(description="File of the callee.")
    line: int = Field(description="First line of the callee.")
    count: int
    from_node_id: str | None = Field(description="Set when both ends have a box: the UI draws a dashed arrow.")
    to_node_id: str | None
    reason: Literal["no_arrow", "not_on_map"]


class Overlay(BaseModel):
    """What a recording says about the map's arrows."""

    recording_id: str
    used_edges: dict[str, int] = Field(description="Map edge id -> how many calls went over it.")
    unused_edges: list[str] = Field(description="'calls' edges of the map no call went over.")
    used_nodes: list[str] = Field(description="Boxes with at least one recorded call.")
    missed: list[MissedCall] = Field(description="Real calls the map does not have.")
