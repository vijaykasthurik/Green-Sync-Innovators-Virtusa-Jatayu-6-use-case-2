import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.checks.c3_comparator import (
    _is_actor_subject,
    _subject_similarity,
    _token_jaccard,
    normalise_amount,
)
from src.contracts.obligation import Obligation, ThresholdSpec

ComparisonStatus = Literal[
    "compared",
    "not_compared_missing_circular",
    "not_compared_missing_policy",
    "not_compared_missing_rule",
    "not_compared_missing_both",
    "skipped",
]


class NormalisedForm(BaseModel):
    subject: str
    condition: str | None = None
    threshold: ThresholdSpec | None = None
    action: str
    exceptions: list[str] = Field(default_factory=list)
    effective_date: date | None = None
    quote: str = ""  # the sentence it was read from; empty for a rule


class Difference(BaseModel):
    field: str
    left: Any
    right: Any
    kind: Literal[
        "threshold_moved",
        "condition_absent",
        "exception_missing",
        "action_differs",
        "date_differs",
    ]


class DiffReport(BaseModel):
    circular_vs_policy: list[Difference] = Field(default_factory=list)
    circular_vs_rule: list[Difference] = Field(default_factory=list)
    policy_vs_rule: list[Difference] = Field(default_factory=list)  # <- DRIFT. Its own category.
    circular_vs_policy_status: ComparisonStatus = "compared"
    circular_vs_rule_status: ComparisonStatus = "compared"
    policy_vs_rule_status: ComparisonStatus = "compared"

    @property
    def has_drift(self) -> bool:
        return bool(self.policy_vs_rule)


def _norm_str(s: str | None) -> str:
    return " ".join((s or "").lower().split())


def _norm_threshold(t: ThresholdSpec | None) -> tuple[Any, str] | None:
    if t is None:
        return None
    return (normalise_amount(t.value, t.unit), t.comparator)


def _diff_pair(left: NormalisedForm | None, right: NormalisedForm | None) -> list[Difference]:
    if left is None or right is None:
        return []
    diffs: list[Difference] = []

    if _norm_str(left.action) != _norm_str(right.action):
        diffs.append(
            Difference(
                field="action",
                left=left.action,
                right=right.action,
                kind="action_differs",
            )
        )

    if _norm_threshold(left.threshold) != _norm_threshold(right.threshold):
        diffs.append(
            Difference(
                field="threshold",
                left=left.threshold.model_dump() if left.threshold else None,
                right=right.threshold.model_dump() if right.threshold else None,
                kind="threshold_moved",
            )
        )

    if _norm_str(left.condition) != _norm_str(right.condition):
        diffs.append(
            Difference(
                field="condition",
                left=left.condition,
                right=right.condition,
                kind="condition_absent",
            )
        )

    e_left = sorted(_norm_str(e) for e in left.exceptions)
    e_right = sorted(_norm_str(e) for e in right.exceptions)
    if e_left != e_right:
        diffs.append(
            Difference(
                field="exceptions",
                left=left.exceptions,
                right=right.exceptions,
                kind="exception_missing",
            )
        )

    if left.effective_date != right.effective_date:
        diffs.append(
            Difference(
                field="effective_date",
                left=left.effective_date.isoformat() if left.effective_date else None,
                right=right.effective_date.isoformat() if right.effective_date else None,
                kind="date_differs",
            )
        )
    return diffs


def obligation_to_normalised(ob: Obligation) -> NormalisedForm:
    return NormalisedForm(
        subject=ob.subject,
        condition=ob.condition,
        threshold=ob.threshold,
        action=ob.action,
        exceptions=ob.exceptions,
        effective_date=ob.effective_date,
        quote=ob.quote,
    )


class RuleRecord(BaseModel):
    rule_id: str
    version: int = 1
    status: str = "live"
    description: str = ""
    dsl: str = ""
    action: str | None = None
    subject: str | None = None
    document_id: str | None = None
    keywords: list[str] = Field(default_factory=list)
    threshold: ThresholdSpec | None = None
    exceptions: list[str] = Field(default_factory=list)
    linked_policy_clause: str | None = None
    effective_date: date | None = None
    last_changed: date | None = None
    # Formed from the bank's own policy text. Not a field of ``RuleVersion``, so not dumped.
    copied_from_policy: bool = Field(default=False, exclude=True)


