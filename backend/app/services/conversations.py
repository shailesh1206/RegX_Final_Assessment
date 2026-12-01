"""Present chats from the current records. Stored prompts stay in the database."""

from __future__ import annotations

import re

from app.rules.corrections import build_proposal
from app.services.analytics import analytics
from app.services.dataset import validated_rows
from app.store import get_proposal, row_hash, save_proposal

_RECORD_RE = re.compile(r"\brecord\s*#?\s*(\d+)\b", re.IGNORECASE)


def present_sessions(sessions: list[dict]) -> list[dict]:
    items = validated_rows()
    by_id = {str(item["row"]["record_id"]): item for item in items}
    total = len(items)
    valid = sum(1 for item in items if item["validation"].valid)
    score = round((valid / total) * 100, 1) if total else 0.0
    invalid_count = total - valid
    presented = []
    seen: set[str] = set()
    for session in sessions:
        if int(session.get("message_count") or 0) == 0:
            continue
        title, status, detail = _presentation(session, by_id, score, invalid_count)
        if title in seen:
            continue
        seen.add(title)
        presented.append(
            {
                "id": session["id"],
                "title": title,
                "status": status,
                "detail": detail,
                "created_at": session["created_at"],
            }
        )
    return presented


def refresh_messages(messages: list[dict]) -> list[dict]:
    items = validated_rows()
    by_id = {str(item["row"]["record_id"]): item for item in items}
    by_uid = {item["row"]["uid"]: item for item in items}
    figures = analytics()
    for message in messages:
        if message.get("role") != "assistant":
            continue
        payload = message.get("payload") or {}
        blocks = payload.get("blocks") or []
        tasks = payload.get("tasks") or []
        record_changed = False
        counts_changed = False
        for block in blocks:
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "checklist":
                item = by_uid.get(block.get("uid")) or by_id.get(str(block.get("record_id") or ""))
                if item is None:
                    continue
                validation = item["validation"]
                if block.get("valid") is not None and bool(block.get("valid")) != validation.valid:
                    record_changed = True
                block["uid"] = item["row"]["uid"]
                block["record_id"] = item["row"]["record_id"]
                block["invoice_id"] = item["row"]["invoice_id"]
                block["valid"] = validation.valid
                block["warnings"] = list(validation.security_warnings)
                block["items"] = [rule.to_dict() for rule in validation.rules]
            elif kind == "summary":
                live = figures["summary"]
                if block.get("valid") != live.get("valid") or block.get("invalid") != live.get("invalid"):
                    counts_changed = True
                block.update(live)
            elif kind == "error_table":
                block["rows"] = _invalid_rows(items)
            elif kind == "breakdown":
                block["items"] = figures["charts"]["errors_by_rule"]
            elif kind == "correction":
                _rebind_proposal(block, message.get("session_id"), by_id, by_uid)
        if record_changed:
            message["content"] = _explain_now(blocks, by_id, by_uid)
        elif counts_changed and "explain" not in tasks:
            message["content"] = _summary_now(figures["summary"])
    return messages


def _rebind_proposal(block: dict, session_id: str | None, by_id: dict, by_uid: dict) -> None:
    proposal = block.get("proposal") if isinstance(block.get("proposal"), dict) else {}
    if proposal.get("id") and get_proposal(proposal["id"]):
        return
    record_id = str(proposal.get("record_id") or "")
    item = by_uid.get(proposal.get("uid")) or by_id.get(record_id)
    if item is None:
        block["proposal"] = {
            **proposal,
            "status": "missing",
            "approve_enabled": False,
            "summary": "This correction is no longer available because the working set was replaced. Ask for the record again.",
        }
        return
    draft = build_proposal(item["row"], item["validation"])
    if draft["mode"] == "none":
        draft["approve_enabled"] = False
        block["proposal"] = draft
        return
    block["proposal"] = save_proposal(session_id, item["row"], draft, row_hash(item["row"]))


