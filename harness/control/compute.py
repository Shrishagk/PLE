"""Wall-clock, token, and retry budget for a single task run."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int | None) -> int | None:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


@dataclass
class Effort:
    max_tool_turns: int = 40
    retries: int = 1
    label: str = "standard"


@dataclass
class Budget:
    """Owns remaining time, wrap-up reserve, token cap, and plateau detection."""

    total_sec: float | None
    reserve_sec: float = 240.0
    plan_share: float = 0.10
    check_share: float = 0.25
    min_step_sec: float = 120.0
    token_cap: int | None = None
    max_steps: int | None = None
    max_fix_rounds: int = 2
    tokens_in: int = 0
    tokens_out: int = 0
    steps: int = 0
    scores: list[float] = field(default_factory=list)

    @classmethod
    def from_session(cls, session: Any) -> Budget:
        total = session.time_left()
        return cls(
            total_sec=total,
            reserve_sec=_env_float("WRAP_UP_SEC", 240.0),
            plan_share=_env_float("PLAN_SHARE", 0.10),
            check_share=_env_float("CHECK_SHARE", 0.25),
            min_step_sec=_env_float("MIN_STEP_SEC", 120.0),
            token_cap=_env_int("TOKEN_CAP", None),
            max_steps=_env_int("MAX_AGENT_STEPS", None),
            max_fix_rounds=int(_env_float("MAX_FIX_ROUNDS", 2)),
        )

    def record(self, tokens_in: int, tokens_out: int) -> None:
        self.tokens_in += int(tokens_in or 0)
        self.tokens_out += int(tokens_out or 0)
        self.steps += 1

    def tokens_used(self) -> int:
        return self.tokens_in + self.tokens_out

    def over_tokens(self) -> bool:
        return self.token_cap is not None and self.tokens_used() >= self.token_cap

    def over_steps(self) -> bool:
        return self.max_steps is not None and self.steps >= self.max_steps

    def wrap_remaining(self, share: float) -> float:
        """Seconds left on the task clock at which this phase should wrap up."""
        if self.total_sec is None:
            return 0.0
        return max(self.total_sec * share, 0.0)

    def plan_until(self) -> float:
        return self.wrap_remaining(1.0 - self.plan_share)

    def work_until(self) -> float:
        return self.wrap_remaining(self.check_share)

    def check_until(self) -> float:
        return self.wrap_remaining(self.check_share / 2.0)

    def time_for(self, session: Any, until: float) -> bool:
        left = session.time_left()
        return left is None or left - until >= self.min_step_sec

    def wrapping(self, session: Any, until: float) -> bool:
        left = session.time_left()
        return left is not None and left < until

    def pick(self, item: Any | None, report: Any | None = None) -> Effort:
        """Scale retries when checks disagree or the item looks hard."""
        retries = 1
        turns = 40
        label = "standard"
        if report is not None and not getattr(report, "ok", True):
            retries = min(self.max_fix_rounds, 2)
            turns = 50
            label = "revise"
        title = (getattr(item, "title", "") or "").lower()
        if any(w in title for w in ("ifc", "clash", "geometry", "drawing", "cad")):
            turns = max(turns, 60)
            label = "heavy"
        if self.over_tokens() or self.over_steps():
            retries = 0
            turns = 10
            label = "low"
        return Effort(max_tool_turns=turns, retries=retries, label=label)

    def allows_retry(self, session: Any, item_retries: int, report: Any | None) -> bool:
        if item_retries <= 0:
            return False
        if self.over_tokens() or self.over_steps():
            return False
        if self.plateau():
            return False
        return self.time_for(session, self.check_until())

    def note_score(self, score: float) -> None:
        self.scores.append(score)

    def plateau(self, window: int = 3, eps: float = 0.02) -> bool:
        if len(self.scores) < window:
            return False
        recent = self.scores[-window:]
        return max(recent) - min(recent) < eps

    def should_finalize(self, session: Any, report: Any | None) -> tuple[bool, str]:
        if report is not None and getattr(report, "ok", False):
            return True, "checks passed"
        if self.over_tokens():
            return True, "token cap"
        if self.over_steps():
            return True, "step cap"
        if self.plateau():
            return True, "score plateau"
        if not self.time_for(session, self.reserve_sec):
            return True, "time reserve"
        return False, ""