class RuleResolution(BaseModel):
    """Explicit, auditable record of how a deployed rule resolved to a clause/obligation."""

    matched: bool
    rule_id: str | None = None
    matched_via: Literal[
        "exact_circular_clause_id",
        "exact_policy_clause_id",
        "obligation_semantic_match",
        "unmatched",
    ]
    reason: str
    matched_tokens: list[str] = Field(default_factory=list)


_DSL_IF_THEN_RE = re.compile(
    r"^\s*(?:IF|WHEN)\s+(.+?)\s*(?:THEN|:)\s+(.+?)\s*$",
    re.IGNORECASE | re.DOTALL,
)
_DSL_SUFFIX_IF_RE = re.compile(r"^\s*(.+?)\s+(?:IF|WHEN)\s+(.+?)\s*$", re.IGNORECASE | re.DOTALL)
_DSL_EXCEPT_RE = re.compile(r"\b(?:UNLESS|EXCEPT)\s+(.+?)(?:$|\bTHEN\b)", re.IGNORECASE)
_DSL_THRESHOLD_RE = re.compile(
    r"\b[a-z_][a-z0-9_]*\s*(<=|>=|<|>)\s*(?:₹|rs\.?|inr)?\s*(\d+(?:,\d+)*(?:\.\d+)?)"
    r"(?:\s*(lakhs?|lacs?|crores?|cr|days?|working_days|%|percent|inr|rs\.?))?",
    re.IGNORECASE,
)


def _extract_dsl_parts(dsl: str) -> tuple[str | None, str]:
    text = (dsl or "").strip()
    if not text:
        return None, ""
    m = _DSL_IF_THEN_RE.match(text)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    m_suf = _DSL_SUFFIX_IF_RE.match(text)
    if m_suf:
        return m_suf.group(2).strip(), m_suf.group(1).strip()
    return None, text


def _extract_dsl_condition(dsl: str) -> str | None:
    cond, _ = _extract_dsl_parts(dsl)
    if cond:
        cond = _DSL_EXCEPT_RE.sub("", cond).strip()
    return cond or None


def _extract_dsl_exceptions(dsl: str) -> list[str]:
    return [m.strip(" .;") for m in _DSL_EXCEPT_RE.findall(dsl or "") if m.strip(" .;")]


def _extract_dsl_threshold(dsl: str) -> ThresholdSpec | None:
    m = _DSL_THRESHOLD_RE.search(dsl or "")
    if not m:
        return None
    comp = m.group(1)
    num = float(m.group(2).replace(",", ""))
    raw_unit = (m.group(3) or "").strip()
    if raw_unit:
        val = normalise_amount(num, raw_unit)
        u_low = raw_unit.lower()
        if any(k in u_low for k in ("lakh", "lac", "crore", "cr", "inr", "rs")):
            unit = "INR"
        elif "%" in u_low or "percent" in u_low:
            unit = "%"
        else:
            unit = raw_unit
    else:
        val = num
        unit = "INR"
    clean_val: int | float | str = int(val) if isinstance(val, float) and val.is_integer() else val
    return ThresholdSpec(value=clean_val, unit=unit, comparator=comp)  # type: ignore[arg-type]


def _infer_rule_action(
    dsl: str,
    explicit_action: str | None = None,
) -> Literal["require", "prohibit", "permit", "report", "disclose"]:
    if explicit_action and explicit_action.strip().lower() in (
        "require",
        "prohibit",
        "permit",
        "report",
        "disclose",
    ):
        return explicit_action.strip().lower()  # type: ignore[return-value]
    _, then_part = _extract_dsl_parts(dsl)
    low = then_part.lower()
    if any(
        tok in low
        for tok in (
            "prohibit",
            "forbid",
            "ban",
            "disallow",
            "deny",
            "shall not",
            "must not",
            "not require",
            "= 0",
            "= false",
            "!= true",
            "no_",
            "waive",
        )
    ):
        return "prohibit"
    if "report" in low:
        return "report"
    if "disclose" in low:
        return "disclose"
    if any(tok in low for tok in ("permit", "allow", "approve", "may ")):
        return "permit"
    return "require"


