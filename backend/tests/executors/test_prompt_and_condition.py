"""Prompt and condition nodes."""

import pytest

from pipelens.flow.schema import ConditionRule
from pipelens.runner.executors.condition import check_rule
from tests.executors.helpers import node, run_node


def prompt_node(template: str, inputs: list, system: str = "", as_messages: bool = False) -> dict:
    settings = {"template": template, "system": system, "as_messages": as_messages}
    out = [("prompt", "messages" if as_messages else "text")]
    return node("prompt", settings, inputs, out)


def test_plain_prompt_writes_dicts_as_json(client):
    result = run_node(client, prompt_node("Data: {{ data }} {{ data.a }}", ["data"]), {"data": {"a": True}})
    assert result.outputs["prompt"] == 'Data: {"a": true} true'


def test_messages_with_and_without_system(client):
    with_system = prompt_node("Q: {{ q }}", ["q"], system="Be brief.", as_messages=True)
    assert run_node(client, with_system, {"q": "hi"}).outputs["prompt"] == [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "Q: hi"},
    ]
    without = prompt_node("Q: {{ q }}", ["q"], as_messages=True)
    assert run_node(client, without, {"q": "hi"}).outputs["prompt"] == [{"role": "user", "content": "Q: hi"}]


@pytest.mark.parametrize("template", ["{{ q.__class__.__mro__ }}", "{{ q.nothing }}"])
def test_sandbox_and_unknown_attributes_fail(client, template):
    result = run_node(client, prompt_node(template, ["q"]), {"q": "x"})
    assert result.error["kind"] == "validation"


VALUE = {"label": "refund", "score": 7, "items": [{"id": "a"}], "flag": True, "none": None}


@pytest.mark.parametrize(
    ("path", "op", "expected_value", "result"),
    [
        ("label", "==", "refund", True),
        ("label", "!=", "refund", False),
        ("score", ">", 5, True),
        ("score", "<", "5", False),
        ("score", ">=", 7, True),
        ("score", "<=", 6.5, False),
        ("items.0.id", "==", "a", True),
        ("items.1.id", "==", "a", False),
        ("label", "contains", "fun", True),
        ("items", "contains", {"id": "a"}, True),
        ("", "contains", "label", True),
        ("label", "matches", "^ref", True),
        ("label", "matches", "^und", False),
        ("score", "exists", None, True),
        ("none", "exists", None, False),
        ("missing", "exists", None, False),
        ("missing", "!=", "x", False),
        ("flag", "==", True, True),
        ("flag", "==", 1, False),
    ],
)
def test_rules(path, op, expected_value, result):
    assert check_rule(VALUE, ConditionRule(path=path, op=op, value=expected_value)) is result


def condition_node(rules: list, combine: str = "all") -> dict:
    return node("condition", {"rules": rules, "combine": combine}, ["value"], ["true", "false"])


RULES = [{"path": "score", "op": ">", "value": 5}, {"path": "label", "op": "==", "value": "other"}]


@pytest.mark.parametrize(("combine", "branch"), [("all", "false"), ("any", "true")])
def test_value_goes_down_one_branch(client, combine, branch):
    result = run_node(client, condition_node(RULES, combine), {"value": VALUE})
    assert result.outputs == {branch: VALUE}


@pytest.mark.parametrize(
    "rule", [{"path": "label", "op": ">", "value": 3}, {"path": "label", "op": "matches", "value": "("}]
)
def test_impossible_rules_fail_the_node(client, rule):
    result = run_node(client, condition_node([rule]), {"value": VALUE})
    assert result.error["kind"] == "validation"