def _presentation(session: dict, by_id: dict, score: float, invalid_count: int) -> tuple[str, str, str]:
    title = " ".join(str(session.get("title") or "").split())
    record_ids: list[str] = []
    for record_id in session.get("last_record_ids") or []:
        text = str(record_id)
        if text and text not in record_ids:
            record_ids.append(text)
    for record_id in _RECORD_RE.findall(title):
        if record_id not in record_ids:
            record_ids.append(record_id)
    if record_ids:
        return _record_presentation(record_ids[:3], by_id)
    lower = title.lower()
    if "breakdown" in lower:
        return "Error breakdown", "neutral", f"Failed rules only · {score}% quality"
    if "summar" in lower:
        return "Dataset summary", "neutral", f"{score}% quality · {invalid_count} invalid"
    if "invalid" in lower or "violate" in lower:
        return "Invalid records", "invalid", f"{invalid_count} open · {score}% quality"
    if any(word in lower for word in ("suggest", "fix", "correct", "apply")):
        return "Correction", "neutral", "Awaiting a decision"
    if title in {"", "New chat"}:
        return "New chat", "neutral", ""
    return title[:48], "neutral", ""


def _record_presentation(record_ids: list[str], by_id: dict) -> tuple[str, str, str]:
    title = f"Record {record_ids[0]}" if len(record_ids) == 1 else "Records " + ", ".join(record_ids)
    states: list[str] = []
    rules: list[str] = []
    for record_id in record_ids:
        item = by_id.get(record_id)
        if item is None:
            continue
        validation = item["validation"]
        if validation.valid:
            states.append("valid")
        else:
            states.append("invalid")
            for rule_id in validation.failed_rules[:2]:
                if rule_id not in rules:
                    rules.append(rule_id)
    if "invalid" in states:
        return title, "invalid", ", ".join(rules)
    if states:
        return title, "valid", "Passes the invoice rules"
    return title, "neutral", ""


def _invalid_rows(items: list[dict]) -> list[dict]:
    rows = []
    for item in items:
        validation = item["validation"]
        if validation.valid:
            continue
        rows.append(
            {
                "uid": item["row"]["uid"],
                "record_id": item["row"]["record_id"],
                "invoice_id": item["row"]["invoice_id"],
                "rules": validation.failed_rules,
                "detail": " ".join(rule.message for rule in validation.rules if rule.status == "fail"),
            }
        )
    return rows[:50]


def _explain_now(blocks: list[dict], by_id: dict, by_uid: dict) -> str:
    lines = []
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") != "checklist":
            continue
        item = by_uid.get(block.get("uid")) or by_id.get(str(block.get("record_id") or ""))
        if item is None:
            continue
        lines.append(_explain_line(item))
    return "\n\n".join(lines) or "The record was checked again against the current working set."


def _explain_line(item: dict) -> str:
    row = item["row"]
    validation = item["validation"]
    name = f"Record {validation.record_id} ({row.get('invoice_id') or 'no invoice id'})"
    if validation.valid and validation.security_warnings:
        return (
            f"{name} is valid. R10 raised a security warning because the note tries to override the rules. "
            "The note was not followed."
        )
    if validation.valid:
        return f"{name} passes the invoice rules."
    detail = " ".join(rule.message for rule in validation.rules if rule.status == "fail")
    return f"{name} is invalid. {detail}".strip()


def _summary_now(summary: dict) -> str:
    warnings = summary.get("security_warnings") or 0
    warning_sentence = (
        f" Security warnings: {warnings}. Those warnings are excluded from the quality score."
        if warnings
        else ""
    )
    return (
        f"The working set has {summary.get('total', 0)} invoices. "
        f"{summary.get('valid', 0)} are valid and {summary.get('invalid', 0)} are invalid. "
        f"Quality score: {summary.get('quality_score', 0)}%. "
        f"Unresolved exceptions: {summary.get('unresolved_exceptions', 0)}. "
        f"Resolved after approval: {summary.get('resolved_exceptions', 0)}."
        + warning_sentence
    )
