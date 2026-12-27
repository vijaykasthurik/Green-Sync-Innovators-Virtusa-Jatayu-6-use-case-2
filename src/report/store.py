"""Persistent storage for Track B end-to-end pipeline runs."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from config.settings import settings
from src.agents.a5_adjudicator import DebateResult
from src.audit.alias import alias_names
from src.checks.c3_coverage import CoverageReport
from src.contracts.document import DocumentRecord
from src.contracts.obligation import Obligation
from src.orchestrator.escalation import Escalation
from src.report.findings import Finding

ExecutionMode = Literal[
    "offline_deterministic",
    "live_service_a",
    "live_service_b",
    "live_service_c",
    "live_nim",  # read only: runs recorded before names were aliased
    "live_typhoon",  # read only
    "live_hybrid",
    "warm_cache_replay",
    "synthetic_demo",
]


def resolve_execution_mode(
    llm_records: list[dict[str, Any]],
    configs: dict[str, Any] | None = None,
    *,
    offline: bool = False,
) -> ExecutionMode:
    """Derive actual execution mode dynamically from resolved providers / offline flag."""
    if offline:
        return "warm_cache_replay"
    providers = {
        str(r.get("provider") or "").strip().lower() for r in llm_records if r.get("provider")
    }
    if not providers and configs:
        providers = {
            str(getattr(cfg, "provider", "") or "").strip().lower()
            for cfg in configs.values()
            if getattr(cfg, "provider", None)
        }
    if len(providers) > 1:
        return "live_hybrid"
    if providers == {"bedrock"}:
        return "live_service_c"
    if providers == {"typhoon"}:
        return "live_service_a"
    return "live_service_b"


def resolve_model_ids(
    llm_records: list[dict[str, Any]],
    configs: dict[str, Any],
) -> dict[str, str]:
    """Return resolved winning model per slot from llm_records, or config if uncalled."""
    out: dict[str, str] = {}
    for slot in ("a1", "a2", "a3", "a4", "a5", "mid"):
        cfg_model = str(getattr(configs.get(slot), "model", "") or "")
        slot_models = [
            str(r["model"]) for r in llm_records if r.get("slot") == slot and r.get("model")
        ]
        out[slot] = slot_models[-1] if slot_models else cfg_model
    return out


class TrackBRunResult(BaseModel):
    trace_id: str
    mode: ExecutionMode
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    document_record: DocumentRecord | None = None
    model_ids: dict[str, str] = Field(default_factory=dict)
    llm_records: list[dict[str, Any]] = Field(default_factory=list)
    verified_obligations: list[Obligation] = Field(default_factory=list)
    rejected_quotes: list[dict[str, Any]] = Field(default_factory=list)
    c3_agree: bool = True
    c3_summary: str = ""
    debates: dict[str, DebateResult] = Field(default_factory=dict)
    escalations: list[Escalation] = Field(default_factory=list)
    coverage_report: CoverageReport | None = None
    conflicts_found: int = 0
    l3_disagreements_count: int = 0
    gate_blocks_count: int = 0
    disputed_count: int = 0
    per_key_telemetry: dict[str, Any] = Field(default_factory=dict)
    http_429_by_key: dict[str, int] = Field(default_factory=dict)
    independence_status: dict[str, Any] = Field(default_factory=dict)
    maker_checker_deltas: dict[str, Any] = Field(default_factory=dict)
    context_packs: list[dict[str, Any]] = Field(default_factory=list)
    clauses: dict[str, dict[str, Any]] = Field(default_factory=dict)
    registry_full_text: str | None = None
    disagreed_clauses: dict[str, dict[str, Any]] = Field(default_factory=dict)
    dispute_details: dict[str, dict[str, Any]] = Field(default_factory=dict)
    quarantined_obligations: list[dict[str, Any]] = Field(default_factory=list)
    annex_summary_links: list[dict[str, str]] = Field(default_factory=list)
    extraction_incomplete: bool = False
    failed_page_details: list[dict[str, Any]] = Field(default_factory=list)
    blocked: bool = False
    findings: list[Finding] = Field(default_factory=list)
    pdf_path: str | None = None
    elapsed_ms: float = 0.0
    audit_verified: bool = False


class RunStore:
    """Persists TrackBRunResult JSON files under storage/runs/ so the UI reads real runs."""

    def __init__(self, runs_dir: Path | None = None) -> None:
        self.runs_dir = runs_dir or (settings.storage_dir / "runs")
        self.runs_dir.mkdir(parents=True, exist_ok=True)

    def save(self, result: TrackBRunResult) -> Path:
        path = self.runs_dir / f"{result.trace_id}.json"
        payload = json.dumps(
            alias_names(result.model_dump(mode="json")), indent=2, ensure_ascii=False
        )
        path.write_text(payload, encoding="utf-8")
        (self.runs_dir / "latest.json").write_text(payload, encoding="utf-8")
        return path

    def load(self, trace_id: str) -> TrackBRunResult | None:
        path = self.runs_dir / f"{trace_id}.json"
        if not path.exists():
            return None
        return TrackBRunResult.model_validate_json(path.read_text(encoding="utf-8"))

    def load_latest(self) -> TrackBRunResult | None:
        path = self.runs_dir / "latest.json"
        if not path.exists():
            return None
        return TrackBRunResult.model_validate_json(path.read_text(encoding="utf-8"))

    def list_trace_ids(self) -> list[str]:
        files = sorted(
            (p for p in self.runs_dir.glob("*.json") if p.name != "latest.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        return [p.stem for p in files]
