"""Запуск системи з термінала зі збереженням звіту і трасування.

uv run python run_cli.py "код Python" [--mode team|solo]
"""

import argparse
import asyncio
import json
import time
from collections import defaultdict
from pathlib import Path

from google.adk import Workflow
from google.adk.runners import InMemoryRunner
from google.genai import types

APP_NAME = "app"


async def run_once(agent, request: str) -> dict:
    """Виконує агента або граф один раз і повертає стан, трасування і метрики."""
    runner = InMemoryRunner(agent=agent, app_name=APP_NAME)
    session = await runner.session_service.create_session(app_name=APP_NAME, user_id="student")
    trace, calls, tokens = [], defaultdict(int), defaultdict(int)
    started = time.perf_counter()
    message = types.Content(role="user", parts=[types.Part(text=request)])
    async for event in runner.run_async(user_id="student", session_id=session.id,
                                        new_message=message):
        text = ""
        if event.content and event.content.parts:
            text = "".join(p.text or "" for p in event.content.parts)
        route = event.actions.route if event.actions else None
        # Події вузлів-функцій мають автором сам граф; їх не рахуємо як виклики LLM
        from_model = text and event.author != "user" and not (
            isinstance(agent, Workflow) and event.author == agent.name)
        if event.usage_metadata or from_model:
            calls[event.author] += 1
        if event.usage_metadata:
            tokens[event.author] += event.usage_metadata.total_token_count or 0
        node = (event.node_info.path or "") if event.node_info else ""
        trace.append({"t": round(time.perf_counter() - started, 3), "author": event.author,
                      "node": node.split("/")[-1], "route": route, "text": text})
    session = await runner.session_service.get_session(
        app_name=APP_NAME, user_id="student", session_id=session.id)
    return {"state": dict(session.state), "trace": trace, "llm_calls": dict(calls),
            "tokens": dict(tokens), "seconds": round(time.perf_counter() - started, 3)}


async def run_mode(model, request: str, mode: str) -> dict:
    from app.agent import build_workflow
    from app.agents import build_solo_agent
    from app.nodes import format_issues, render_report

    builder = build_workflow if mode == "team" else build_solo_agent
    result = await run_once(builder(model), request)
    state = result["state"]
    if mode == "solo":
        review = state.get("solo")
        issues = format_issues(review, len(request.splitlines()))
        state["review"] = review if not issues else None
        state["stop_reason"] = "invalid_format" if issues else "single_call"
        state["report"] = render_report(state["review"], state["stop_reason"], 1)
        state["format_issues"] = issues
    result.update(model=model.model, mode=mode)
    return result


def save_result(result: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def main() -> None:
    from uuid import uuid4
    from app.agent import live_model

    parser = argparse.ArgumentParser(description="Рев’ю коду Python")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("request", nargs="?")
    source.add_argument("--file", type=Path)
    parser.add_argument("--mode", choices=("team", "solo"), default="team")
    args = parser.parse_args()
    code = args.file.read_text(encoding="utf-8") if args.file else args.request
    result = asyncio.run(run_mode(live_model(), code, args.mode))
    path = Path("runs") / f"{args.mode}-{uuid4().hex[:8]}.json"
    save_result(result, path)
    print(result["state"]["report"])
    print(f"Трасу збережено: {path}")


if __name__ == "__main__":
    main()