def _rule_threshold(rec: RuleRecord) -> ThresholdSpec | None:
    """The rule's limit, on the side its own text applies it.

    A drafted rule records the circular's threshold ("up to 20 lakh"). Its text may meet that by
    demanding something above 20 lakh, and next to the rule's action only the text is true.
    """
    in_text = _extract_dsl_threshold(rec.dsl)
    if rec.threshold is None or in_text is None:
        return rec.threshold or in_text
    if normalise_amount(rec.threshold.value, rec.threshold.unit) != normalise_amount(
        in_text.value, in_text.unit
    ):
        return rec.threshold
    return rec.threshold.model_copy(update={"comparator": in_text.comparator})


def rule_to_normalised(rule: RuleRecord | dict[str, Any]) -> NormalisedForm:
    """Convert a live rule repository entry into a C5 NormalisedForm."""
    rec = rule if isinstance(rule, RuleRecord) else RuleRecord.model_validate(rule)
    return NormalisedForm(
        subject=rec.description or rec.rule_id,
        condition=_extract_dsl_condition(rec.dsl),
        threshold=_rule_threshold(rec),
        action=_infer_rule_action(rec.dsl, rec.action),
        exceptions=rec.exceptions or _extract_dsl_exceptions(rec.dsl),
        effective_date=rec.effective_date,  # the day it was last edited is not this date
    )


