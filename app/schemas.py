"""Контракти обміну даними між вузлами."""
from typing import Literal

from pydantic import BaseModel, Field


class Finding(BaseModel):
    line: int = Field(ge=1, description="Номер фізичного рядка вихідного коду, починаючи з 1")
    severity: Literal["low", "medium", "high"]
    problem: str = Field(min_length=1, max_length=280, description="Конкретний дефект або ризик")
    recommendation: str = Field(min_length=1, max_length=350, description="Безпечний спосіб виправити дефект")


class Review(BaseModel):
    summary: str = Field(min_length=1, max_length=350, description="Короткий висновок про якість коду")
    findings: list[Finding] = Field(max_length=6, description="До шести обґрунтованих зауважень")


class Critique(BaseModel):
    comments: list[str] = Field(max_length=4, description="До чотирьох суттєвих уточнень до чернетки")


class Verdict(BaseModel):
    decision: Literal["APPROVE", "REVISE"]
    comments: list[str] = Field(max_length=4, description="Конкретні зміни, потрібні перед схваленням")
