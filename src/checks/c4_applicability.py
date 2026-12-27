import ast
import re
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.contracts.clause import Clause
from src.contracts.document import DocumentRecord
from src.contracts.obligation import Obligation
from src.knowledge.profile import BankProfile

TriBool = Literal["TRUE", "FALSE", "UNKNOWN"]


class UnsafePredicateError(ValueError):
    """Raised when a predicate AST contains disallowed syntax (calls, imports, attributes)."""


class Predicate(BaseModel):
    expression: str  # e.g. "borrower_class == 'MSE' and purpose == 'business'"
    fields: list[str] = Field(default_factory=list)


class Applicability(BaseModel):
    value: TriBool
    reason: str
    missing_fields: list[str] = Field(default_factory=list)
    evaluated_with: dict[str, object] = Field(default_factory=dict)
    requires_compliance_signoff: bool = True


_SENTINEL = object()


def _kleene_and(vals: list[Any]) -> Any:
    has_unknown = False
    for v in vals:
        if v is False:
            return False
        if v is _SENTINEL:
            has_unknown = True
    return _SENTINEL if has_unknown else True


def _kleene_or(vals: list[Any]) -> Any:
    has_unknown = False
    for v in vals:
        if v is True:
            return True
        if v is _SENTINEL:
            has_unknown = True
    return _SENTINEL if has_unknown else False


def _eval_node(node: ast.AST, env: dict[str, Any], missing: list[str]) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, env, missing)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        items = [_eval_node(el, env, missing) for el in node.elts]
        return tuple(items) if isinstance(node, ast.Tuple) else items
    if isinstance(node, ast.Name):
        if node.id in ("True", "False", "None"):
            return {"True": True, "False": False, "None": None}[node.id]
        if node.id not in env:
            if node.id not in missing:
                missing.append(node.id)
            return _SENTINEL
        return env[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        v = _eval_node(node.operand, env, missing)
        return _SENTINEL if v is _SENTINEL else (not bool(v))
    if isinstance(node, ast.BoolOp):
        vals = [_eval_node(v, env, missing) for v in node.values]
        if isinstance(node.op, ast.And):
            return _kleene_and(vals)
        if isinstance(node.op, ast.Or):
            return _kleene_or(vals)
        raise UnsafePredicateError(f"Unsupported boolean op: {type(node.op).__name__}")
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, env, missing)
        results: list[Any] = []
        cur = left
        for op, comp_node in zip(node.ops, node.comparators, strict=True):
            right = _eval_node(comp_node, env, missing)
            if cur is _SENTINEL or right is _SENTINEL:
                results.append(_SENTINEL)
            elif isinstance(op, ast.Eq):
                results.append(cur == right)
            elif isinstance(op, ast.NotEq):
                results.append(cur != right)
            elif isinstance(op, ast.Lt):
                results.append(cur < right)
            elif isinstance(op, ast.LtE):
                results.append(cur <= right)
            elif isinstance(op, ast.Gt):
                results.append(cur > right)
            elif isinstance(op, ast.GtE):
                results.append(cur >= right)
            elif isinstance(op, ast.In):
                results.append(cur in right)
            elif isinstance(op, ast.NotIn):
                results.append(cur not in right)
            else:
                raise UnsafePredicateError(f"Unsupported comparator: {type(op).__name__}")
            cur = right
        return _kleene_and(results)

    raise UnsafePredicateError(f"Disallowed AST node: {type(node).__name__}")


def evaluate(
    pred: Predicate,
    profile: BankProfile,
    *,
    as_of: date | None = None,
) -> Applicability:
    """Restricted three-valued AST evaluator over BankProfile. Never uses eval()."""
    try:
        tree = ast.parse(pred.expression, mode="eval")
    except SyntaxError as exc:
        raise UnsafePredicateError(f"Invalid predicate syntax: {exc}") from exc

    env: dict[str, Any] = {}
    missing: list[str] = []
    for fname in pred.fields:
        pf = profile.get(fname, as_of=as_of)
        if pf is not None:
            env[fname] = pf.value
        else:
            missing.append(fname)

    # Also collect any Name referenced in the AST
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id not in ("True", "False", "None"):
            if node.id not in env:
                pf = profile.get(node.id, as_of=as_of)
                if pf is not None:
                    env[node.id] = pf.value
                elif node.id not in missing:
                    missing.append(node.id)

    raw = _eval_node(tree, env, missing)
    if raw is _SENTINEL:
        return Applicability(
            value="UNKNOWN",
            reason=f"Missing profile field(s): {', '.join(missing)}",
            missing_fields=missing,
            evaluated_with=env,
            requires_compliance_signoff=True,
        )
    if bool(raw):
        return Applicability(
            value="TRUE",
            reason="All predicate conditions satisfied",
            missing_fields=[],
            evaluated_with=env,
            requires_compliance_signoff=True,
        )
    return Applicability(
        value="FALSE",
        reason="Predicate evaluated to FALSE; Compliance sign-off still required",
        missing_fields=[],
        evaluated_with=env,
        requires_compliance_signoff=True,
    )


