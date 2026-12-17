"""What the architecture view holds. Same input, same bytes: lists have a fixed order, no times, no absolute paths."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from pipelens.importer.facts import CallKind, Confidence

PartKind = Literal["code", "tests", "tooling"]
PartOrigin = Literal["folder", "ai", "human"]

MAX_EDITS = 500


class PartCounts(BaseModel):
    files: int
    functions: int
    classes: int
    on_map: int = Field(description="Functions of this part that the map (the flow) shows.")
    external_calls: int = Field(description="LLM and HTTP calls written in this part.")


class Part(BaseModel):
    key: str = Field(description="Stable name of the part, made from a folder: 'dir:src/board', 'tests', 'human:core'.")
    name: str
    summary: str
    kind: PartKind
    origin: PartOrigin
    files: list[str]
    counts: PartCounts


class Evidence(BaseModel):
    """One place in the code a person can open to see why two parts are linked."""

    kind: Literal["call", "import"]
    caller: str = Field(description="A call: the id of the calling function. An import: the importing file.")
    callee: str = Field(description="A call: the id of the function called. An import: the imported file.")
    file: str = Field(description="The file the call or import is written in.")
    line: int
    text: str = Field(description="The call or import as written.")


class Link(BaseModel):
    source: str
    target: str
    calls: int
    imports: int
    confidence: Confidence = Field(description="The weakest confidence among the calls; imports are exact.")
    origin: Literal["parsed", "ai"] = "parsed"
    evidence: list[Evidence] = Field(description="Up to 5 pieces: calls first, at most 3, then imports.")


class External(BaseModel):
    library: str
    kind: CallKind
    count: int
    parts: list[str] = Field(description="Keys of the parts that make these calls.")


class Coverage(BaseModel):
    """How much of the project the parts and links cover.

    The three call counts add up to `calls`. `calls_outside`: parsing named the callee as a package, a global or a
    local helper, so no arrow is right. `calls_untraced`: parsing cannot tell what is called (also a dotted name that
    is no project function: today's data does not always tell a package from a method it missed).
    """

    functions: int
    functions_on_map: int
    files: int
    calls: int
    calls_linked: int
    calls_outside: int
    calls_untraced: int


class PartRef(BaseModel):
    key: str
    name: str


# ---- edits: what the person changed. Applied in order, on top of the folder parts, at read time.


class _Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RenameEdit(_Edit):
    op: Literal["rename"]
    part: str = Field(max_length=300)
    name: str = Field(min_length=1, max_length=120)


class SummaryEdit(_Edit):
    op: Literal["summary"]
    part: str = Field(max_length=300)
    summary: str = Field(max_length=2000)


class MoveEdit(_Edit):
    """Move a file, or every file under a folder, into an existing part (`to`) or a new part of the person's (`to_new`)."""

    op: Literal["move"]
    path: str = Field(min_length=1, max_length=500)
    to: str | None = Field(default=None, max_length=300)
    to_new: str | None = Field(default=None, min_length=1, max_length=120)


class MergeEdit(_Edit):
    op: Literal["merge"]
    parts: list[str] = Field(min_length=2, max_length=50)
    into: str = Field(max_length=300)


class HideEdit(_Edit):
    op: Literal["hide"]
    part: str = Field(max_length=300)


Edit = Annotated[RenameEdit | SummaryEdit | MoveEdit | MergeEdit | HideEdit, Field(discriminator="op")]


class EditList(BaseModel):
    """The body of PUT .../architecture/edits: the whole list, replacing the old one."""

    model_config = ConfigDict(extra="forbid")

    edits: list[Edit] = Field(max_length=MAX_EDITS)


class UnmatchedEdit(BaseModel):
    index: int = Field(description="Position in the list of edits, from 0.")
    edit: Edit
    reason: str


class Architecture(BaseModel):
    project: str
    parts: list[Part]
    links: list[Link]
    externals: list[External]
    coverage: Coverage
    hidden_parts: list[PartRef] = Field(description="Parts the person hid; they and their links are left out above.")
    edits: list[Edit] = Field(description="The stored edits, in the order they are applied.")
    edits_unmatched: list[UnmatchedEdit] = Field(description="Edits that matched nothing in this import; kept, not applied.")

    def to_json(self) -> str:
        return self.model_dump_json(indent=2) + "\n"
