# ruff: noqa: B008  (FastAPI dependency-injection defaults)
"""FastAPI router for the five demo borrower accounts (/api/demo/users).

Returns a summary array only; per-user decisions and source quotes are served by
``GET /api/mockbank/user/{user_id}/current`` (``src/api/lifecycle.py``).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from src.api.auth import SessionCtx, current_session
from src.api.config import get_settings
from src.users.models import DemoUserSummary
from src.users.store import VALID_STAGES, in_cohort, list_demo_users

router = APIRouter(prefix="/api/demo", tags=["demo-users"])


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


@router.get("/users", response_model=list[DemoUserSummary])
def get_demo_users(
    stage: int = Query(..., description="Rollout stage (0, 5, 25, 50, 100)"),
    ctx: SessionCtx = Depends(current_session),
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