def load_rule_repository(
    path: str | Path,
) -> tuple[dict[str, NormalisedForm], dict[str, RuleRecord]]:
    """Load live rules from a rule repository JSON into C5 NormalisedForm and RuleRecord maps."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        items = raw.get("rules") or raw.get("items") or raw.get("data") or []
    else:
        items = raw
    forms: dict[str, NormalisedForm] = {}
    records: dict[str, RuleRecord] = {}
    for item in items:
        rec = RuleRecord.model_validate(item)
        if rec.status.lower() not in ("live", "active", "enabled"):
            continue
        nf = rule_to_normalised(rec)
        forms[rec.rule_id] = nf
        records[rec.rule_id] = rec
        # A rule formed from a policy never takes the place of the bank's own rule.
        held = records.get(rec.linked_policy_clause or "")
        if held is not None and not held.copied_from_policy and rec.copied_from_policy:
            continue
        if rec.linked_policy_clause:
            forms[rec.linked_policy_clause] = nf
            records[rec.linked_policy_clause] = rec
    return forms, records


def _pair_status(
    left: NormalisedForm | None,
    right: NormalisedForm | None,
    missing_left: ComparisonStatus,
    missing_right: ComparisonStatus,
) -> ComparisonStatus:
    if left is None and right is None:
        return "not_compared_missing_both"
    if left is None:
        return missing_left
    if right is None:
        return missing_right
    return "compared"


def diff_forms(
    circular: NormalisedForm | None,
    policy: NormalisedForm | None,
    rule: NormalisedForm | None,
) -> DiffReport:
    """Deterministic C5 structural diff across circular, policy, and live rule."""
    return DiffReport(
        circular_vs_policy=_diff_pair(circular, policy),
        circular_vs_rule=_diff_pair(circular, rule),
        policy_vs_rule=_diff_pair(policy, rule),
        circular_vs_policy_status=_pair_status(
            circular,
            policy,
            "not_compared_missing_circular",
            "not_compared_missing_policy",
        ),
        circular_vs_rule_status=_pair_status(
            circular,
            rule,
            "not_compared_missing_circular",
            "not_compared_missing_rule",
        ),
        policy_vs_rule_status=_pair_status(
            policy,
            rule,
            "not_compared_missing_policy",
            "not_compared_missing_rule",
        ),
    )


_BOILERPLATE_TOKENS = frozenset(
    {
        "all",
        "and",
        "any",
        "bank",
        "banks",
        "based",
        "borrower",
        "borrowers",
        "credit",
        "extended",
        "facilities",
        "facility",
        "for",
        "in",
        "lakh",
        "lakhs",
        "loan",
        "loans",
        "may",
        "mse",
        "mses",
        "msme",
        "not",
        "of",
        "on",
        "or",
        "per",
        "rs",
        "sanctioned",
        "sector",
        "shall",
        "the",
        "to",
        "unit",
        "units",
        "up",
    }
)

_DOMAIN_ALIASES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bmicro,?\s+small\s+(?:and|or)\s+medium\s+enterprises?\b"), "mse"),
    (re.compile(r"\bmicro\s+(?:and|or)\s+small\s+enterprises?\b"), "mse"),
    (re.compile(r"\bm\.?s\.?m\.?e\.?s?\b"), "mse"),
    (re.compile(r"\bm\.?s\.?e\.?s?\b"), "mse"),
    (re.compile(r"\bpre[\s-]+payments?\b"), "prepayment"),
    (re.compile(r"\bforeclosures?\b"), "prepayment"),
    (re.compile(r"\bfloating[\s-]+rate\b"), "floating rate"),
    (re.compile(r"\bcollateral[\s-]+free\b"), "collateral free"),
    (re.compile(r"\bcredit\s+facilit(?:y|ies)\b"), "loan"),
    (re.compile(r"\bfacilit(?:y|ies)\b"), "loan"),
    (re.compile(r"\badvances?\b"), "loan"),
    (re.compile(r"\bcredits?\b"), "loan"),
    (re.compile(r"\bloans?\b"), "loan"),
    (re.compile(r"\bcharges?\b|\bfees?\b|\bpenalt(?:y|ies)\b"), "charge"),
    (re.compile(r"\bunits?\b|\bborrowers?\b"), "borrower"),
)


def _normalise_domain_text(raw: str) -> str:
    txt = raw.lower()
    for pat, repl in _DOMAIN_ALIASES:
        txt = pat.sub(repl, txt)
    return " ".join(re.sub(r"[^a-z0-9-]+", " ", txt).split())


def _topic_tokens_from_text(raw: str) -> set[str]:
    norm = _normalise_domain_text(raw)
    return {t for t in norm.split() if len(t) > 2 and t not in _BOILERPLATE_TOKENS}


def _topic_tokens(ob: Obligation) -> set[str]:
    return _topic_tokens_from_text(f"{ob.subject} {ob.condition or ''} {ob.quote}")


_GENERIC_RULE_MODIFIERS = frozenset(
    {
        "sanction",
        "free",
        "limit",
        "limits",
        "maximum",
        "minimum",
        "general",
        "guidelines",
        "guideline",
        "circular",
        "policy",
        "norm",
        "norms",
        "terms",
        "condition",
        "conditions",
        "provision",
        "provisions",
    }
)
_RULE_SEGMENT_TOKENS = frozenset(
    {
        "mse",
        "msme",
        "ucb",
        "rrb",
        "nbfc",
        "gold",
        "silver",
        "ornaments",
        "jewellery",
        "deposit",
        "deposits",
        "fixed",
        "housing",
        "education",
        "vehicle",
    }
)
_COLLATERAL_FREE_RE = re.compile(r"\bcollateral[\s-]+free\b", re.IGNORECASE)
_SUBJECT_NOISE_RE = re.compile(
    r"\b(?:the|a|an|for|to|of|in|on|with|under|by|from|as|into|up|upto|per|"
    r"case|sector|unit|units|loan|loans|credit|facility|facilities|bank|banks|"
    r"borrower|borrowers|extended|sanctioned|accepting|acceptance|dispensing|"
    r"increase|limit|limits|amount|prohibition|mandate)\b",
    re.IGNORECASE,
)


def _rule_match_tokens(raw: str) -> tuple[set[str], set[str]]:
    """Return (substantive_tokens, segment_tokens) for rule alignment without single-word traps."""
    collapsed = _COLLATERAL_FREE_RE.sub("collateral", raw.lower())
    norm = _normalise_domain_text(collapsed)
    raw_words = {w for w in norm.split() if len(w) > 2}
    segments = raw_words & _RULE_SEGMENT_TOKENS
    substantive = {
        w
        for w in raw_words
        if w not in _BOILERPLATE_TOKENS
        and w not in _GENERIC_RULE_MODIFIERS
        and w not in _RULE_SEGMENT_TOKENS
    }
    return substantive, segments


def _clean_rule_subject(raw: str | None) -> str:
    collapsed = _COLLATERAL_FREE_RE.sub("collateral", (raw or "").lower())
    norm = _normalise_domain_text(collapsed)
    return " ".join(w for w in norm.split() if not _SUBJECT_NOISE_RE.fullmatch(w))


MIN_POLICY_TOPIC_OVERLAP = 2
MIN_POLICY_TOPIC_JACCARD_LOW = 0.15
MIN_POLICY_TOPIC_JACCARD_HIGH = 0.25
MIN_POLICY_TOPIC_JACCARD = 0.20  # legacy alias
# Calibrated from real apples-to-apples cosine scores per embedding backend:
#   - embed_primary:   correct [0.7363, 0.7844] | wrong [0.5043, 0.6646] | gap +0.072 -> 0.70
#   - embed_secondary: correct [0.5923, 0.6226] | wrong [0.2171, 0.5092] | gap +0.083 -> 0.55
MIN_POLICY_EMBED_SCORE = 0.70
MIN_POLICY_EMBED_SCORE_BY_BACKEND: dict[str, float] = {
    "embed_primary": 0.70,
    "embed_secondary": 0.55,
}


def _embed_floor_for_hit(hit: Any, default_floor: float) -> float:
    backend = str(getattr(hit, "embedding_backend", "") or "")
    for alias, floor in MIN_POLICY_EMBED_SCORE_BY_BACKEND.items():
        if alias in backend:
            return floor
    return default_floor


_HEADING_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "into",
        "that",
        "this",
        "para",
        "part",
        "annex",
        "section",
    }
)


_DOMAIN_VARIANT_MAP = {
    "msme": "mse",
    "msmes": "mse",
    "mses": "mse",
    "micro": "mse",
}


def _heading_key_terms(clause_id: str) -> set[str]:
    """Extract normalized substantive key terms (>=3 chars) from a clause_id's heading slug."""
    if not clause_id or "::" not in clause_id:
        return set()
    tail = clause_id.rsplit("::", 1)[-1]
    out: set[str] = set()
    for w in re.split(r"[^a-z]+", tail.lower()):
        if len(w) < 3 or w in _HEADING_STOPWORDS:
            continue
        out.add(_DOMAIN_VARIANT_MAP.get(w, w))
    return out


