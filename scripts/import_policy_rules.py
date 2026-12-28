"""Check rules formed from policy clauses, then write them into the rule book.

    python -m scripts.import_policy_rules rules.json                       (check only)
    python -m scripts.import_policy_rules rules.json --approved-by "NAME"  (write)

A new rule goes in as a baseline live rule. A rule that is already there and has changed goes in
as a DRAFT of the next version, which then needs the normal approvals. Nothing is overwritten.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from src.api.config import get_settings  # noqa: E402
from src.api.storage import data_path  # noqa: E402
from src.checks.c5_diff import _extract_dsl_parts  # noqa: E402
from src.contracts.obligation import ThresholdSpec  # noqa: E402
from src.contracts.rule import RuleStatus, RuleVersion  # noqa: E402
from src.knowledge.policy_store import PolicyStore  # noqa: E402
from src.rules.adapt import COPIED_FROM_POLICY  # noqa: E402
from src.rules.evaluate import _CLAUSE_RE, _parse_literal, evaluate  # noqa: E402
from src.store.open_rules import open_rule_store  # noqa: E402

ACTOR = COPIED_FROM_POLICY
ACTIONS = {"require", "prohibit", "permit", "report", "disclose"}
NUMBER = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|crores?)?", re.IGNORECASE)
TIMES = {"l": 100_000, "c": 10_000_000}


def numbers(text: str) -> set[float]:
    out = set()
    for digits, word in NUMBER.findall(text):
        value = float(digits.replace(",", ""))
        out.add(value)
        if word:
            out.add(value * TIMES[word[0].lower()])
    return out


def example(dsl: str) -> dict[str, Any]:
    """An application that should trigger the rule."""
    out: dict[str, Any] = {}
    for part in re.split(r"\s+AND\s+", _extract_dsl_parts(dsl)[0] or "", flags=re.IGNORECASE):
        m = _CLAUSE_RE.match(part)
        if m is None:
            raise ValueError(f"condition cannot be read: {part!r}")
        value = _parse_literal(m["raw"])
        out[m["field"]] = value + {">": 1, "<": -1}.get(m["op"], 0) if m["op"] in "<>" else value
    return out


def problems(item: dict[str, Any], clauses: Any) -> list[str]:
    bad = []
    quote = str(item.get("source_quote") or "")
    if not str(item["rule_id"]).startswith("RULE-KVB-"):
        bad.append("rule_id must start with RULE-KVB-")
    if item.get("action") not in ACTIONS:
        bad.append(f"action must be one of {sorted(ACTIONS)}")
    if clauses is None or clauses.get(item["clause_id"]) is None:
        return [*bad, "the clause is not in that policy"]
    if item["clause_id"] not in {cid for cid, _ in clauses.find_quote(quote)}:
        bad.append("the quote is not in that clause word for word, or came from outside OCR")
    dsl, limit = str(item.get("dsl") or ""), item.get("threshold")
    used = numbers(re.sub(r"'[^']*'", "", dsl)) | ({float(limit["value"])} if limit else set())
    missing = used - numbers(quote) - {0.0}
    if missing:
        bad.append(f"numbers not in the quote: {sorted(missing)}")
    try:
        if not evaluate(as_rule(item, 1, None), example(dsl)).matched:
            bad.append("the rule does not trigger on its own example")
    except (ValueError, TypeError) as exc:
        bad.append(f"the rule cannot be run: {exc}")
    return bad


def as_rule(item: dict[str, Any], version: int, parent: int | None) -> RuleVersion:
    return RuleVersion(
        rule_id=item["rule_id"],
        version=version,
        status=RuleStatus.DRAFT,
        description=item.get("description") or item["subject"],
        dsl=item["dsl"],
        action=item["action"],
        subject=item["subject"],
        document_id=item["clause_id"].split("::", 1)[0],
        keywords=item.get("keywords") or [],
        threshold=ThresholdSpec(**item["threshold"]) if item.get("threshold") else None,
        exceptions=item.get("exceptions") or [],
        linked_policy_clause=item["clause_id"],
        parent_version=parent,
        source_quote=item["source_quote"],
        created_at=datetime.now(UTC).isoformat(),
        created_by=ACTOR,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("rules", type=Path)
    ap.add_argument("--approved-by", help="the person who approved this exact list")
    args = ap.parse_args()
    items = json.loads(args.rules.read_text(encoding="utf-8"))["rules"]
    policies = PolicyStore(get_settings().data_dir / "policy_store")
    texts = {
        sha: policies.load_parse(sha)[1] if policies.get(sha) else None
        for sha in {i["policy_sha256"] for i in items}
    }
    ids = [i["rule_id"] for i in items]
    failed = 0
    for item in items:
        bad = problems(item, texts[item["policy_sha256"]])
        if ids.count(item["rule_id"]) > 1:
            bad.append("this rule_id is used twice")
        failed += bool(bad)
        print(f"{'REFUSED' if bad else 'ok'} {item['rule_id']} {'; '.join(bad)}")
    print(f"{len(items) - failed} ok, {failed} refused")
    if failed or not args.approved_by:
        return 1 if failed else 0

    store = open_rule_store(data_path("rules.sqlite3"))
    for item in items:
        have = store.list_versions(item["rule_id"])
        live = store.get_live(item["rule_id"])
        new = as_rule(
            item, max((v.version for v in have), default=0) + 1, live.version if live else None
        )
        same = ("dsl", "action", "threshold", "exceptions", "source_quote", "linked_policy_clause")
        if have and all(getattr(have[-1], f) == getattr(new, f) for f in same):
            print(f"unchanged {new.rule_id}")
            continue
        store.create_draft(new, actor=ACTOR, role="admin")
        if have:
            print(f"DRAFT v{new.version} {new.rule_id}: needs the normal approvals")
            continue
        reason = f"baseline import from bank policy; list approved by {args.approved_by}"
        store.import_live(new.rule_id, 1, actor=ACTOR, actor_role="admin", reason=reason)
        print(f"added {new.rule_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
