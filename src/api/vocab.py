"""Plain-language vocabulary (work order §6). One sentence tooltip for every status."""

from __future__ import annotations

STATUS = {
    "confirmed": (
        "Confirmed",
        "Both readers listed this requirement the same way and the wording "
        "was found in the circular.",
    ),
    "needs_review": (
        "Needs your review — readers disagree",
        "The two readers did not agree on this requirement, so a person must decide.",
    ),
    "set_aside": (
        "Set aside — wording could not be found in the circular",
        "A reader quoted text "
        "that could not be found word for word in the circular, so it was not used.",
    ),
}

SET_ASIDE_FORMAT = (
    "Set aside — the reader's answer could not be checked",
    "A reader's answer was not in a form the system can check, so it was not used.",
)

RUN_STATUS = {
    "queued": "Waiting to start",
    "starting": "Starting",
    "running": "Checking",
    "succeeded": "Done",
    "failed": "Stopped — something went wrong",
    "cancelled": "Cancelled",
}

ACTION = {
    "require": "Must do",
    "prohibit": "Must not do",
    "permit": "Is allowed to",
    "report": "Must report",
    "disclose": "Must disclose",
}

RULING = {
    "applies": "Judge's ruling: applies",
    "does_not_apply": "Judge's ruling: does not apply",
    "cannot_determine": "Judge's ruling: cannot decide — needs your review",
}

NUMBERS = {
    "match": "Numbers checked twice",
    "mismatch": "Numbers read twice do not match",
    "no_numbers": "No numbers to check",
    "not_checked": "Not checked",
}

COMPARE_LABEL = {
    "circular_policy": "Circular ↔ Bank policy",
    "circular_rule": "Circular ↔ System rule",
    "policy_rule": "Bank policy ↔ System rule (mismatch check)",
}

COMPARE_DIFF_TEXT = {
    "circular_policy": "Policy does not yet reflect the circular",
    "circular_rule": "System rule does not yet reflect the circular",
    "policy_rule": "Policy and system rule do not match",
}

NOT_COMPARED = {
    "not_compared_missing_policy": "Not checked — no bank policy was included",
    "not_compared_missing_rule": "Not checked — no system rule found",
    "not_compared_missing_both": "Not checked — no bank policy or system rule found",
    "not_compared_missing_circular": "Not checked — the requirement could not be read",
    "skipped": "Not checked — the check stopped before comparing this requirement",
}

# The check stops before comparing for several reasons. The finding records which one it was.
STOPPED = {
    "conflict": "Not checked — it conflicts with a requirement already in force",
    "failed_page": "Not checked — part of the page it is on could not be read",
    "not_a_requirement": "Not checked — the readers disagreed, and the ruling was that it does not apply",  # noqa: E501 (user-facing sentence)
    "undecided": "Not checked — the two readers disagreed, and a person has to decide first",
    "not_applicable": "Not checked — it does not apply to this bank",
}

CHANGE_TYPE = {
    "policy_redraft": ("policy", "Update bank policy"),
    "rule_change": ("rule", "Update system rule"),
    "policy_vs_rule_drift": ("mismatch", "Fix mismatch between policy and rule"),
    "conflict": ("conflict", "Resolve conflict with a requirement in force"),
}

DIFF_KIND = {
    "threshold_moved": "Amount or limit is different",
    "condition_absent": "A condition is missing",
    "exception_missing": "An exception is missing",
    "action_differs": "What must be done is different",
    "date_differs": "The date is different",
}

REVIEW_REASON = {
    "has_ocr": "Read from a scanned page",
    "is_scanned_doc": "The circular is a scanned document",
    "requires_review": "Marked for a person to confirm",
    "l3_disputed_a5_applies": "Readers disagreed; the Judge ruled it applies",
}

ROLE_WHO = {
    "TrackA": "Document reader",
    "A1": "First reader",
    "A2": "Second reader",
    "C1": "Fact checker",
    "C2": "Fact checker",
    "C3": "Compare readers",
    "C3_coverage": "Gap finder",
    "C4": "Applicability check",
    "C5": "Comparison engine",
    "A3": "Advocate",
    "A4": "Challenger",
    "A5": "Judge",
    "A6": "Change drafter",
    "Gate": "Safety gate",
    "Layer4": "Second opinion",
    "Layer6": "Results",
    "Orchestrator": "Coordinator",
    "POLICY_EXTRACT": "Policy reader",
    "watchdog": "Watchdog",
}

AUDIT_VERIFIED = "Record complete and untampered"
SAME_FAMILY_FLAG = "Both readers use the same kind of AI — agreement is weaker evidence"
DEBATE_SAME_FAMILY_FLAG = (
    "Advocate and Challenger use the same kind of AI — the second opinion is weaker evidence"
)

AUDIT_ACTIONS = (
    "rule.draft.created",
    "rule.status.changed",
    "rule.validated",
    "backtest.started",
    "backtest.completed",
    "backtest.selftest",
    "impact.computed",
    "gate2.signed",
    "gate2.completed",
    "shadow.started",
    "shadow.completed",
    "rollout.advance",
    "rollout.rollback",
    "rollout.halt",
    "rulebook.fetched",
    "rulebook.update.approved",
    "rulebook.update.rejected",
    "issue.reported",
    "issue.actioned",
)


def review_reason(code: str) -> str:
    if code.startswith("low_confidence:"):
        return "Scanned page — please double-check"
    if code.startswith("applicability:"):
        val = code.split(":", 1)[1]
        return {
            "FALSE": "May not apply to your bank",
            "UNKNOWN": "Bank details missing to tell if it applies",
        }.get(val, "Applicability unclear")
    return REVIEW_REASON.get(code, "Needs a person to confirm")