def _unit_family(thr: Any) -> str | None:
    """Map a threshold dict's unit to a coarse family: money, time, percent, or None."""
    if not isinstance(thr, dict):
        return None
    u = str(thr.get("unit") or "").lower().replace("_", " ").strip()
    if not u:
        return None
    if any(k in u for k in ("inr", "rs", "rupee", "lakh", "crore", "usd", "eur")):
        return "money"
    if any(k in u for k in ("day", "month", "year", "week", "hour")):
        return "time"
    if "%" in u or "percent" in u or "bps" in u:
        return "percent"
    return u


def select_best_policy_hit(
    ob: Obligation,
    hits: list[Any],
    *,
    policy_forms: dict[str, NormalisedForm] | None = None,
    min_topic_overlap: int = MIN_POLICY_TOPIC_OVERLAP,
    min_topic_jaccard: float = MIN_POLICY_TOPIC_JACCARD,
    min_embed_score: float = MIN_POLICY_EMBED_SCORE,
) -> str:
    """Accept a policy clause match only when ALL general criteria hold:

    1. Key-term/topic overlap >= ``min_topic_overlap`` (default 2).
    2. Compatible threshold unit family when both sides carry a threshold.
    3. Topic Jaccard >= ``min_topic_jaccard`` (default 0.20) OR embedding score >=
       ``min_embed_score`` (default 0.65), with at least one core subject/condition match.

    Otherwise returns ``"unmatched-policy"`` (fail-closed: no confident match).
    """
    if not hits:
        return "unmatched-policy"
    ob_topics = _topic_tokens(ob)
    ob_core_topics = _topic_tokens_from_text(f"{ob.subject} {ob.condition or ''}")
    ob_unit = _unit_family(getattr(ob, "threshold", None))
    ob_subj_tokens = set(_normalise_domain_text(ob.subject).split()) - {
        "the",
        "a",
        "an",
        "for",
        "to",
    }
    best_cid = "unmatched-policy"
    best_score: tuple[int, float, int] = (0, 0.0, -999)

    for rank, hit in enumerate(hits):
        cid = getattr(hit, "clause_id", "")
        if not cid:
            continue
        p_form = (policy_forms or {}).get(cid)
        p_subj = p_form.subject if p_form else ""
        p_cond = (p_form.condition or "") if p_form else ""
        p_unit = _unit_family(getattr(p_form, "threshold", None)) if p_form else None

        # (2) Compatible threshold unit family when both sides specify a threshold.
        if ob_unit is not None and p_unit is not None and ob_unit != p_unit:
            continue

        hit_text = f"{getattr(hit, 'text', '')} {p_subj} {p_cond}"
        hit_topics = _topic_tokens_from_text(hit_text)

        # Keep existing domain cross-topic traps for prepayment/collateral.
        if "prepayment" in hit_topics and "prepayment" not in ob_topics:
            continue
        if (
            "prepayment" in ob_topics
            and "prepayment" not in hit_topics
            and not ("collateral" in ob_core_topics and "collateral" in hit_topics)
        ):
            continue
        if "collateral" in ob_topics and not ({"collateral", "composite", "security"} & hit_topics):
            continue

        overlap = ob_topics & hit_topics
        subj_overlap = ob_subj_tokens & set(_normalise_domain_text(hit_text).split())
        # (1) Require key-term overlap above floor.
        if len(overlap) < min_topic_overlap and len(subj_overlap) < min_topic_overlap:
            continue

        jacc = (len(overlap) / len(ob_topics | hit_topics)) if (ob_topics and hit_topics) else 0.0
        cos_score = getattr(hit, "cosine_score", None)
        raw_score = (
            cos_score if isinstance(cos_score, (int, float)) else getattr(hit, "score", None)
        )
        eff_embed_floor = _embed_floor_for_hit(hit, min_embed_score)
        embed_ok = isinstance(raw_score, (int, float)) and float(raw_score) >= eff_embed_floor
        h_terms = _heading_key_terms(cid)
        heading_ok = len(h_terms) >= min_topic_overlap and h_terms <= ob_topics
        in_margin_band = MIN_POLICY_TOPIC_JACCARD_LOW <= jacc <= MIN_POLICY_TOPIC_JACCARD_HIGH
        # (3) 3-zone Jaccard decision:
        #     - > 0.25: accept
        #     - [0.15, 0.25]: accept ONLY with a confirming second signal
        #       (heading match, calibrated embed >= 0.70, or >= 2 direct subject matches)
        #     - < 0.15: embed NEVER rescues; only an exact heading match may rescue.
        if jacc < MIN_POLICY_TOPIC_JACCARD_LOW:
            if not heading_ok:
                continue
        elif in_margin_band:
            if not (embed_ok or heading_ok or len(subj_overlap) >= 2):
                continue

        candidate_score = (len(overlap) + (2 if heading_ok else 0), jacc, -rank)
        if candidate_score > best_score:
            best_score = candidate_score
            best_cid = cid
    return best_cid


