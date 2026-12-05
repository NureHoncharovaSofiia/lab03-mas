"""Граф Google ADK: паралельне рев’ю та обмежений цикл виправлення."""
import os

from dotenv import load_dotenv
from google.adk import Workflow
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.models.base_llm import BaseLlm
from google.adk.workflow import JoinNode
from google.genai import types

from .agents import build_agents
from .nodes import format_check, gate, intake, publish, reject

load_dotenv()
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")


def build_workflow(model: BaseLlm | str) -> Workflow:
    a = build_agents(model)
    reviews = JoinNode(name="join_reviews")
    return Workflow(
        name="code_review_team",
        max_concurrency=2,
        edges=[
            ("START", intake),
            (intake, {"ok": a["author"], "reject": reject}),
            (a["author"], format_check),
            (format_check, {"ok": (a["correctness"], a["maintainability"]),
                            "fix": a["author"], "publish": publish}),
            (a["correctness"], reviews),
            (a["maintainability"], reviews),
            (reviews, a["reviewer"], gate),
            (gate, {"revise": a["author"], "publish": publish}),
        ],
    )


def live_model() -> Gemini:
    return Gemini(model=MODEL, retry_options=types.HttpRetryOptions(attempts=3))


root_agent = build_workflow(live_model())
app = App(root_agent=root_agent, name="app")
