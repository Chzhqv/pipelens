"""pipelens call recorder, child side. Standard library only; runs under the project's Python (3.8+).

pipelens puts this folder on PYTHONPATH when it records a run, so Python imports this module at
startup in every process the command starts. It writes one JSON line per call, return or error of
a function whose file is inside the project root, to its own file in PIPELENS_REC_DIR, flushed
often so a killed run keeps what it had.

With previews off (the default) it never calls repr() or str() on an argument or a result, and of
an exception it keeps only the type name. Without PIPELENS_REC_DIR it does nothing at all.

Python 3.12+ uses sys.monitoring; older versions use sys.setprofile and threading.setprofile.
A resumed generator or coroutine is not a new call: its first run is the call, the first time it
leaves (yield, await, return) is the return, and calls made after a resume hang under whoever
resumed it.
"""

import os
import sys


def _install():
    out_dir = os.environ.get("PIPELENS_REC_DIR")
    root = os.environ.get("PIPELENS_REC_ROOT")
    if not out_dir or not root:
        return
    import atexit
    import json
    import re
    import threading
    import time

    CO_OPTIMIZED = 0x0001
    CO_GENERATOR_LIKE = 0x0020 | 0x0080 | 0x0200  # generator, coroutine, async generator
    PREVIEW_CHARS = 80
    root_dir = os.path.realpath(root)
    root_prefix = root_dir.rstrip(os.sep) + os.sep
    skip = frozenset(p for p in os.environ.get("PIPELENS_REC_SKIP", "").split(",") if p)
    previews = os.environ.get("PIPELENS_REC_PREVIEWS") == "1"
    max_events = int(os.environ.get("PIPELENS_REC_MAX", "200000"))
    max_depth = int(os.environ.get("PIPELENS_REC_DEPTH", "200"))
    t0_ns = int(os.environ.get("PIPELENS_REC_T0", "0")) or time.time_ns()
    own_file = os.path.realpath(__file__)
    if own_file.endswith((".pyc", ".pyo")):
        own_file = own_file[:-1]
    secrets = []
    for name in os.environ.get("PIPELENS_REC_MASK", "").split(","):
        value = os.environ.get(name, "") if name else ""
        if len(value) >= 4:
            secrets.append(value)

    perf = time.perf_counter_ns
    wall_base = time.time_ns() - t0_ns
    perf_base = perf()

    def now_us():
        return (wall_base + perf() - perf_base) // 1000

    get_ident = threading.get_ident
    dumps = json.JSONEncoder(ensure_ascii=False, separators=(",", ":")).encode

    state = {"out": None, "count": 0, "since_flush": 0, "last_flush": perf(), "depth_drop": 0, "limit_drop": 0,
             "dead": False}
    stacks = {}  # thread ident -> list of [code, emitted]
    lock = threading.Lock()

    def open_out():
        path = os.path.join(out_dir, "%d.jsonl" % os.getpid())
        state["out"] = open(path, "a", encoding="utf-8", buffering=1 << 16)
        main_ident = threading.main_thread().ident
        write({"proc": os.getpid(), "ppid": os.getppid(), "t": now_us(), "main": main_ident})
        flush()

    def write(obj):
        out = state["out"]
        if out is None:
            return
        out.write(dumps(obj) + "\n")
        state["since_flush"] += 1
        if state["since_flush"] >= 200 or perf() - state["last_flush"] > 100_000_000:
            flush()

    def flush():
        out = state["out"]
        if out is None:
            return
        state["since_flush"] = 0
        state["last_flush"] = perf()
        if state["depth_drop"] or state["limit_drop"]:
            out.write(dumps({"dd": state["depth_drop"], "ld": state["limit_drop"]}) + "\n")
        try:
            out.flush()
        except Exception:
            pass

    # ------------------------------------------------------------------ which functions count

    files = {}

    def rel_file(filename):
        rel = files.get(filename, False)
        if rel is not False:
            return rel
        rel = None
        if filename and not filename.startswith("<"):
            path = os.path.realpath(filename)
            if path.startswith(root_prefix) and path != own_file and path.endswith(".py"):
                candidate = path[len(root_prefix):].replace(os.sep, "/")
                if not (skip & set(candidate.split("/")[:-1])):
                    rel = candidate
        files[filename] = rel
        return rel

    wanted = {}

    def is_main_file(filename):
        argv0 = sys.argv[0] if sys.argv else ""
        if not argv0 or argv0 in ("-c", "-m"):
            return False
        try:
            return os.path.realpath(argv0) == os.path.realpath(filename)
        except Exception:
            return False

    def want(code):
        """The file of a function to record, or None. Module code only for the main script."""
        rel = wanted.get(code, False)
        if rel is not False:
            return rel
        name = code.co_name
        if name == "<module>":
            rel = rel_file(code.co_filename)
            return rel if rel is not None and is_main_file(code.co_filename) else None
        rel = None
        if code.co_flags & CO_OPTIMIZED and not name.startswith("<"):
            rel = rel_file(code.co_filename)
        wanted[code] = rel
        return rel

    def qualname(code):
        return getattr(code, "co_qualname", code.co_name)

    # ------------------------------------------------------------------ previews (only when asked)

    masks = [
        (re.compile(r"(?i)\b(?:sk|pk|rk|ghp|gho|ghs|xox[abprs]|AKIA|AIza)[-_A-Za-z0-9]{8,}"), "***"),
        (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{6,}"), r"\1***"),
        (re.compile(r"(?i)((?:api[_-]?key|token|secret|password|passwd|pwd|authorization|auth)['\"]?\s*[:=]\s*['\"]?)"
                    r"[^\s'\",}]+"), r"\1***"),
        (re.compile(r"(?<![A-Za-z0-9_+=-])(?=[A-Za-z0-9_+=-]*\d)(?=[A-Za-z0-9_+=-]*[A-Za-z])[A-Za-z0-9_+=-]{32,}"),
         "***"),
    ]

    def mask_cut(text):
        for secret in secrets:
            text = text.replace(secret, "***")
        for pattern, replacement in masks:
            text = pattern.sub(replacement, text)
        text = " ".join(text.split())
        return text if len(text) <= PREVIEW_CHARS else text[: PREVIEW_CHARS - 1] + "…"

    short = None
    if previews:
        import reprlib

        short = reprlib.Repr()
        short.maxstring = 120
        short.maxother = 120
        short.maxlevel = 3

    def show(value):
        try:
            return short.repr(value)
        except Exception:
            return "<?>"

    def args_preview(frame, code):
        try:
            count = code.co_argcount + code.co_kwonlyargcount
            count += bool(code.co_flags & 0x04) + bool(code.co_flags & 0x08)
            names = code.co_varnames[:count]
            local = frame.f_locals
            return mask_cut(", ".join("%s=%s" % (n, show(local[n])) for n in names if n in local))
        except Exception:
            return None

    def find_frame(code):
        frame = sys._getframe(2)
        for _ in range(4):
            if frame is None or frame.f_code is code:
                return frame
            frame = frame.f_back
        return None

    # ------------------------------------------------------------------ the events

    def on_call(code, rel, frame_getter):
        ident = get_ident()
        stack = stacks.get(ident)
        if stack is None:
            stack = stacks[ident] = []
        depth = 0
        for entry in stack:
            depth += entry[1]
        if depth >= max_depth:
            state["depth_drop"] += 1
            stack.append([code, 0])
            return
        if state["count"] >= max_events:
            state["limit_drop"] += 1
            stack.append([code, 0])
            return
        stack.append([code, 1])
        event = {"k": "c", "q": qualname(code), "f": rel, "l": code.co_firstlineno, "t": now_us(), "h": ident}
        frame = frame_getter() if (previews or depth) else None
        if frame is not None and frame.f_back is not None and frame.f_back.f_code in wanted:
            if wanted[frame.f_back.f_code] is not None:
                event["cl"] = frame.f_back.f_lineno
        if previews and frame is not None:
            text = args_preview(frame, code)
            if text is not None:
                event["v"] = text
        state["count"] += 1
        with lock:
            write(event)

    def on_resume(code):
        stack = stacks.get(get_ident())
        if stack is None:
            stack = stacks[get_ident()] = []
        stack.append([code, 0])

    def on_leave(code, kind, line, value, error):
        stack = stacks.get(get_ident())
        if not stack:
            return
        entry = stack.pop()
        if entry[0] is not code:  # should not happen; find the frame further down
            for i in range(len(stack) - 1, -1, -1):
                if stack[i][0] is code:
                    entry = stack[i]
                    del stack[i:]
                    break
            else:
                stack.append(entry)
                return
        if not entry[1]:
            return
        event = {"k": kind, "q": qualname(code), "f": wanted.get(code) or rel_file(code.co_filename),
                 "l": line, "t": now_us(), "h": get_ident()}
        if error is not None:
            event["x"] = error
        if previews and kind == "r":
            event["v"] = mask_cut(show(value))
        with lock:
            write(event)

    def line_of(code, offset):
        try:
            for start, end, line in code.co_lines():
                if start <= offset < end:
                    return line or code.co_firstlineno
        except Exception:
            pass
        return code.co_firstlineno

    # ------------------------------------------------------------------ hooks

    def guard(function):
        def safe(*args):
            if state["dead"]:
                return None
            try:
                return function(*args)
            except Exception:
                state["dead"] = True  # never break the program because of the recorder
                return None
        return safe

    if sys.version_info >= (3, 12):
        mon = sys.monitoring
        tool = None
        for candidate in (mon.PROFILER_ID, 3, 4):
            try:
                mon.use_tool_id(candidate, "pipelens-recorder")
                tool = candidate
                break
            except ValueError:
                continue
        if tool is None:
            return
        DISABLE = mon.DISABLE
        E = mon.events

        def py_start(code, offset):
            rel = want(code)
            if rel is None:
                return DISABLE if code.co_name != "<module>" else None
            on_call(code, rel, lambda: find_frame(code))

        def py_resume(code, offset):
            if want(code) is None:
                return DISABLE
            on_resume(code)

        def py_throw(code, offset, exc):
            if want(code) is not None:
                on_resume(code)

        def py_return(code, offset, value):
            if want(code) is None:
                return DISABLE if code.co_name != "<module>" else None
            on_leave(code, "r", line_of(code, offset), value, None)

        def py_unwind(code, offset, exc):
            if want(code) is not None:
                on_leave(code, "e", line_of(code, offset), None, type(exc).__name__)

        def py_yield(code, offset, value):
            if want(code) is None:
                return DISABLE
            on_leave(code, "r", line_of(code, offset), value, None)

        def safe_disable(function):
            def safe(*args):
                if state["dead"]:
                    return DISABLE if function is not py_unwind and function is not py_throw else None
                try:
                    return function(*args)
                except Exception:
                    state["dead"] = True
                    return None
            return safe

        for event, function in (
            (E.PY_START, py_start),
            (E.PY_RESUME, py_resume),
            (E.PY_THROW, py_throw),
            (E.PY_RETURN, py_return),
            (E.PY_YIELD, py_yield),
            (E.PY_UNWIND, py_unwind),
        ):
            mon.register_callback(tool, event, safe_disable(function))
        mon.set_events(tool, E.PY_START | E.PY_RESUME | E.PY_THROW | E.PY_RETURN | E.PY_YIELD | E.PY_UNWIND)
    else:
        import dis

        op = dis.opmap
        RETURN_VALUE = op.get("RETURN_VALUE", -1)
        YIELDS = {op.get("YIELD_VALUE", -1), op.get("YIELD_FROM", -1)}
        YIELD_FROM = op.get("YIELD_FROM", -1)
        old = sys.version_info < (3, 11)

        def opcode_at(code, offset):
            raw = code.co_code
            return raw[offset] if 0 <= offset < len(raw) else -1

        def yielded(frame):
            code, at = frame.f_code, frame.f_lasti
            return opcode_at(code, at) in YIELDS or opcode_at(code, at + 2) == YIELD_FROM

        def profile(frame, event, arg):
            if event == "call":
                code = frame.f_code
                if code.co_name == "<module>":
                    if frame.f_globals.get("__name__") != "__main__":
                        return
                rel = want(code)
                if rel is None:
                    return
                if code.co_flags & CO_GENERATOR_LIKE and (frame.f_lasti >= 0 if old else yielded(frame)):
                    on_resume(code)
                else:
                    on_call(code, rel, lambda: frame)
            elif event == "return":
                code = frame.f_code
                if wanted.get(code) is None and not (code.co_name == "<module>" and want(code)):
                    return
                if code.co_flags & CO_GENERATOR_LIKE and yielded(frame):
                    on_leave(code, "r", frame.f_lineno, arg, None)
                elif opcode_at(code, frame.f_lasti) == RETURN_VALUE:
                    on_leave(code, "r", frame.f_lineno, arg, None)
                else:  # an exception left the frame; its type is not visible to a profiler
                    on_leave(code, "e", frame.f_lineno, None, "Exception")

        safe_profile = guard(profile)
        sys.setprofile(safe_profile)
        threading.setprofile(safe_profile)

    def flusher():
        # a sleeping program writes nothing for a long time: flush what it has anyway
        while True:
            time.sleep(0.1)
            if state["since_flush"]:
                with lock:
                    flush()

    def start_flusher():
        thread = threading.Thread(target=flusher, name="pipelens-recorder-flush", daemon=True)
        thread.start()

    open_out()
    start_flusher()

    def at_fork():
        nonlocal lock
        lock = threading.Lock()  # another thread may have held the old one at the fork
        ident = get_ident()
        for other in list(stacks):
            if other != ident:
                del stacks[other]
        state["count"] = state["depth_drop"] = state["limit_drop"] = 0
        open_out()
        start_flusher()

    if hasattr(os, "register_at_fork"):
        os.register_at_fork(after_in_child=at_fork)

    def at_exit():
        with lock:
            if state["depth_drop"] or state["limit_drop"]:
                state["since_flush"] = 1
            flush()

    atexit.register(at_exit)


def _chain():
    """Run the sitecustomize this one hides (Debian's Python ships one), if there is one."""
    import importlib.machinery
    import importlib.util

    here = os.path.dirname(os.path.realpath(__file__))
    path = [p for p in sys.path if os.path.realpath(p or ".") != here]
    spec = importlib.machinery.PathFinder.find_spec("sitecustomize", path)
    if spec is None or spec.loader is None:
        return
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)


try:
    _install()
except Exception:
    pass
try:
    _chain()
except Exception:
    pass
