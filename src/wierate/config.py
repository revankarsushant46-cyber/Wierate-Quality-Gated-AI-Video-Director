"""Runtime configuration and budget guardrails loaded from environment."""

from __future__ import annotations

import os

from pydantic import BaseModel, Field


class BudgetGuardrails(BaseModel):
    """Hard limits preventing runaway retry loops or unexpected API spend."""

    max_retries_per_shot: int = Field(default=2, ge=0, le=10)
    max_total_cost_usd: float = Field(default=2.0, ge=0.0)
    min_pass_score: float = Field(default=0.75, ge=0.0, le=1.0)


class Settings(BaseModel):
    """Application settings resolved from environment variables."""

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    pexels_api_key: str | None = None
    phai_worker_url: str | None = None
    phai_worker_token: str | None = None
    budget: BudgetGuardrails = Field(default_factory=BudgetGuardrails)

    @classmethod
    def from_env(cls) -> Settings:
        """Load settings safely from process environment without leaking secrets."""
        return cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            pexels_api_key=os.getenv("PEXELS_API_KEY") or None,
            phai_worker_url=os.getenv("PHAI_WORKER_URL") or None,
            phai_worker_token=os.getenv("PHAI_WORKER_TOKEN") or None,
            budget=BudgetGuardrails(
                max_retries_per_shot=int(os.getenv("WIERATE_MAX_RETRIES", "2")),
                max_total_cost_usd=float(os.getenv("WIERATE_MAX_COST_USD", "2.00")),
                min_pass_score=float(os.getenv("WIERATE_MIN_SCORE", "0.75")),
            ),
        )
