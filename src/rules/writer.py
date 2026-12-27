"""Deterministic draft rule writer (Milestone 3).

NO MODEL IS CALLED HERE. A draft is built from the typed fields of an ``Obligation`` and the live
rule it changes. The circular's own sentence is used only to check those fields, never to fill in
one that is missing.

What a correct draft does, for every loan amount:

* inside the amounts the circular covers, the circular's outcome;
* everywhere else, exactly what the live rule did before.

The writer looks for a single comparison that does this and then runs the finished rule to prove
it. If it cannot, or if it cannot tell for certain what the circular says, it raises
``DraftRefused`` with a reason a person can read. A wrong draft is worse than no draft.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from src.checks.c3_comparator import normalise_amount
from src.checks.c5_diff import (
    DiffReport,
    NormalisedForm,
    RuleRecord,
    _extract_dsl_parts,
    _extract_dsl_threshold,
    _normalise_domain_text,
)
from src.contracts.obligation import Obligation, ThresholdSpec
from src.contracts.rule import RuleStatus, RuleVersion
from src.rules.evaluate import _compare, _parse_literal, evaluate


class DraftRefused(ValueError):
    """The obligation cannot be turned into a rule safely. ``str(exc)`` is the plain reason."""

    def __init__(self, code: str, reason: str) -> None:
        self.code = code
        super().__init__(reason)


AMOUNT_FIELDS = frozenset({"facility_amount", "loan_amount", "amount"})
_MONEY_UNITS = frozenset(
    {"inr", "rs", "rs.", "₹", "rupee", "rupees", "lakh", "lakhs", "lac", "lacs", "crore", "crores"}
)
_CLAUSE_RE = re.compile(
    r"^(?P<field>[a-zA-Z_][a-zA-Z0-9_]*)\s*(?P<op><=|>=|==|!=|<|>)\s*(?P<raw>.+)$"
)
_EFFECT_RE = re.compile(r"^(?P<name>[a-zA-Z_][a-zA-Z0-9_]*)\s*==?\s*(?P<value>[^\s]+)$")
_COMPLEMENT = {"<=": ">", "<": ">=", ">=": "<", ">": "<="}

# ------------------------------------------------------------------ reading the sentence

_AMOUNT = (
    r"(?:₹|\brs\b\.?|\binr\b)?\s*(?P<number>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<scale>lakhs?|lacs?|crores?)?\b"
)
_AMOUNT_RE = re.compile(_AMOUNT, re.IGNORECASE)
# The words that say which side of the amount is meant, only when they stand next to it.
_BEFORE_AMOUNT = {
    "<=": r"up\s*to|not\s+(?:exceeding|more\s+than|above|over)|within|(?:a\s+)?maximum(?:\s+of)?",
    ">=": r"not\s+(?:less\s+than|below)|at\s+least|(?:a\s+)?minimum(?:\s+of)?",
    "<": r"below|less\s+than|under",
    ">": r"above|exceeding|more\s+than|greater\s+than|over|beyond",
}
_AFTER_AMOUNT = {">=": r"(?:and|or)\s+(?:above|more)", "<=": r"(?:and|or)\s+(?:below|less)"}
_NOT_AFTER = r"(?!\s+(?:and|or)\s+(?:above|more|below|less))"
_LIMITS = [
    (op, re.compile(rf"\b(?:{words})\s+{_AMOUNT}{_NOT_AFTER}", re.IGNORECASE))
    for op, words in _BEFORE_AMOUNT.items()
] + [
    (op, re.compile(rf"{_AMOUNT}\s+(?:{words})\b", re.IGNORECASE))
    for op, words in _AFTER_AMOUNT.items()
]
_NEGATION_RE = re.compile(
    r"\b(?:not|no|never|nor|without|free|waived?|waiving|waiver|dispens(?:e|ed|ing)|exempt(?:ed)?|"
    r"prohibit(?:s|ed|ion)?|forbidden|refrain|cease|discontinued?)\b",
    re.IGNORECASE,
)
_OPTIONAL_RE = re.compile(r"\b(?:may(?!\s+not)|can|at\s+their\s+discretion)\b", re.IGNORECASE)
_EXCEPTION_RE = re.compile(
    r"\b(?:except|unless|provided|subject\s+to|other\s+than|excluding|if|where|when)\b",
    re.IGNORECASE,
)

# Every word a sentence may contain without changing which loans it covers. Any other word might
# narrow the circular to a group the rule cannot test (a scheme, a guarantee, a track record), so
# the writer refuses and names it. Add a word here only if it can never do that.
_NEUTRAL_WORDS = frozenset(
    "a an all any and are as at be been by case cases every each for from have in into is it its "
    "of on or per such that the their them these this those to with which will shall must should "
    "bank banks lender lenders lending institution institutions scheduled commercial "
    "loan loans borrower borrowers amount amounts limit limits size value aggregate "
    "extended extend granted grant sanctioned sanction given give made make unit units sector "
    "accept accepted accepting take taken taking obtain obtained obtaining insist insisted "
    "collect collected collecting levy levied levying seek sought impose imposed require "
    "requires required requirement requirements requiring mandated mandate mandatory mandatorily "
    "advised directed instructed compulsory compulsorily necessary need needed ensure "
    "security securities rs inr rupee rupees lakh lakhs lac lacs crore crores".split()
)


_AMOUNT_WORDS = (
    r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
    r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
    r"eighty|ninety|hundred|thousand|lakhs?|lacs?|crores?|and|only"
)
_PAREN_RUPEE_WORDS_RE = re.compile(
    rf"\(\s*(?:rupees?|rs\.?|inr)\s+(?:(?:{_AMOUNT_WORDS})[\s,-]*)+\)",
    re.IGNORECASE,
)


def _strip_amounts(text: str) -> str:
    """The sentence without its amount wording, so "not exceeding" is not read as a "not"."""
    text = _PAREN_RUPEE_WORDS_RE.sub(" ", text)
    for _, pattern in _LIMITS:
        text = pattern.sub(" ", text)
    text = _AMOUNT_RE.sub(" ", text)
    return text


def _negations(text: str) -> int:
    return len(_NEGATION_RE.findall(_strip_amounts(text)))


def _other_words(text: str, allowed: set[str]) -> list[str]:
    text = _NEGATION_RE.sub(" ", _strip_amounts(text))
    words = _normalise_domain_text(text).replace("-", " ").split()
    seen = dict.fromkeys(w for w in words if w not in _NEUTRAL_WORDS and w not in allowed)
    return list(seen)


# ------------------------------------------------------------------ reading the live rule


@dataclass(frozen=True)
class _LiveRule:
    """The parts of the live rule the writer needs: one amount test and one yes/no effect."""

    clauses: list[str]
    amount_at: int
    field: str
    op: str
    value: float
    then: str
    demands: bool  # True: the rule imposes the thing. False: the rule says it may not be imposed.
    topic: frozenset[str]
    scope_words: frozenset[str]

    def with_amount(self, op: str, value: float) -> str:
        clauses = list(self.clauses)
        number = str(int(value)) if float(value).is_integer() else str(value)
        clauses[self.amount_at] = f"{self.field} {op} {number}"
        return f"IF {' AND '.join(clauses)} THEN {self.then}"


def _read_live_rule(dsl: str) -> _LiveRule:
    condition, then = _extract_dsl_parts(dsl)
    if condition is None or re.search(r"\b(?:OR|NOT|UNLESS|EXCEPT)\b", dsl):
        raise DraftRefused(
            "rule_not_simple",
            "The live rule is not a plain list of conditions joined by AND, so its amount limit "
            "cannot be changed safely.",
        )
    clauses = [c.strip() for c in re.split(r"\s+AND\s+", condition, flags=re.IGNORECASE)]
    amounts: list[tuple[int, str, str, float]] = []
    scope: set[str] = set()
    for i, clause in enumerate(clauses):
        m = _CLAUSE_RE.match(clause)
        if not m:
            raise DraftRefused(
                "rule_not_simple", f"The live rule has a condition that cannot be read: {clause}"
            )
        try:
            literal = _parse_literal(m["raw"])
        except ValueError:
            raise DraftRefused(
                "rule_not_simple", f"The live rule has a condition that cannot be read: {clause}"
            ) from None
        if isinstance(literal, float):
            amounts.append((i, m["field"], m["op"], literal))
        elif isinstance(literal, str) and m["op"] == "==":
            scope |= set(_normalise_domain_text(literal).split())
    if len(amounts) != 1 or amounts[0][1] not in AMOUNT_FIELDS or amounts[0][2] not in _COMPLEMENT:
        raise DraftRefused(
            "no_single_amount",
            "The live rule does not have exactly one loan amount limit, so there is no single "
            "numeric limit to change.",
        )

    effect = _EFFECT_RE.match(then)
    name = effect["name"].lower() if effect else ""
    value = effect["value"].upper() if effect else ""
    topic = set(_normalise_domain_text(name.replace("_", " ")).split()) - {"require", "pct"}
    if name.startswith("require_") and value in ("TRUE", "FALSE"):
        demands = value == "TRUE"
    elif "charge" in topic and value == "0":
        demands = False
    else:
        raise DraftRefused(
            "effect_not_yes_no",
            f"The live rule sets “{then}”. The writer can only change rules that require a thing "
            "or forbid it.",
        )
    if not topic or _NEGATION_RE.search(name.replace("_", " ")):
        raise DraftRefused("effect_not_yes_no", f"The meaning of “{then}” is not certain.")
    i, field, op, limit = amounts[0]
    return _LiveRule(clauses, i, field, op, limit, then, demands, frozenset(topic),
                     frozenset(scope))


# ------------------------------------------------------------------ reading the obligation


def _read_threshold(t: ThresholdSpec | None) -> tuple[str, float]:
    if t is None:
        raise DraftRefused(
            "no_threshold", "The circular's requirement has no threshold, so there is no limit."
        )
    op = {"max": "<=", "min": ">="}.get(t.comparator, t.comparator)
    value = normalise_amount(t.value, t.unit)
    if (t.unit or "").strip().lower() not in _MONEY_UNITS or not isinstance(value, float):
        raise DraftRefused(
            "not_an_amount",
            f"The circular's threshold ({t.value} {t.unit or 'with no unit'}) is not a loan amount "
            "in rupees.",
        )
    if op not in _COMPLEMENT or value <= 0:
        raise DraftRefused(
            "not_a_limit",
            "The circular's threshold is a single amount, not a limit above or below which the "
            "requirement applies.",
        )
    return op, value


def _check_quote_amount(quote: str, op: str, value: float) -> None:
    amounts = {normalise_amount(m["number"], m["scale"]) for m in _AMOUNT_RE.finditer(quote)}
    if amounts != {value}:
        raise DraftRefused(
            "amount_unclear",
            "The amount recorded for this requirement is not the one amount in the circular's "
            "sentence.",
        )
    # Longest wording first: "not exceeding" and "not below" contain "exceeding" and "below".
    said, rest = set(), quote
    for found, pattern in _LIMITS:
        if pattern.search(rest):
            said.add(found)
            rest = pattern.sub(" ", rest)
    if said != {op}:
        raise DraftRefused(
            "direction_unclear",
            f"The requirement is recorded as “{op}” the amount, but the circular's sentence does "
            "not clearly say the same.",
        )


def _read_outcome(ob: Obligation | NormalisedForm, rule: _LiveRule) -> bool:
    """True when the circular imposes the rule's topic, False when it forbids it."""
    if ob.action not in ("require", "prohibit"):
        raise DraftRefused(
            "not_binding",
            f"The circular's requirement is recorded as “{ob.action}”. It does not oblige the bank "
            "to change this rule; whether to use it is the bank's own decision."
            if ob.action == "permit"
            else f"The circular's requirement is recorded as “{ob.action}”, which is not something "
            "this rule decides.",
        )
    if ob.exceptions:
        raise DraftRefused(
            "has_exceptions",
            "The circular lists exceptions that the rule has no condition for: "
            + "; ".join(ob.exceptions),
        )
    if _OPTIONAL_RE.search(ob.quote):
        raise DraftRefused(
            "not_binding", "The circular's sentence gives a choice (“may”), not a requirement."
        )
    scope_text = f"{ob.subject} {ob.condition or ''}"
    if _EXCEPTION_RE.search(f"{ob.quote} {scope_text}"):
        raise DraftRefused(
            "has_exceptions",
            "The circular's sentence has a condition or an exception that the rule cannot test.",
        )
    for where, text in (("sentence", ob.quote), ("recorded subject", scope_text)):
        if not rule.topic <= set(_normalise_domain_text(text).replace("-", " ").split()):
            raise DraftRefused(
                "different_topic",
                f"The circular's {where} is not about what the live rule decides "
                f"({' '.join(sorted(rule.topic))}).",
            )
    unknown = _other_words(f"{ob.quote} {scope_text}", set(rule.topic | rule.scope_words))
    if unknown:
        raise DraftRefused(
            "scope_unclear",
            "The circular may cover only some of these loans. The rule has no condition for: "
            + ", ".join(unknown),
        )

    in_quote = _negations(ob.quote)
    in_subject = _negations(scope_text)
    if in_quote > 1 or in_subject > 1:
        raise DraftRefused(
            "outcome_unclear",
            "The circular's sentence has more than one negative, so what it requires is not "
            "certain.",
        )
    typed = (ob.action == "require") == (in_subject == 0)
    if typed != (in_quote == 0):
        raise DraftRefused(
            "outcome_unclear",
            f"The requirement is recorded as “{ob.action}: {ob.subject}”, but the circular's own "
            "sentence reads the other way.",
        )
    return typed


