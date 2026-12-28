"""Turns what outside agents really send into what the A2A endpoint understands, and back.

Three kinds of caller are served:
- our own documented form: ``params.skill``, ``params.action``, ``params.taskId``, ``params.url``
- A2A 1.0 clients: ``SendMessage`` and the like, with 1.0 parts, and answers in the 1.0 shape
- agents that only send a sentence, which is routed by fixed word patterns. No model is called.

A sentence can only read results or start an analysis from a URL. It can never approve, sign,
roll out or roll back.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

# 1.0 name -> the name this endpoint already serves
V1_METHODS = {
    "SendMessage": "message/send",
    "SendStreamingMessage": "message/stream",
    "GetTask": "tasks/get",
    "CancelTask": "tasks/cancel",
    "ListTasks": "tasks/list",
    "SubscribeToTask": "tasks/resubscribe",
}

_V1_STATES = {
    "submitted": "TASK_STATE_SUBMITTED",
    "working": "TASK_STATE_WORKING",
    "completed": "TASK_STATE_COMPLETED",
    "failed": "TASK_STATE_FAILED",
    "canceled": "TASK_STATE_CANCELED",
}

# Fields an agent may put in params, in message.metadata, in params.metadata or in a data part.
_FIELDS = {
    "skill": "skill",
    "skillId": "skill",
    "skill_id": "skill",
    "action": "action",
    "taskId": "taskId",
    "task_id": "taskId",
    "ruleId": "ruleId",
    "rule_id": "ruleId",
    "version": "version",
    "page": "page",
    "issueId": "issueId",
    "issue_id": "issueId",
    "status": "status",
    "url": "url",
    "allowDuplicate": "allowDuplicate",
}

# These skills describe one analysis, so they need a task.
TASK_SKILLS = frozenset(
    {
        "obligation_extraction",
        "blind_verification_and_grounding",
        "adversarial_debate",
        "policy_and_rule_comparison",
        "gap_analysis_and_change_intents",
        "audit_chain_verification",
        "page_inspection",
    }
)

HELP_TEXT = (
    "Here is what I can do. Send a public https:// link to a circular PDF "
    "to analyse it, or ask for example: list the bank rules; list the bank policies; show past "
    "analyses; show the obligations of the latest analysis; compare circular, policy and rule; "
    "show the gaps; verify the audit record; which rules wait for signatures. You can also name a "
    "skill directly in 'skill', with 'action' and 'taskId' where the agent card asks for them."
)
READ_ONLY_TEXT = (
    "That step needs a person. An agent can read results and start an analysis here, but it cannot "
    "approve, reject, sign, change, roll out or roll back anything."
)

_URL_RE = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
_TASK_RE = re.compile(r"\br-[0-9a-f]{16}\b", re.IGNORECASE)
_RULE_RE = re.compile(r"\bRULE-[A-Z0-9]+(?:-[A-Z0-9]+)*\b", re.IGNORECASE)
_VERSION_RE = re.compile(r"\b(?:version|v)\s*(\d{1,4})\b", re.IGNORECASE)
_PAGE_RE = re.compile(r"\bpage\s+(\d{1,4})\b", re.IGNORECASE)
_ORDER_RE = re.compile(
    r"^\W*(?:please\s+|can you\s+|could you\s+|kindly\s+|now\s+)*"
    r"(?:approve|reject|sign|roll\s?-?back|roll\s?-?out|withdraw|delete|remove|activate|promote|"
    r"deploy|publish|edit|change|update(?!\s+me)|create|raise|close|start the (?:rollout|shadow))"
    r"\b",
    re.IGNORECASE,
)

# First match wins, so the narrow ones come first.
_ROUTES: tuple[tuple[str, str, str | None], ...] = (
    (r"\bcosts?\b|\bspen[dt]\b", "role_overview_and_metrics", "costs"),
    (r"telemetry|\btokens?\b|\bmetrics\b|performance", "role_overview_and_metrics", "metrics"),
    (r"back-?\s?test", "rule_lifecycle_rollout", "backtest"),
    (r"\bshadow\b", "rule_lifecycle_rollout", "shadow"),
    (r"signature|\bsign|gate\s*2|waiting for approval", "rule_lifecycle_rollout", "gate2_waiting"),
    (r"roll\s?-?outs?\b|roll\s?-?back", "role_overview_and_metrics", "rollouts"),
    (r"lifecycle audit|audit.*\brules?\b", "audit_chain_verification", "lifecycle_audit"),
    (r"\baudit|tamper|hash[- ]?chain", "audit_chain_verification", None),
    (r"compar|\bdrift|mismatch|\bversus\b|\bvs\b|differ", "policy_and_rule_comparison", None),
    (r"\bgaps?\b|change intent|suggested change", "gap_analysis_and_change_intents", None),
    (r"debate|advocate|challenger|adjudicat|\bruling", "adversarial_debate", None),
    (r"grounding|blind|second reader|verif", "blind_verification_and_grounding", None),
    (r"obligation|requirement", "obligation_extraction", None),
    (r"\bpages?\b|\bocr\b", "page_inspection", None),
    (r"\bissues?\b|incident", "compliance_issues", "list"),
    (r"rule\s?book.*(?:update|change)|regulatory update", "rulebook_monitoring", "updates"),
    (r"rule\s?book", "rulebook_monitoring", "entries"),
    (r"polic(?:y|ies)", "bank_policy_store", "available"),
    (r"pending|waiting", "role_overview_and_metrics", "changes"),
    (r"\b(?:rules?)\b", "rule_registry_and_drafts", "list"),
    (
        r"\b(?:past|previous|all|recent|list)\b.*\b(?:runs?|analys[ei]s|tasks?|circulars?)\b",
        "role_overview_and_metrics",
        "trend",
    ),
)
_COMPILED = tuple((re.compile(p, re.IGNORECASE), s, a) for p, s, a in _ROUTES)
_LATEST_RE = re.compile(r"\b(?:status|result|summary|latest|last)\b", re.IGNORECASE)


def _old_part(part: Any) -> Any:
    """A 1.0 part has no ``kind``: give it the shape the endpoint reads."""
    if not isinstance(part, dict) or "file" in part:
        return part
    if isinstance(part.get("raw"), str):
        name = part.get("filename") or "circular.pdf"
        return {"kind": "file", "file": {"name": name, "bytes": part["raw"]}}
    if isinstance(part.get("url"), str):
        return {"kind": "file", "file": {"uri": part["url"], "name": part.get("filename")}}
    return part


def text_of(params: dict[str, Any]) -> str:
    msg = params.get("message")
    if isinstance(msg, str):
        return msg.strip()
    parts = msg.get("parts") if isinstance(msg, dict) else None
    texts = [
        p["text"]
        for p in (parts if isinstance(parts, list) else [])
        if isinstance(p, dict) and isinstance(p.get("text"), str)
    ]
    return " ".join(texts).strip()[:4000]


def _route_text(text: str, params: dict[str, Any]) -> None:
    """Fill in what a sentence asks for. What the caller named itself is never replaced."""
    if m := _URL_RE.search(text):
        params.setdefault("url", m.group(0).rstrip(".,;:!?)]}"))
        return
    if m := _TASK_RE.search(text):
        params.setdefault("taskId", m.group(0).lower())
    if _ORDER_RE.search(text):
        params["_refusal"] = READ_ONLY_TEXT
        return
    rule, version = _RULE_RE.search(text), _VERSION_RE.search(text)
    if rule:
        params.setdefault("ruleId", rule.group(0).upper())
    if version:
        params.setdefault("version", int(version.group(1)))
    if m := _PAGE_RE.search(text):
        params.setdefault("page", int(m.group(1)))

    if len(text.split()) > 120:
        params["_help"] = (
            "Send a circular as a PDF file part or a public https:// link, not as text."
        )
        return
    plain = _RULE_RE.sub(" ", _TASK_RE.sub(" ", text))
    for pattern, skill, action in _COMPILED:
        if not pattern.search(plain):
            continue
        if action == "gate2_waiting" and rule and version:
            action = "gate2"
        if action in ("backtest", "shadow") and not (rule and version):
            params["_help"] = f"Name the rule and its version to see its {action} result."
            return
        if action == "rollouts" and rule:
            skill, action = "rule_lifecycle_rollout", "rollout"
        if skill == "rule_registry_and_drafts" and rule:
            action = "versions" if "version" in plain.lower() else "get"
        params["skill"] = skill
        if action:
            params["action"] = action
        return
    if rule:
        action = "versions" if "version" in plain.lower() else "get"
        params.update(skill="rule_registry_and_drafts", action=action)
    elif _LATEST_RE.search(plain):
        params["_latest"] = True
    elif not params.get("taskId"):
        params["_help"] = HELP_TEXT


def normalise(method: str, params: dict[str, Any]) -> tuple[str, dict[str, Any], bool]:
    """Return the method to run, the filled-in params, and whether to answer in the 1.0 shape."""
    v1 = method in V1_METHODS
    method = V1_METHODS.get(method, method)
    params = dict(params)
    raw_msg = params.get("message")
    msg = dict(raw_msg) if isinstance(raw_msg, dict) else {}
    parts = msg.get("parts") if isinstance(msg.get("parts"), list) else []
    if msg:
        msg["parts"] = parts = [_old_part(p) for p in parts]
        params["message"] = msg
    elif not isinstance(raw_msg, str):
        params.pop("message", None)

    sources = [params, params.get("metadata"), msg.get("metadata"), msg]
    sources += [p.get("data") for p in parts if isinstance(p, dict)]
    found: dict[str, Any] = {}
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key, name in _FIELDS.items():
            value = source.get(key)
            if value not in (None, "") and name not in found:
                found[name] = value
    params.update(found)
    for name in ("page", "version"):  # 1.0 JSON carries every number as a float
        value = params.get(name)
        if isinstance(value, float) and value.is_integer():
            params[name] = int(value)

    if method in ("message/send", "message/stream"):
        text = text_of(params)
        has_file = any(isinstance(p, dict) and isinstance(p.get("file"), dict) for p in parts)
        if text and not params.get("skill") and not params.get("url") and not has_file:
            _route_text(text, params)
        if not isinstance(params.get("message"), dict):
            params.pop("message", None)
    return method, params, v1


# ---------------------------------------------------------------------- answers in the 1.0 shape


def _v1_part(part: dict[str, Any]) -> dict[str, Any]:
    if "data" in part:
        return {"data": part["data"], "mediaType": "application/json"}
    return {"text": str(part.get("text", "")), "mediaType": "text/plain"}


def _v1_artifact(art: dict[str, Any]) -> dict[str, Any]:
    return {**art, "parts": [_v1_part(p) for p in art.get("parts") or []]}


def _v1_status(state: str, timestamp: Any, text: Any, task_id: str) -> dict[str, Any]:
    status: dict[str, Any] = {"state": _V1_STATES.get(state, "TASK_STATE_WORKING")}
    if timestamp:
        status["timestamp"] = timestamp
    if text:
        status["message"] = {
            "messageId": uuid.uuid4().hex,
            "taskId": task_id,
            "contextId": task_id,
            "role": "ROLE_AGENT",
            "parts": [{"text": str(text)}],
        }
    return status


def v1_message(msg: dict[str, Any]) -> dict[str, Any]:
    return {
        "messageId": uuid.uuid4().hex,
        "role": "ROLE_AGENT",
        "parts": [_v1_part(p) for p in msg.get("parts") or []],
        "metadata": msg.get("metadata") or {},
    }


def v1_task(task: dict[str, Any]) -> dict[str, Any]:
    """Our events are not A2A messages, so they go in the metadata and not in ``history``."""
    old, tid = task["status"], task["id"]
    events = [
        {"timestamp": e.get("timestamp"), "stage": e.get("stage"), "message": e.get("message")}
        for e in (task.get("history") or [])[-20:]
    ]
    return {
        "id": tid,
        "contextId": tid,
        "status": _v1_status(old["state"], old.get("timestamp"), old.get("message"), tid),
        "artifacts": [_v1_artifact(a) for a in task.get("artifacts") or []],
        "metadata": {**(task.get("metadata") or {}), "recent_events": events},
    }


def to_v1(result: dict[str, Any], method: str) -> dict[str, Any]:
    if isinstance(result.get("message"), dict) and "status" not in result:
        return {"message": v1_message(result["message"])}
    if method == "tasks/list":
        items = [v1_task(t) for t in result["tasks"]]
        return {**result, "tasks": items}
    task = v1_task(result)
    if method in ("message/send", "message/stream"):
        return {"task": task}
    # GetTask and CancelTask answer with the task itself. The mirror keeps
    # result.task.metadata.telemetry readable at the same place for every method.
    return {**task, "task": {"id": task["id"], "metadata": task["metadata"]}}


def v1_status_update(task_id: str, state: str, timestamp: str, text: Any, meta: Any) -> dict:
    update: dict[str, Any] = {
        "taskId": task_id,
        "contextId": task_id,
        "status": _v1_status(state, timestamp, text, task_id),
    }
    if meta:
        update["metadata"] = meta
    return {"statusUpdate": update}


def v1_artifact_update(task_id: str, art: dict[str, Any]) -> dict[str, Any]:
    return {
        "artifactUpdate": {
            "taskId": task_id,
            "contextId": task_id,
            "artifact": _v1_artifact(art),
            "lastChunk": True,
        }
    }
