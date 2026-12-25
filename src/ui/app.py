"""Streamlit Operations Console & Findings Dashboard (Track B · Layer 6)."""

from pathlib import Path

import streamlit as st

from src.agents.base import load_model_configs
from src.audit.c6 import AuditLog
from src.report.demo_workflow import DemoRunResult, run_sample_circular
from src.report.findings import (
    Finding,
    record_decision_1,
    record_decision_2,
    render_highlighted_page,
    submit_correction,
)
from src.report.store import RunStore, TrackBRunResult

st.set_page_config(
    page_title="Regulatory Circular Ops Console",
    layout="wide",
)

st.markdown(
    """
    <style>
    .stApp { background-color: #0e1116; color: #e6edf3; }
    code, pre, .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
    .verdict-pass { color: #3fb950; font-weight: 500; }
    .verdict-warn { color: #d29922; font-weight: 500; }
    .verdict-fail { color: #f85149; font-weight: 500; }
    .drift-badge { border: 1px solid #d29922; padding: 2px 6px; font-family: monospace; }
    .syn-banner {
        border: 1px solid #d29922;
        background-color: #1c1912;
        padding: 8px 12px;
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        margin-bottom: 10px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _demo_to_run_result(demo: DemoRunResult) -> TrackBRunResult:
    return TrackBRunResult(
        trace_id=demo.trace_id,
        mode="synthetic_demo",
        model_ids=demo.model_ids,
        verified_obligations=[f.obligation for f in demo.findings],
        c3_agree=demo.c3_agree,
        c3_summary=demo.c3_summary,
        findings=demo.findings,
        pdf_path=demo.pdf_path,
        elapsed_ms=demo.elapsed_ms,
        audit_verified=demo.audit_verified,
    )


def render_live_run_console(
    audit_log: AuditLog,
    run_result: TrackBRunResult | None = None,
) -> None:
    st.subheader("Surface 1 · Live Run Console")
    configs = load_model_configs()
    st.caption(
        f"Configured Models — A1: {configs['a1'].model} | A2: {configs['a2'].model} | "
        f"A5: {configs['a5'].model} | MID: {configs['mid'].model}"
    )

    chain_ok = audit_log.verify_chain()
    if run_result is not None:
        st.markdown(
            f"`trace_id={run_result.trace_id}` · mode=`{run_result.mode}` · "
            f"elapsed=`{run_result.elapsed_ms} ms` · "
            f"C6 chain=`{'VALID' if chain_ok else 'BROKEN'}`"
        )
        if run_result.document_record is not None:
            rec = run_result.document_record
            st.markdown(
                f"**Document Provenance:** `{rec.document_id}` · type=`{rec.doc_type.value}` · "
                f"relation=`{rec.relation.value}` · pages=`{rec.page_count}` · "
                f"ocr_pages=`{rec.ocr_page_count}` · is_scanned=`{rec.is_scanned_doc}`"
            )
        st.markdown(
            f"**Layer 3 Summary:** A1/C1 grounded=`{len(run_result.verified_obligations)}` · "
            f"C1 rejected=`{len(run_result.rejected_quotes)}` · "
            f"C3=`{run_result.c3_summary}` · "
            f"escalations=`{len(run_result.escalations)}`"
        )
        if run_result.blocked:
            st.error("Pipeline halted on blocking escalation. Resolve escalations before Gate 1.")

    trace_id = run_result.trace_id if run_result is not None else None
    events = audit_log.list_events(trace_id=trace_id)
    if not events:
        st.info(
            "No pipeline events recorded yet. Run `scripts/track_b_e2e.py` or click "
            "'Run Sample Circular' to populate the console."
        )
        return

    actors = sorted({e["actor"] for e in events})
    selected = st.multiselect("Filter by actor", actors, default=actors)
    filtered = [e for e in events if e["actor"] in selected]
    lines = [
        f"{e['created_at']}  [{e['span_id'] or '-'}]  {e['actor']:<12}  "
        f"{e['action']:<28}  {e['outcome']}"
        for e in filtered
    ]
    st.code("\n".join(lines), language="text")


def render_findings_dashboard(
    findings: list[Finding],
    audit_log: AuditLog,
    *,
    pdf_path: Path | None = None,
    trace_id: str = "demo",
    c3_summary: str = "A1 and A2 agreed",
    run_store: RunStore | None = None,
    run_result: TrackBRunResult | None = None,
) -> None:
    st.subheader("Surface 2 · Findings Dashboard & Gate 1")
    if not findings:
        st.info("No findings available. Run Layer 3–5 analysis on a circular first.")
        return

    drift_findings = [f for f in findings if f.is_drift]
    if drift_findings:
        st.markdown("### Policy vs Rule DRIFT (separate category)")
        for f in drift_findings:
            st.markdown(
                f"`{f.finding_id}` · risk=`{f.risk_score}` · "
                f"<span class='drift-badge'>DRIFT · policy_vs_rule</span> · "
                f"`{f.obligation.clause_id}`",
                unsafe_allow_html=True,
            )

    st.markdown("### All Findings (sorted by risk)")
    all_ordered = sorted(findings, key=lambda item: item.risk_score, reverse=True)
    labels = [
        f"{f.finding_id} | risk={f.risk_score} | "
        f"{'DRIFT' if f.is_drift else 'GAP'} | {f.obligation.subject}"
        for f in all_ordered
    ]
    choice = st.selectbox(
        "Select finding to inspect",
        range(len(all_ordered)),
        format_func=labels.__getitem__,
    )
    selected = all_ordered[choice]

    col_left, col_right = st.columns([1.1, 1.0])
    with col_left:
        st.markdown(f"**Quote** (`{selected.obligation.clause_id}`)")
        st.code(selected.obligation.quote, language="text")
        st.markdown(
            f"**Provenance:** `{selected.source_kind}` · confidence=`{selected.min_confidence}` · "
            f"page=`{selected.page}` · bbox=`{selected.bbox}` · "
            f"verified_by=`{selected.verified_by}`"
        )
        st.markdown(f"**C1 Grounding:** `EXACT MATCH` · **A2 Comparison:** `{c3_summary}`")

        if selected.diff.circular_vs_policy:
            st.markdown(
                f"**Circular vs Policy Gaps ({len(selected.diff.circular_vs_policy)}):** "
                + ", ".join(f"{d.field} ({d.kind})" for d in selected.diff.circular_vs_policy)
            )
        if selected.diff.circular_vs_rule:
            st.markdown(
                f"**Circular vs Rule Gaps ({len(selected.diff.circular_vs_rule)}):** "
                + ", ".join(f"{d.field} ({d.kind})" for d in selected.diff.circular_vs_rule)
            )
        if selected.diff.policy_vs_rule:
            st.markdown(
                f"**Policy vs Rule DRIFT ({len(selected.diff.policy_vs_rule)}):** "
                + ", ".join(f"{d.field} ({d.kind})" for d in selected.diff.policy_vs_rule)
            )

        if selected.change_intents:
            st.markdown("**A6 Gap Explanations (non-executable ChangeIntents):**")
            for ci in selected.change_intents:
                version = ci.target.get("version")
                target = f"{ci.target['id']}@{version}" if version else ci.target["id"]
                st.markdown(
                    f"- **`{ci.gap_type}`** · target=`{target}` · "
                    f"direction=`{ci.direction}` · executable=`{ci.executable}`"
                )
                st.code(
                    f"Current:  {ci.current_state}\n"
                    f"Required: {ci.required_state}\n"
                    f"Evidence: {', '.join(ci.evidence)}",
                    language="text",
                )

        if selected.predicate and selected.applicability:
            st.markdown(f"**C4 Applicability ({selected.applicability.value}):**")
            st.code(
                f"{selected.predicate.expression}\n"
                f"evaluated_with={selected.applicability.evaluated_with}",
                language="text",
            )
        if selected.debate:
            st.markdown("**Debate Transcript (A3 / A4 / A5 recommendation):**")
            st.code(
                f"A3: {selected.debate.advocate_argument}\n"
                f"A4: {selected.debate.challenger_argument}\n"
                f"A5 ({selected.debate.ruling}): {selected.debate.reasoning}",
                language="text",
            )

        b1, b2 = st.columns(2)
        with b1:
            if st.button("Decision 1 · Accept Findings", key=f"d1_{selected.finding_id}"):
                record_decision_1(
                    selected,
                    accepted=True,
                    actor="human:compliance",
                    audit_log=audit_log,
                    trace_id=trace_id,
                )
                if run_store is not None and run_result is not None:
                    run_store.save(run_result)
                st.success(f"Decision 1 recorded: {selected.decision_1}")
        with b2:
            if st.button("Decision 2 · Authorise Phase 2", key=f"d2_{selected.finding_id}"):
                record_decision_2(
                    selected,
                    authorised=True,
                    actor="human:compliance",
                    audit_log=audit_log,
                    trace_id=trace_id,
                )
                if run_store is not None and run_result is not None:
                    run_store.save(run_result)
                st.success(f"Decision 2 recorded: {selected.decision_2}")

        with st.expander("Route Correction (creates new version + gold-set case)"):
            wrong_comp = st.selectbox(
                "Component wrong",
                ["layer2_ocr", "layer3_extraction", "layer4_predicate", "layer5_retrieval"],
            )
            new_subj = st.text_input("Corrected subject", value=selected.obligation.subject)
            if st.button("Submit Correction", key=f"corr_{selected.finding_id}"):
                updated = submit_correction(
                    selected,
                    wrong_component=wrong_comp,  # type: ignore[arg-type]
                    corrected_fields={"subject": new_subj},
                    actor="human:compliance",
                    audit_log=audit_log,
                    trace_id=trace_id,
                )
                if run_store is not None and run_result is not None:
                    run_store.save(run_result)
                st.success(f"Created obligation v{updated.version} and appended to gold set.")

    with col_right:
        st.markdown("**PDF Provenance Highlight**")
        if pdf_path and pdf_path.exists() and selected.page and selected.bbox:
            png = render_highlighted_page(pdf_path, selected.page, selected.bbox)
            st.image(
                png,
                caption=(
                    f"PDF Page {selected.page} · source={selected.source_kind} · "
                    f"bbox={selected.bbox}"
                ),
            )
        else:
            st.info(
                "PDF page render appears here when a source PDF, page number, and bbox "
                "are attached."
            )


def main() -> None:
    st.title("Regulatory Circular to Live Rule Engine — Operations Console")
    audit = AuditLog()
    try:
        store = RunStore()

        if st.button("Run Sample Circular", type="primary"):
            demo = run_sample_circular(audit)
            converted = _demo_to_run_result(demo)
            store.save(converted)
            st.session_state["active_trace_id"] = converted.trace_id

        trace_ids = store.list_trace_ids()
        active_run: TrackBRunResult | None = None
        if trace_ids:
            default_idx = 0
            wanted = st.session_state.get("active_trace_id")
            if wanted in trace_ids:
                default_idx = trace_ids.index(wanted)
            chosen_tid = st.selectbox("Persisted Pipeline Run", trace_ids, index=default_idx)
            active_run = store.load(chosen_tid)

        if active_run is not None:
            if active_run.mode in ("synthetic_demo", "offline_deterministic"):
                st.markdown(
                    f"<div class='syn-banner'>"
                    f"MODE: {active_run.mode} — Using Track B synthetic fixtures / "
                    f"test-controlled adapters (NOT Track A ingestion or live NIM calls)."
                    f"</div>",
                    unsafe_allow_html=True,
                )
            render_live_run_console(audit, active_run)
            render_findings_dashboard(
                active_run.findings,
                audit,
                pdf_path=Path(active_run.pdf_path) if active_run.pdf_path else None,
                trace_id=active_run.trace_id,
                c3_summary=active_run.c3_summary,
                run_store=store,
                run_result=active_run,
            )
        else:
            render_live_run_console(audit, None)
            render_findings_dashboard([], audit)
    finally:
        audit.close()


if __name__ == "__main__":
    main()
