"""Allow-listed tools. Invoice writes go through the approval service only."""

from __future__ import annotations

from app.rules.catalog import rule_catalog as catalog_entries
from app.rules.corrections import build_proposal
from app.services.analytics import analytics
from app.services.dataset import apply_filters, find_items, public_item, validated_rows
from app.services.proposals import ApprovalError, approve, reject
from app.store import row_hash, save_proposal

MAX_TABLE = 50


def _select(
    items: list[dict],
    record_ids: list[str] | None = None,
    uids: list[int] | None = None,
    invoice_ids: list[str] | None = None,
    currency: str | None = None,
    status: str | None = None,
    rule: str | None = None,
) -> list[dict]:
    targeted = bool(record_ids or uids or invoice_ids)
    if not targeted:
        return apply_filters(
            items,
            {"currency": currency or "", "status": status or "all", "rule": rule or ""},
        )
    chosen: dict[int, dict] = {}
    if invoice_ids:
        wanted = {value.upper() for value in invoice_ids}
        for item in items:
            if item["row"]["invoice_id"].upper() in wanted:
                chosen[item["row"]["uid"]] = item
    if record_ids or uids:
        for item in find_items(items, record_ids, uids):
            chosen[item["row"]["uid"]] = item
    return list(chosen.values())


def retrieve_records(
    record_ids: list[str] | None = None,
    uids: list[int] | None = None,
    invoice_ids: list[str] | None = None,
    currency: str | None = None,
    status: str | None = None,
    rule: str | None = None,
    limit: int = 20,
) -> dict:
    items = _select(validated_rows(), record_ids, uids, invoice_ids, currency, status, rule)
    public = [public_item(item) for item in items]
    return {
        "matched": len(public),
        "records": public[:limit],
        "truncated": len(public) > limit,
    }


def validate_records(
    record_ids: list[str] | None = None,
    uids: list[int] | None = None,
    invoice_ids: list[str] | None = None,
) -> dict:
    detailed = bool(record_ids or uids or invoice_ids)
    items = _select(validated_rows(), record_ids, uids, invoice_ids)
    figures = analytics()["summary"] if not detailed else _subset_summary(items)
    records = []
    for item in items:
        validation = item["validation"]
        if detailed or not validation.valid or validation.security_warnings:
            payload = validation.to_dict(detail=detailed or not validation.valid)
            payload["uid"] = item["row"]["uid"]
            payload["invoice_id"] = item["row"]["invoice_id"]
            payload["currency"] = item["row"]["currency"]
            payload["total_amount"] = item["row"]["total_amount"]
            if not validation.valid:
                payload["messages"] = [rule["message"] for rule in payload["rules"] if rule["status"] == "fail"]
            records.append(payload)
    invalid_rows = [record for record in records if not record["valid"]]
    return {
        "summary": figures,
        "breakdown": analytics()["charts"]["errors_by_rule"] if not detailed else _subset_breakdown(items),
        "matched": len(items),
        "invalid_count": sum(1 for item in items if not item["validation"].valid),
        "records": invalid_rows[:MAX_TABLE] if not detailed else records,
        "truncated": (not detailed) and len(invalid_rows) > MAX_TABLE,
        "missing": detailed and not items,
    }


def propose_correction(
    record_ids: list[str] | None = None,
    uids: list[int] | None = None,
    invoice_ids: list[str] | None = None,
    session_id: str | None = None,
    reuse_only: bool = False,
) -> dict:
    if not (record_ids or uids or invoice_ids):
        return {"error": "record_required", "proposals": []}
    chosen = _select(validated_rows(), record_ids, uids, invoice_ids)
    if not chosen:
        return {"error": "record_required", "proposals": []}
    proposals = []
    for item in chosen[:5]:
        draft = build_proposal(item["row"], item["validation"])
        if draft["mode"] == "none":
            proposals.append(draft)
            continue
        if reuse_only:
            from app.store import find_open_proposal

            existing = find_open_proposal(item["row"]["uid"], row_hash(item["row"]))
            proposals.append(existing or draft)
            continue
        saved = save_proposal(session_id, item["row"], draft, row_hash(item["row"]))
        proposals.append(saved)
    return {"proposals": proposals}


def _subset_summary(items: list[dict]) -> dict:
    total = len(items)
    valid = sum(1 for item in items if item["validation"].valid)
    warnings = sum(1 for item in items if item["validation"].security_warnings)
    score = round((valid / total) * 100, 1) if total else 0.0
    return {
        "total": total,
        "valid": valid,
        "invalid": total - valid,
        "quality_score": score,
        "resolved_exceptions": 0,
        "unresolved_exceptions": total - valid,
        "security_warnings": warnings,
    }


def _subset_breakdown(items: list[dict]) -> list[dict]:
    from app.config import RULE_NAMES

    counts = {rule_id: 0 for rule_id in RULE_NAMES}
    for item in items:
        for rule_id in item["validation"].failed_rules:
            counts[rule_id] = counts.get(rule_id, 0) + 1
    return [
        {"rule_id": rule_id, "name": name, "count": counts[rule_id]}
        for rule_id, name in RULE_NAMES.items()
        if counts[rule_id]
    ]


def dataset_metrics(
    currency: str | None = None,
    status: str | None = None,
    rule: str | None = None,
    payment: str | None = None,
) -> dict:
    filters = {}
    if currency:
        filters["currency"] = currency
    if status:
        filters["status"] = status
    if rule:
        filters["rule"] = rule
    if payment:
        filters["payment"] = payment
    return analytics(filters or None)


def lookup_rules(rule_ids: list[str] | None = None) -> dict:
    rules = catalog_entries()
    if rule_ids:
        wanted = set(rule_ids)
        rules = [rule for rule in rules if rule["rule_id"] in wanted]
    return {"count": len(rules), "focused": bool(rule_ids), "rules": rules}


def application_guide() -> dict:
    count = len(catalog_entries())
    return {
        "text": (
            f"This workspace checks the loaded invoices with {count} configured validation rules. "
            "The analyst agent explains the dataset, the failures, and the rules. "
            "The correction agent proposes a change and shows the old and new values. "
            "Nothing is written until you approve that proposal. Reject leaves the row unchanged. "
            "After an approval the row is validated again. "
            "The quality score is valid records divided by total records, times 100. "
            "A security warning on a note does not change that score."
        )
    }


def decide_proposal(proposal_id: str | None = None, action: str | None = None) -> dict:
    if action not in {"approve", "reject"} or not proposal_id:
        return {"error": "Say which proposal to approve or reject.", "written": False}
    try:
        result = approve(proposal_id) if action == "approve" else reject(proposal_id)
    except ApprovalError as exc:
        return {"error": exc.message, "written": False}
    result["written"] = action == "approve"
    return result


TOOLS = {
    "retrieve_records": retrieve_records,
    "validate_records": validate_records,
    "propose_correction": propose_correction,
    "dataset_metrics": dataset_metrics,
    "rule_catalog": lookup_rules,
    "application_guide": application_guide,
    "decide_proposal": decide_proposal,
}
