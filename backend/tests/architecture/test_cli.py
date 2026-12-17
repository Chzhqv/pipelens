"""--architecture and --stats of the importer command line."""

import json

from pipelens.importer import cli
from tests.importer.helpers import REPO_ROOT

TS = str(REPO_ROOT / "samples" / "support_bot_ts")


def run(capsys, monkeypatch, tmp_path, *flags):
    monkeypatch.setenv("PIPELENS_DATA_DIR", str(tmp_path / "data"))
    assert cli.main([TS, *flags]) == 0
    return json.loads(capsys.readouterr().out)


def test_stats_gives_the_counts(capsys, monkeypatch, tmp_path):
    stats = run(capsys, monkeypatch, tmp_path, "--stats")
    assert set(stats) == {"functions_parsed", "functions_on_map", "calls", "calls_linked", "calls_outside", "calls_untraced"}
    assert stats["calls"] == stats["calls_linked"] + stats["calls_outside"] + stats["calls_untraced"]
    assert stats["functions_parsed"] == 14


def test_architecture_prints_parts_and_links(capsys, monkeypatch, tmp_path):
    out = run(capsys, monkeypatch, tmp_path, "--architecture")
    assert out["parts"] and out["links"]