def clause_on_failed_page(clause: Clause | None, record: DocumentRecord | None) -> list[int]:
    """Return sorted failed page numbers intersecting the clause span or fragments."""
    if clause is None or record is None or not record.failed_pages:
        return []
    failed = set(record.failed_pages)
    hit = {p for p in range(clause.page_start, clause.page_end + 1) if p in failed}
    hit.update(f.page for f in clause.fragments if f.page in failed)
    return sorted(hit)


def can_auto_pass(
    ob: Obligation,
    record: DocumentRecord | None = None,
    *,
    applicability: Applicability | None = None,
    clause: Clause | None = None,
) -> bool:
    """Code-level gate: OCR, scanned docs, review flags, failed pages, or non-TRUE cannot pass."""
    if ob.has_ocr or ob.is_scanned_doc or getattr(ob, "requires_review", False):
        return False
    if record is not None and record.is_scanned_doc:
        return False
    if clause_on_failed_page(clause, record):
        return False
    if clause is not None and clause.needs_human_review:
        return False
    if applicability is not None and applicability.value != "TRUE":
        return False
    return True


def requires_human_verification(
    ob: Obligation,
    record: DocumentRecord | None = None,
    *,
    applicability: Applicability | None = None,
    clause: Clause | None = None,
) -> bool:
    """Authorisation floor flag: True when provenance, review, or applicability blocks auto-pass."""
    return not can_auto_pass(ob, record, applicability=applicability, clause=clause)


_SCB_EXPR = (
    "bank_category in ('scheduled_commercial_bank', "
    "'scheduled_commercial_bank_private', 'scheduled_commercial_bank_public')"
)

_PORTFOLIO_THRESHOLD_RE = re.compile(
    r"(digital[\s-]*lending\s+)?(portfolio|asset\s+size|assets|loan\s+book)"
    r"[^.;]{0,40}?\b(above|exceeding|exceeds|over|more\s+than|at\s+least|of\s+rs\.?|>=|>)\s*"
    r"(?:₹|rs\.?|inr)?\s*(\d+(?:[.,]\d+)?)\s*(crore|cr|lakh|lac)?",
    re.IGNORECASE,
)


def _portfolio_condition(text: str) -> tuple[str, str] | None:
    """Extract an optional portfolio/asset threshold predicate so missing fields yield UNKNOWN."""
    m = _PORTFOLIO_THRESHOLD_RE.search(text)
    if not m:
        return None
    is_dl = bool(m.group(1))
    kind = (m.group(2) or "").lower()
    raw_num = m.group(4).replace(",", "")
    unit = (m.group(5) or "").lower()
    try:
        val = float(raw_num)
    except ValueError:
        return None
    mult = 10_000_000 if unit in ("crore", "cr") else 100_000 if unit in ("lakh", "lac") else 1
    amount = int(round(val * mult))
    field = (
        "digital_lending_portfolio_inr"
        if is_dl
        else "asset_size_inr"
        if "asset" in kind
        else "portfolio_size_inr"
    )
    return field, f"{field} > {amount}"


def build_predicate(
    ob: Obligation,
    profile: BankProfile | None = None,
    *,
    document_context: str = "",
) -> Predicate:
    """Deterministically build a restricted-AST Predicate from an Obligation's profile scope."""
    text = f"{ob.subject} {ob.condition or ''} {ob.quote}".lower()
    doc_ctx = (document_context or "").lower()
    ucb_scoped_doc = (
        "urban co-operative" in doc_ctx or "primary co-operative" in doc_ctx
    ) and "scheduled commercial" not in doc_ctx

    def has_field(key: str) -> bool:
        return profile is not None and key in profile.fields

    def _with_portfolio(pred: Predicate) -> Predicate:
        extra = _portfolio_condition(text)
        if extra is None:
            return pred
        fname, fexpr = extra
        if fname in pred.fields:
            return pred
        return Predicate(
            expression=f"({pred.expression}) and {fexpr}",
            fields=[*pred.fields, fname],
        )

    if (
        "urban co-operative" in text
        or "co-operative bank" in text
        or "ucb" in text
        or ucb_scoped_doc
    ) and has_field("is_cooperative_bank"):
        return _with_portfolio(
            Predicate(
                expression="is_cooperative_bank == True",
                fields=["is_cooperative_bank"],
            )
        )
    if ("pmegp" in text or "kvic" in text or "employment generation" in text) and has_field(
        "participates_pmegp"
    ):
        return _with_portfolio(
            Predicate(
                expression=f"{_SCB_EXPR} and participates_pmegp == True",
                fields=["bank_category", "participates_pmegp"],
            )
        )
    if "mse" in text or "msme" in text or "micro and small" in text:
        if (
            profile is not None
            and "borrower_class" not in profile.fields
            and has_field("lends_to_mse")
        ):
            return _with_portfolio(
                Predicate(
                    expression=f"{_SCB_EXPR} and lends_to_mse == True",
                    fields=["bank_category", "lends_to_mse"],
                )
            )
        if "floating" in text:
            return _with_portfolio(
                Predicate(
                    expression="borrower_class == 'MSE' and offers_floating_rate_mse_loans == True",
                    fields=["borrower_class", "offers_floating_rate_mse_loans"],
                )
            )
        return _with_portfolio(
            Predicate(
                expression="borrower_class == 'MSE'",
                fields=["borrower_class"],
            )
        )
    return _with_portfolio(
        Predicate(
            expression=_SCB_EXPR,
            fields=["bank_category"],
        )
    )