def _subjects_conflict_compatible(ob: Obligation, existing: Obligation) -> bool:
    """Reuse C3's similarity & guard logic with domain synonym folding and topic alignment."""
    t1 = _topic_tokens(ob)
    t2 = _topic_tokens(existing)
    if ("prepayment" in t1 or "prepayment" in t2) and not (
        {"prepayment", "charge"} & t1 and {"prepayment", "charge"} & t2
    ):
        return False
    norm_s1 = _normalise_domain_text(ob.subject)
    norm_s2 = _normalise_domain_text(existing.subject)
    if norm_s1 == norm_s2 or _norm_str(existing.subject) == _norm_str(ob.subject):
        return True
    both_specific = not _is_actor_subject(ob.subject) and not _is_actor_subject(existing.subject)
    s_sim = max(
        _subject_similarity(ob.subject, existing.subject), _subject_similarity(norm_s1, norm_s2)
    )
    s_tok = max(_token_jaccard(ob.subject, existing.subject), _token_jaccard(norm_s1, norm_s2))
    if both_specific and (s_sim >= 0.45 or s_tok >= 0.35):
        return True
    # Check specific domain topic overlap (e.g., pre-payment vs collateral)
    topic_jacc = (len(t1 & t2) / len(t1 | t2)) if (t1 and t2) else 0.0
    if topic_jacc >= 0.25 and (
        _is_actor_subject(ob.subject) or _is_actor_subject(existing.subject) or s_tok >= 0.15
    ):
        return True
    return False


