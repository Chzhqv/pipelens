"""What a recording says about the map's arrows (plan "walkthrough, stage 2", section 6).

Every recorded call with a recorded caller is one call over the arrow between their boxes. A call
whose arrow the map does not have, or whose caller or callee has no box, is a missed call (when
the call came through a function with no box, the arrow from the nearest box above it still counts
as used, because the player moves the dot over it). All
threads count. Recordings whose events carry `call`/`parent` (Node, Rust) find the caller by the
parent id, so overlapping async calls count over the right arrow. A folded call counts as often as it repeated (times the repeats of its callers).
"""

from __future__ import annotations

from pipelens.flow.schema import Flow
from pipelens.importer.facts import FactGraph
from pipelens.recording.format import MissedCall, Overlay, Recording
from pipelens.recording.to_tour import MapIndex


def build_overlay(recording: Recording, graph: FactGraph, flow: Flow) -> Overlay:
    index = MapIndex(graph, flow)
    used: dict[str, int] = {}
    nodes: set[str] = set()
    missed: dict[tuple, MissedCall] = {}
    stacks: dict[int, list[tuple]] = {}  # thread -> [(event, box, count)]
    by_id = any(event.call is not None or event.parent is not None for event in recording.events)
    frames: dict[int, tuple] = {}  # by id: call n -> (event, box, count)
    for event in recording.events:
        if by_id:  # stage 4: the caller is the parent call, whatever ran in between
            if event.kind != "call":
                continue
            box = index.box_of(event.function)
            stack = []
            parent = event.parent
            while parent is not None and parent in frames:
                stack.append(frames[parent])
                parent = frames[parent][0].parent
            stack.reverse()
            count = event.repeats * (stack[-1][2] if stack else 1)
            frames[event.n] = (event, box, count)
            stack.append(frames[event.n])
        else:
            stack = stacks.setdefault(event.thread, [])
            if event.kind != "call":
                for i in range(len(stack) - 1, -1, -1):
                    if stack[i][0].name == event.name and stack[i][0].file == event.file:
                        del stack[i:]
                        break
                continue
            box = index.box_of(event.function)
            count = event.repeats * (stack[-1][2] if stack else 1)
            stack.append((event, box, count))
        if box is not None:
            nodes.add(box)
        if len(stack) < 2:
            continue  # called from outside the project: no arrow
        caller, caller_box, _ = stack[-2]
        if caller_box is not None and box is not None:
            edge_id = index.map_edge(caller_box, box)
            if edge_id is not None:
                used[edge_id] = used.get(edge_id, 0) + count
                continue
            if caller_box == box and (caller.function, event.function) in index.edges:
                continue  # both in one box and the map knows the call
            reason = "no_arrow"
        else:
            reason = "not_on_map"
            # The player hangs this call under the nearest caller that has a box and moves the dot
            # over that arrow, so the arrow counts as used. The helper in between is still listed.
            above = next((b for _, b, _ in reversed(stack[:-1]) if b is not None), None)
            via = index.map_edge(above, box) if above is not None and box is not None else None
            if via is not None:
                used[via] = used.get(via, 0) + count
        key = (caller.function or caller.name, caller.file, event.function or event.name, event.file, event.line)
        if key in missed:
            missed[key].count += count
            continue
        both = caller_box is not None and box is not None
        missed[key] = MissedCall(
            caller=caller.function,
            caller_name=index.name(caller.function, caller.name),
            callee=event.function,
            callee_name=index.name(event.function, event.name),
            file=event.file,
            line=event.line,
            count=count,
            from_node_id=caller_box if both else None,
            to_node_id=box if both else None,
            reason=reason,
        )
    return Overlay(
        recording_id=recording.id,
        used_edges={edge_id: used[edge_id] for edge_id in index.calls_edges if edge_id in used},
        unused_edges=[edge_id for edge_id in index.calls_edges if edge_id not in used],
        used_nodes=[node.id for node in flow.nodes if node.id in nodes],
        missed=list(missed.values()),
    )
