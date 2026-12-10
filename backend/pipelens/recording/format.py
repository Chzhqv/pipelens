"""The recording format (plan "walkthrough, stage 2", sections 2, 5 and 6).

Language-neutral: a recorder for any language writes the same events. Exported to
`schema/recording.schema.json` and generated into the frontend's `types.gen.ts`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from pipelens.importer.tour import TourStop

Language = Literal["python", "typescript", "javascript", "rust"]
RecordingStatus = Literal["running", "finished", "timeout", "stopped", "failed", "limit"]

MAX_EVENTS = 20_000
MAX_DEPTH = 200
DEFAULT_TIMEOUT_S = 60
MIN_TIMEOUT_S = 5
MAX_TIMEOUT_S = 600
PREVIEW_CHARS = 80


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