def check_conflicts(ob: Obligation, active_obligations: list[Obligation]) -> list[str]:
    """Detect conflicts against obligations already in force before reporting a gap."""
    conflicts: list[str] = []
    for existing in active_obligations:
        if existing.obligation_id == ob.obligation_id:
            continue
        if _subjects_conflict_compatible(ob, existing):
            if {ob.action, existing.action} == {"prohibit", "permit"}:
                conflicts.append(
                    f"Action conflict with in-force obligation {existing.obligation_id}: "
                    f"{ob.action} vs {existing.action}"
                )
    return conflicts


def resolve_rule_for_obligation(
    ob: Obligation,
    policy_cid: str,
    rule_forms: dict[str, NormalisedForm],
    rule_records: dict[str, RuleRecord] | None = None,
) -> tuple[NormalisedForm | None, RuleRecord | None, RuleResolution]:
    """The bank's own rules are tried first, then rules formed from its policy text.

    A rule formed from a policy starts out agreeing with it, so it must not hide a bank rule
    that differs.
    """
    records = rule_records or {}
    copied = {k for k, r in records.items() if r.copied_from_policy}
    if not copied:
        return _resolve_rule(ob, policy_cid, rule_forms, records)
    own = _resolve_rule(
        ob,
        policy_cid,
        {k: f for k, f in rule_forms.items() if k not in copied},
        {k: r for k, r in records.items() if k not in copied},
    )
    if own[2].matched:
        return own
    form, rec, res = _resolve_rule(
        ob,
        policy_cid,
        {k: f for k, f in rule_forms.items() if k in copied},
        {k: records[k] for k in copied},
    )
    if res.matched:
        note = f"{res.reason}. No bank rule matched; this rule was formed from the policy text"
        res = res.model_copy(update={"reason": note})
    return form, rec, res