# ------------------------------------------------------------------ comparing the two


@dataclass(frozen=True)
class _Reading:
    """What the requirement and the live rule each say, once both are certain."""

    rule: _LiveRule
    op: str
    value: float
    imposes: bool

    def expected(self, amount: float) -> bool:
        """Should the rule take effect at this amount?"""
        if _compare(amount, self.op, self.value):
            return self.imposes == self.rule.demands
        return _compare(amount, self.rule.op, self.rule.value)

    @property
    def probes(self) -> list[float]:
        limits = (self.value, self.rule.value)
        return sorted({x + d for x in limits for d in (-1.0, -0.01, 0.0, 0.01, 1.0)})

    @property
    def already_met(self) -> bool:
        return all(
            _compare(a, self.rule.op, self.rule.value) == self.expected(a) for a in self.probes
        )


def _read_both(ob: Obligation | NormalisedForm, dsl: str) -> _Reading:
    op, value = _read_threshold(ob.threshold)
    if not (ob.quote or "").strip():
        raise DraftRefused("no_quote", "The requirement has no quote from the circular.")
    if not (dsl or "").strip():
        raise DraftRefused("rule_not_simple", "The live rule has no text.")
    rule = _read_live_rule(dsl)
    imposes = _read_outcome(ob, rule)
    _check_quote_amount(ob.quote, op, value)
    return _Reading(rule, op, value, imposes)


