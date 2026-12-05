"""Інтеграційні тести ADK із підмінною моделлю."""
import asyncio

import pytest

from app.agent import build_workflow
from app.nodes import MAX_DRAFTS, format_issues
from run_cli import run_once
from tests.scripted import ScriptedLlm

SOURCE = "def mean(values):\n    return sum(values) / len(values)"
GOOD = {"summary": "Потрібна перевірка порожнього списку.", "findings": [{
    "line": 2, "severity": "medium", "problem": "Ділення на нуль.",
    "recommendation": "Окремо обробити порожній список."
}]}
BAD = {**GOOD, "findings": [{**GOOD["findings"][0], "line": 97}]}
APPROVE = {"decision": "APPROVE", "comments": []}
REVISE = {"decision": "REVISE", "comments": ["Уточни поведінку для порожнього списку."]}


def run(drafts=None, verdicts=None, source=SOURCE):
    model = ScriptedLlm(model="scripted", script={
        "Роль: автор рев’ю": drafts or [GOOD],
        "Роль: критик коректності": [{"comments": []}],
        "Роль: критик супроводу": [{"comments": []}],
        "Роль: головний рецензент": verdicts or [APPROVE],
    })
    result = asyncio.run(run_once(build_workflow(model), source))
    return result, model.calls


def test_approved_with_both_branches():
    result, calls = run()
    assert result["state"]["stop_reason"] == "approved"
    assert result["state"]["drafts"] == 1
    assert set(calls[1:3]) == {"Роль: критик коректності", "Роль: критик супроводу"}
    assert calls[-1] == "Роль: головний рецензент"
    assert "Рядок 2" in result["state"]["report"]


def test_revision_then_approval():
    result, calls = run(verdicts=[REVISE, APPROVE])
    assert result["state"]["stop_reason"] == "approved"
    assert result["state"]["drafts"] == 2
    assert calls.count("Роль: автор рев’ю") == 2


def test_revision_limit():
    result, calls = run(verdicts=[REVISE])
    assert result["state"]["stop_reason"] == "max_drafts"
    assert len(calls) == MAX_DRAFTS * 4


def test_invalid_line_repaired_before_critics():
    result, calls = run(drafts=[BAD, GOOD])
    assert result["state"]["stop_reason"] == "approved"
    assert calls[:2] == ["Роль: автор рев’ю"] * 2


def test_invalid_line_limit():
    result, calls = run(drafts=[BAD])
    assert result["state"]["stop_reason"] == "invalid_format"
    assert result["state"]["review"] is None
    assert len(calls) == MAX_DRAFTS


@pytest.mark.parametrize("source", ["", "def broken(", "x = 1\n" * 1001])
def test_rejected_without_model(source):
    result, calls = run(source=source)
    assert result["state"]["stop_reason"] == "rejected"
    assert calls == []


def test_line_range_and_schema():
    assert format_issues(GOOD, 2) == []
    assert format_issues(BAD, 2) == ["Номер рядка 97 поза межами 1–2."]
    assert format_issues({}, 2)


def test_solo_uses_same_review_schema():
    from run_cli import run_mode

    model = ScriptedLlm(model="scripted", script={"за один виклик": [GOOD]})
    result = asyncio.run(run_mode(model, SOURCE, "solo"))
    assert result["state"]["review"] == GOOD
    assert result["llm_calls"] == {"solo": 1}