def _resolve_rule(
    ob: Obligation,
    policy_cid: str,
    rule_forms: dict[str, NormalisedForm],
    rule_records: dict[str, RuleRecord] | None = None,
) -> tuple[NormalisedForm | None, RuleRecord | None, RuleResolution]:
    """Resolve an obligation + matched policy clause to its deployed RuleRecord explicitly.

    Tries exact clause ID keys first (preserving fixture IDs), then resolves against stable
    obligation identity (subject/description/keywords/DSL topic alignment with cross-topic guards).
    Never guesses when no rule meets alignment criteria so C5 keeps fail-closed missing statuses.
    """
    records_map = rule_records or {}
    if ob.clause_id in rule_forms:
        rec = records_map.get(ob.clause_id)
        return (
            rule_forms[ob.clause_id],
            rec,
            RuleResolution(
                matched=True,
                rule_id=rec.rule_id if rec else ob.clause_id,
                matched_via="exact_circular_clause_id",
                reason=f"Matched exact circular clause_id {ob.clause_id}",
            ),
        )
    if policy_cid in rule_forms:
        rec = records_map.get(policy_cid)
        return (
            rule_forms[policy_cid],
            rec,
            RuleResolution(
                matched=True,
                rule_id=rec.rule_id if rec else policy_cid,
                matched_via="exact_policy_clause_id",
                reason=f"Matched exact policy clause_id {policy_cid}",
            ),
        )

    if not records_map:
        return (
            None,
            None,
            RuleResolution(
                matched=False,
                matched_via="unmatched",
                reason="No rule repository loaded or all keys unmatched",
            ),
        )

    # Deduplicate by rule_id (load_rule_repository stores both rule_id and linked_policy_clause)
    unique_records: dict[str, RuleRecord] = {}
    for rec in records_map.values():
        unique_records[rec.rule_id] = rec

    ob_topics = _topic_tokens(ob)
    ob_substantive, ob_segments = _rule_match_tokens(
        f"{ob.subject} {ob.condition or ''} {ob.quote}"
    )
    ob_subj_clean = _clean_rule_subject(ob.subject)
    best_rec: RuleRecord | None = None
    best_overlap: list[str] = []
    best_score: tuple[int, float, str] = (0, 0.0, "")

    for rec in unique_records.values():
        nf = rule_forms.get(rec.rule_id)
        if nf is None:
            continue
        rule_text = f"{rec.subject or ''} {rec.description} {' '.join(rec.keywords)} {rec.dsl}"
        rule_topic_text = f"{rec.subject or ''} {rec.description} {' '.join(rec.keywords)}"
        rule_topics = _topic_tokens_from_text(rule_topic_text)
        rule_substantive, rule_segments = _rule_match_tokens(rule_text)
        # Keep explicit domain cross-topic traps so prepayment/collateral/turnaround never collide
        if "prepayment" in rule_topics and "prepayment" not in ob_topics:
            continue
        if "prepayment" in ob_topics and "prepayment" not in rule_topics:
            continue
        if "collateral" in ob_topics and not (
            {"collateral", "composite", "security"} & rule_topics
        ):
            continue
        if "collateral" in rule_topics and not (
            {"collateral", "composite", "security"} & ob_topics
        ):
            continue
        # Compatible threshold unit family when both sides specify a threshold.
        ob_unit = _unit_family(getattr(ob, "threshold", None))
        r_unit = _unit_family(getattr(nf, "threshold", None))
        if ob_unit is not None and r_unit is not None and ob_unit != r_unit:
            continue
        # Never allow bare generic 'sanction' to bind a turnaround-time / TAT SLA rule.
        if ("turnaround" in rule_topics or "tat" in rule_topics) and not (
            {"turnaround", "tat"} & ob_topics
        ):
            continue

        # Segment compatibility guard: MSE/bank-segment rules must not bind unrelated products
        # (e.g. gold/silver ornaments or UCB fixed-deposit prohibitions).
        if rule_segments and ob_segments and not (rule_segments & ob_segments):
            continue
        if "mse" in rule_segments and "mse" not in ob_segments:
            continue

        # C3-style both_specific_subjects guard: refuse genuinely different regulated subjects
        rec_subj = rec.subject or rec.description
        if (
            ob.subject
            and rec_subj
            and not _is_actor_subject(ob.subject)
            and not _is_actor_subject(rec_subj)
        ):
            rec_subj_clean = _clean_rule_subject(rec_subj)
            s_sim = _subject_similarity(ob_subj_clean, rec_subj_clean)
            s_tok = _token_jaccard(ob_subj_clean, rec_subj_clean)
            if s_sim < 0.45 and s_tok < 0.25:
                continue

        overlap = sorted(ob_substantive & rule_substantive)
        # (1) Require >= MIN_POLICY_TOPIC_OVERLAP substantive non-generic shared tokens.
        if len(overlap) < MIN_POLICY_TOPIC_OVERLAP:
            continue
        # (3) Same 3-zone Jaccard margin band (computed without DSL syntax tokens):
        #     - < 0.15: reject
        #     - [0.15, 0.25]: accept ONLY when >= 2 rule keywords appear directly in the
        #       obligation's own subject (::7 'loan application' has 0 -> abstains;
        #       real MSE collateral rules with 'collateral security' in subject pass).
        #     - > 0.25: accept (e.g. ::3 at 0.333 > 0.25)
        topic_union = ob_topics | rule_topics
        topic_jacc = (len(ob_topics & rule_topics) / len(topic_union)) if topic_union else 0.0
        kw_tokens, _ = _rule_match_tokens(" ".join(rec.keywords))
        kw_hit = len(ob_substantive & kw_tokens)
        ob_subj_toks, _ = _rule_match_tokens(ob.subject or "")
        subj_kw_confirms = len(ob_subj_toks & kw_tokens) >= 2
        if topic_jacc < MIN_POLICY_TOPIC_JACCARD_LOW:
            continue
        if topic_jacc <= MIN_POLICY_TOPIC_JACCARD_HIGH and not subj_kw_confirms:
            continue
        jacc = len(overlap) / len(ob_substantive | rule_substantive)
        candidate = (len(overlap) + kw_hit, round(jacc, 4), rec.rule_id)
        if candidate > best_score:
            best_score = candidate
            best_rec = rec
            best_overlap = overlap

    if best_rec is None:
        return (
            None,
            None,
            RuleResolution(
                matched=False,
                matched_via="unmatched",
                reason="No rule matched stable obligation identity (subject/keywords/DSL)",
            ),
        )

    return (
        rule_forms[best_rec.rule_id],
        best_rec,
        RuleResolution(
            matched=True,
            rule_id=best_rec.rule_id,
            matched_via="obligation_semantic_match",
            reason=(
                f"Resolved rule {best_rec.rule_id} via obligation topic alignment "
                f"(tokens={best_overlap}, linked_clause={best_rec.linked_policy_clause})"
            ),
            matched_tokens=best_overlap,
        ),
    )