def _met(form: NormalisedForm | None, dsl: str) -> _Reading | None:
    if form is None:
        return None
    try:
        reading = _read_both(form, dsl)
    except DraftRefused:
        return None  # not certain, so the difference stays for a person to look at
    return reading if reading.already_met else None


def drop_met_differences(
    diff: DiffReport,
    circular: NormalisedForm | None,
    policy: NormalisedForm | None,
    rule: RuleRecord | None,
) -> DiffReport:
    """Remove differences in wording where the live rule is proven to do what the text says.

    "Prohibit up to 20 lakh" and "require above 20 lakh" agree, but not word for word. This uses
    the proof the writer refuses a draft with, so the comparison cannot report a gap that the
    writer then calls already met. A policy that names another amount than the rule is still
    drift, even when the rule happens to satisfy it.
    """
    if rule is None:
        return diff
    update: dict[str, Any] = {}
    if _met(circular, rule.dsl):
        update["circular_vs_rule"] = []
    if reading := _met(policy, rule.dsl):
        same_amount = reading.value == reading.rule.value
        update["policy_vs_rule"] = [
            d for d in diff.policy_vs_rule if d.field == "threshold" and not same_amount
        ]
    return diff.model_copy(update=update)


# ------------------------------------------------------------------ writing the draft


