"""Перевірки й керування графом без викликів моделі."""
import ast

from google.adk import Context, Event
from pydantic import ValidationError

from .schemas import Review

MAX_DRAFTS = 3
MAX_SOURCE_CHARS = 4000


def intake(ctx: Context, node_input) -> Event:
    parts = getattr(node_input, "parts", None)
    source = "".join(part.text or "" for part in parts) if parts else str(node_input or "")
    ctx.state["drafts"] = 0
    ctx.state["feedback"] = ""
    ctx.state["report"] = ""
    ctx.state["review"] = None
    if not source.strip() or len(source) > MAX_SOURCE_CHARS or "\x00" in source:
        return Event(route="reject", output="Подайте непорожній код Python до 4000 символів.")
    try:
        module = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return Event(route="reject", output="Вхід не є синтаксично коректним кодом Python.")
    if not module.body:
        return Event(route="reject", output="Вхід має містити хоча б одну інструкцію Python.")
    lines = source.splitlines()
    ctx.state["line_count"] = len(lines)
    numbered = "\n".join(f"{i}: {line}" for i, line in enumerate(lines, 1))
    ctx.state["numbered_code"] = numbered
    return Event(route="ok", output=numbered)


def format_issues(value, line_count: int) -> list[str]:
    try:
        review = Review.model_validate(value)
    except ValidationError:
        return ["Чернетка не відповідає схемі Review."]
    return [f"Номер рядка {item.line} поза межами 1–{line_count}."
            for item in review.findings if item.line > line_count]


def format_check(ctx: Context, node_input) -> Event:
    count = ctx.state.get("drafts", 0) + 1
    ctx.state["drafts"] = count
    draft = ctx.state.get("draft")
    issues = format_issues(draft, ctx.state["line_count"])
    if not issues:
        ctx.state["review"] = draft
        return Event(route="ok", output=draft)
    ctx.state["feedback"] = " ".join(issues)
    if count < MAX_DRAFTS:
        return Event(route="fix", output=issues)
    ctx.state["stop_reason"] = "invalid_format"
    return Event(route="publish", output=issues)


def gate(ctx: Context, node_input) -> Event:
    verdict = ctx.state.get("verdict") or {}
    if verdict.get("decision") == "APPROVE":
        ctx.state["stop_reason"] = "approved"
    elif ctx.state["drafts"] < MAX_DRAFTS:
        ctx.state["feedback"] = "\n".join(verdict.get("comments") or ["Перевір суттєві прогалини."])
        return Event(route="revise", output=verdict)
    else:
        ctx.state["stop_reason"] = "max_drafts"
    return Event(route="publish", output=verdict)


def render_report(review: dict | None, reason: str, drafts: int) -> str:
    if not review:
        return f"Коректний результат відсутній. Статус: {reason}."
    findings = [
        f"- Рядок {item['line']} ({item['severity']}) — {item['problem']} "
        f"Рекомендація: {item['recommendation']}"
        for item in review["findings"]
    ]
    return "\n".join([review["summary"], "", *findings,
                      "", f"Статус: {reason}. Чернеток: {drafts}."])


def publish(ctx: Context, node_input) -> Event:
    reason = ctx.state["stop_reason"]
    report = render_report(ctx.state.get("review"), reason, ctx.state["drafts"])
    if reason == "max_drafts":
        notes = (ctx.state.get("verdict") or {}).get("comments") or []
        if notes:
            report += "\nНевиконані зауваження: " + " ".join(notes)
    ctx.state["report"] = report
    return Event(message=report, output=report)


def reject(ctx: Context, node_input) -> Event:
    ctx.state["stop_reason"] = "rejected"
    report = f"Запит відхилено. {node_input}"
    ctx.state["report"] = report
    return Event(message=report)
