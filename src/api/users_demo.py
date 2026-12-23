"""FastAPI router for the five demo borrower accounts (/api/demo/users)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from src.api.config import get_settings
from src.users.models import DecisionView, DemoUserState, DemoUserSummary, SourceView
from src.users.store import VALID_STAGES, get_demo_user, in_cohort, list_demo_users

router = APIRouter(prefix="/api/demo", tags=["demo-users"])

DECISION_ENGINE_UNAVAILABLE = "decision engine not available"

# Optional hook injected by integration / tests once Sudharsan's decision endpoint lands.
# Expected signature: (user_id: str) -> dict | None with keys "decision" and "source".
DecisionFetcher = Callable[[str], dict[str, Any] | None]
_decision_fetcher: DecisionFetcher | None = None


def set_decision_fetcher(fetcher: DecisionFetcher | None) -> None:
    """Configure or clear the decision-engine lookup callback (used for integration/tests)."""
    global _decision_fetcher
    _decision_fetcher = fetcher


def _db_path():
    return get_settings().data_dir / "demo_users.db"


def _validate_stage(stage: int) -> int:
    if stage not in VALID_STAGES:
        raise HTTPException(
            422,
            detail={
                "code": "invalid_stage",
                "message": f"Rollout stage must be one of {list(VALID_STAGES)}.",
            },
        )
    return stage


def _fetch_current_decision(
    user_id: str,
) -> tuple[DecisionView | None, SourceView | None, str | None]:
    if _decision_fetcher is None:
        return None, None, DECISION_ENGINE_UNAVAILABLE
    payload = _decision_fetcher(user_id)
    if not payload or payload.get("decision") is None:
        reason = (payload or {}).get("reason") or DECISION_ENGINE_UNAVAILABLE
        return None, None, reason
    decision = DecisionView.model_validate(payload["decision"])
    raw_source = payload.get("source")
    source = SourceView.model_validate(raw_source) if raw_source is not None else None
    return decision, source, None


@router.get("/users", response_model=list[DemoUserSummary])
def get_demo_users(
    stage: int = Query(0, description="Rollout stage (0, 5, 25, 50, 100)"),
) -> list[DemoUserSummary]:
    """List the five seeded demo borrower accounts with cohort membership at ``stage``."""
    _validate_stage(stage)
    users = list_demo_users(_db_path())
    return [
        DemoUserSummary(
            user_id=u.user_id,
            name=u.name,
            customer_id=u.customer_id,
            segment=u.segment,
            in_cohort=in_cohort(u.user_id, stage),
            current_stage=stage,
        )
        for u in users
    ]


@router.get("/users/{user_id}", response_model=DemoUserState)
def get_single_demo_user(
    user_id: str,
    stage: int = Query(0, description="Rollout stage (0, 5, 25, 50, 100)"),
) -> DemoUserState:
    """Return one demo borrower's state, current decision, and circular source quote."""
    _validate_stage(stage)
    user = get_demo_user(user_id, _db_path())
    if user is None:
        raise HTTPException(
            404,
            detail={"code": "not_found", "message": f"Demo user {user_id!r} not found."},
        )
    decision, source, reason = _fetch_current_decision(user.user_id)
    return DemoUserState(
        user_id=user.user_id,
        name=user.name,
        customer_id=user.customer_id,
        segment=user.segment,
        in_cohort=in_cohort(user.user_id, stage),
        current_stage=stage,
        decision=decision,
        source=source,
        reason=reason,
    )
