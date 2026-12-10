"""A fake `claude` program for tests. Never calls a model.

Behaviour comes from environment variables:
    FAKE_CLAUDE_MODE  what to do (see the branches below)
    FAKE_CLAUDE_DIR   folder for the call log (calls.jsonl) and other shared files
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

MODE = os.environ.get("FAKE_CLAUDE_MODE", "ok")
DIR = Path(os.environ["FAKE_CLAUDE_DIR"])


def emit(event: dict) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def init(source: str = "none") -> None:
    emit({"type": "system", "subtype": "init", "apiKeySource": source, "model": "claude-haiku-5-5", "tools": []})


def delta(text: str) -> None:
    emit({"type": "stream_event", "parent_tool_use_id": None,
          "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}}})


def result(text: str = "", *, error: bool = False, status=None, cost: float = 0.0012) -> None:
    emit({"type": "result", "subtype": "success", "is_error": error, "result": text, "stop_reason": "end_turn",
          "api_error_status": status, "total_cost_usd": cost,
          "usage": {"input_tokens": 3, "cache_creation_input_tokens": 10, "cache_read_input_tokens": 7,
                    "output_tokens": 5}})


def answer(*pieces: str) -> None:
    init()
    for piece in pieces:
        delta(piece)
    result("".join(pieces))


def auth_status() -> int:
    if MODE == "logged_out":
        print(json.dumps({"loggedIn": False, "authMethod": "none", "apiProvider": "firstParty"}))
        return 1
    method = "api_key" if MODE == "auth_api_key" else "claude.ai"
    print(json.dumps({"loggedIn": True, "authMethod": method, "apiProvider": "firstParty"}))
    return 0


def main() -> int:
    if sys.argv[1:3] == ["auth", "status"]:
        return auth_status()
    prompt = sys.stdin.read()
    with open(DIR / "calls.jsonl", "a") as log:
        log.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(), "stdin": prompt, "pid": os.getpid(),
                              "env": sorted(os.environ)}) + "\n")
    if MODE == "ok":
        answer("hello", " world")
    elif MODE == "init_key":
        init("ANTHROPIC_API_KEY")
        delta("should never be seen")
        result("should never be seen")
    elif MODE == "no_init":
        delta("who am I")
        result("who am I")
    elif MODE == "limit":
        init()
        emit({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour"}})
        result("You've hit your limit", error=True, status=429)
    elif MODE == "hang":
        init()
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        (DIR / "pids").write_text(f"{os.getpid()} {child.pid}")
        time.sleep(60)
    elif MODE == "fail_then_ok":
        counter = DIR / "count"
        count = int(counter.read_text()) if counter.exists() else 0
        counter.write_text(str(count + 1))
        if count == 0:
            init()
            emit({"type": "system", "subtype": "api_retry", "attempt": 1, "max_retries": 1, "error": "overloaded"})
            result("API Error: overloaded", error=True, status=529)
        else:
            answer("fine")
    elif MODE == "fail_after_token":
        init()
        delta("half")
        result("API Error: server error", error=True, status=500)
    elif MODE == "json_ok":
        answer('{"a": ', "1}")
    elif MODE == "json_fenced":
        answer('```json\n{"a": 1}\n```')
    elif MODE == "json_bad":
        answer("not json")
    elif MODE == "slow":
        running = DIR / "running"
        running.mkdir(exist_ok=True)
        me = running / str(os.getpid())
        me.touch()
        with open(DIR / "concurrent", "a") as out:
            out.write(f"{len(list(running.iterdir()))}\n")
        time.sleep(0.4)
        me.unlink()
        answer("done")
    elif MODE == "crash":
        sys.stderr.write("boom\n")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