def draft_from_change_intent(
    intent: Any,
    obligation: Obligation,
    parent: RuleVersion,
    *,
    created_at: str,
    created_by: str,
    version: int | None = None,
    finding_id: str | None = None,
    source_run: str | None = None,
) -> RuleVersion:
    """Create a draft ``RuleVersion`` that does what ``obligation`` says, or refuse.

    ``version`` defaults to the one after ``parent``; pass the next free number when later
    versions already exist.
    """
    reading = _read_both(obligation, parent.dsl)
    rule, op, value = reading.rule, reading.op, reading.value

    if reading.imposes == rule.demands:
        new_op = op  # the rule already does the right thing: move it to the circular's amounts
    elif rule.demands:
        new_op = _COMPLEMENT[op]  # the rule must stop demanding it for the circular's amounts
    else:
        raise DraftRefused(
            "effect_opposite",
            "The live rule forbids what the circular requires. Changing the amount cannot fix "
            "that; the rule has to be rewritten by a person.",
        )

    if reading.already_met:
        raise DraftRefused(
            "already_met", "The live rule already does what the circular says. Nothing to change."
        )
    new_dsl = rule.with_amount(new_op, value)

    draft = RuleVersion(
        rule_id=parent.rule_id,
        version=parent.version + 1 if version is None else version,
        status=RuleStatus.DRAFT,
        # What the rule is about does not change, and later runs match circulars to it by these.
        description=parent.description,
        dsl=new_dsl,
        # The rule's own effect, which is unchanged: "require above 20 lakh" is how this rule obeys
        # "prohibit up to 20 lakh". The backtest cannot order decisions if this differs.
        action=parent.action,
        subject=parent.subject,
        document_id=parent.document_id,
        keywords=list(parent.keywords),
        threshold=obligation.threshold,
        exceptions=list(parent.exceptions),
        linked_policy_clause=parent.linked_policy_clause,
        effective_date=obligation.effective_date,
        last_changed=None,
        parent_version=parent.version,
        share=None,
        change_intent=getattr(intent, "intent_id", None),
        obligation=obligation.obligation_id,
        source_circular=obligation.document_id,
        source_quote=obligation.quote,
        finding_id=finding_id,
        source_run=source_run,
        created_at=created_at,
        created_by=created_by,
    )
    _prove(draft, reading)
    return draft


def _prove(draft: RuleVersion, reading: _Reading) -> None:
    """Run the finished rule around both limits. It must do exactly what was asked."""
    rule, value = reading.rule, reading.value
    parsed = _extract_dsl_threshold(draft.dsl)
    if parsed is None or normalise_amount(parsed.value, parsed.unit) != value:
        raise DraftRefused("not_provable", f"The new rule text could not be read back: {draft.dsl}")
    base: dict[str, Any] = {}
    for i, clause in enumerate(rule.clauses):
        m = _CLAUSE_RE.match(clause)
        if i != rule.amount_at and m:
            base[m["field"]] = _parse_literal(m["raw"])
    for amount in reading.probes:
        decision = evaluate(draft, {**base, rule.field: amount})
        if decision.outcome == "indeterminate" or decision.matched != reading.expected(amount):
            raise DraftRefused(
                "not_one_limit",
                "What the circular says and what the live rule does elsewhere cannot both be kept "
                "with a single amount limit.",
            )
