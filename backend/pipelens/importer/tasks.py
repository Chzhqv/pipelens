"""Tasks: what an entry point can be asked to do, and how a tour keeps to one of them.

A command line tool, a message handler or a job runner reads a name and goes one of several ways.
Each way that calls something on the map is a task. Worked out from the stored facts only, like the tour.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, Field

from pipelens.importer.facts import Branch, Choice, FunctionFact

MAX_AWAY = 4  # how many calls from the start the function that chooses may be
MIN_TASKS = 3
SEPARATORS = "-_:./ "  # "board" begins "board-new"

Calls = Callable[[str], list[tuple[int, str]]]  # function id -> (line, callee id) on the map, in line order


class TourTask(BaseModel):
    """One of the things an entry point can be asked to do: a branch that calls something on the map."""

    id: str = Field(description="Opaque; the same for the same import.")
    label: str = Field(description="e.g. 'post'; several labels are joined with ', '.")
    function: str = Field(description="Id of the function that chooses.")
    line: int = Field(description="Line of the branch.")
    calls: list[str] = Field(description="Ids of the functions on the map called in this branch, in line order.")


@dataclass(frozen=True)
class _Found:
    task: TourTask
    choice: Choice
    branch: Branch


# --------------------------------------------------------------------------- which tasks


class TaskFinder:
    def __init__(self, functions: dict[str, FunctionFact], calls: Calls, entry_points: set[str]):
        self.functions = functions
        self.calls = calls
        self.entry_points = entry_points

    def tasks(self, start: str) -> list[TourTask]:
        """The tasks of one start: of everything near an entry point, of any other function only its own."""
        return [found.task for found in self._best(start)]

    def plan(self, start: str, task_id: str) -> TaskPlan | None:
        """How to walk one task, or None when the start has no such task."""
        found = next((f for f in self._best(start) if f.task.id == task_id), None)
        if found is None:
            return None
        way = self._way(start, found.task.function)
        way[found.task.function] = found.branch.line
        return TaskPlan(found.task, found.choice, found.branch, way)

    def _best(self, start: str) -> list[_Found]:
        """The tasks of the one choice that has the most of them for how near it is. On a tie the nearest wins."""
        best: list[_Found] = []
        best_score = 0.0
        reach = self._reach(start, MAX_AWAY if start in self.entry_points else 0)
        for function_id, (away, _, _) in reach.items():
            for number, choice in enumerate(self.functions[function_id].choices):
                found = self._tasks_of(function_id, number, choice)
                if len(found) >= MIN_TASKS and len(found) / (1 + away) > best_score:
                    best, best_score = found, len(found) / (1 + away)
        return best

    def _tasks_of(self, function_id: str, number: int, choice: Choice) -> list[_Found]:
        found: list[_Found] = []
        calls = self.calls(function_id)
        for position, branch in enumerate(choice.branches):
            called = list(dict.fromkeys(callee for line, callee in calls if _holds(branch, line)))
            if not branch.labels or not called:
                continue
            task = TourTask(
                id=f"{function_id}#{number}.{position}",
                label=", ".join(branch.labels),
                function=function_id,
                line=branch.line,
                calls=called,
            )
            found.append(_Found(task, choice, branch))
        return found

    def _reach(self, start: str, limit: int | None) -> dict[str, tuple[int, str | None, int]]:
        """Function id -> (calls away, its caller on a shortest way, line of that call), nearest first."""
        reach: dict[str, tuple[int, str | None, int]] = {start: (0, None, 0)}
        queue = deque([start])
        while queue:
            caller = queue.popleft()
            away = reach[caller][0]
            if limit is not None and away >= limit:
                continue
            for line, callee in self.calls(caller):
                if callee not in reach:
                    reach[callee] = (away + 1, caller, line)
                    queue.append(callee)
        return reach

    def _way(self, start: str, end: str) -> dict[str, int]:
        """The functions on the shortest way, each with the line of the call that leads on."""
        reach = self._reach(start, None)
        way: dict[str, int] = {}
        _, caller, line = reach[end]
        while caller is not None:
            way[caller] = line
            _, caller, line = reach[caller]
        return way


# --------------------------------------------------------------------------- the walk of one task


@dataclass(frozen=True)
class Asked:
    """What the walk looks for at a choice. No labels: we are inside the chosen branch and walk everything."""

    labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class Step:
    """What the walk does with one call."""

    shown: bool
    asked: Asked
    unclear: Choice | None = None  # the choice none of whose branches fits the task


class TaskPlan:
    """Decides, call by call, what belongs to the task."""

    def __init__(self, task: TourTask, choice: Choice, branch: Branch, way: dict[str, int]):
        self.task = task
        self.choice = choice
        self.branch = branch
        self.way = way  # function id -> the line that leads to the chosen branch
        self.start = Asked(tuple(branch.labels))

    def step(self, function: FunctionFact, line: int, asked: Asked) -> Step:
        """Follow the choices around a line, from the outermost in."""
        if not asked.labels:
            return Step(True, asked)
        on_the_way = self.way.get(function.id)
        for choice in function.choices:
            branch = _branch_at(choice, line)
            if branch is None:
                continue
            if function.id == self.task.function and choice == self.choice:
                return Step(branch == self.branch, Asked())
            leads_on = _branch_at(choice, on_the_way) if on_the_way is not None else None
            if leads_on is not None:
                if branch != leads_on:
                    return Step(False, asked)
                continue
            fitting, inside = _fitting(choice, asked)
            if branch not in fitting:
                return Step(False, asked, unclear=None if fitting else choice)
            asked = inside
        return Step(True, asked)

    def note(self, function: FunctionFact, lines: list[int], asked: Asked) -> str:
        """One sentence when calls are left out because no branch of a choice fits the task; else empty."""
        unclear: list[str] = []
        for line in lines:
            choice = self.step(function, line, asked).unclear
            if choice is not None:
                place = f"`{choice.on}` (line {choice.line})"
                unclear += [place] if place not in unclear else []
        if not unclear:
            return ""
        return f"No branch on {' or '.join(unclear)} is named after this task, so the calls in those branches are left out."


def _fitting(choice: Choice, asked: Asked) -> tuple[list[Branch], Asked]:
    """The branches with the task's label, else those whose label begins it; and what to look for inside them."""
    exact = [b for b in choice.branches if set(b.labels) & set(asked.labels)]
    if exact:
        return exact, asked
    begins = [
        (label, wanted[len(label) + 1 :])
        for branch in choice.branches
        for label in branch.labels
        for wanted in asked.labels
        if len(wanted) > len(label) + 1 and wanted.startswith(label) and wanted[len(label)] in SEPARATORS
    ]
    if not begins:
        return [], asked
    longest = max((label for label, _ in begins), key=len)
    rest = tuple(dict.fromkeys(rest for label, rest in begins if label == longest))
    return [b for b in choice.branches if longest in b.labels], Asked(rest)


def _branch_at(choice: Choice, line: int) -> Branch | None:
    return next((b for b in choice.branches if _holds(b, line)), None)


def _holds(branch: Branch, line: int) -> bool:
    return branch.line <= line <= branch.end_line
