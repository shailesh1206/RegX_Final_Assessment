"""Dashboard aggregates. Every figure is counted from the current rows."""

from __future__ import annotations

from app.config import RULE_NAMES
from app.services.dataset import apply_filters, validated_rows
from app.store import approved_uids


def analytics(filters: dict | None = None) -> dict:
    items = apply_filters(validated_rows(), filters or {})
    approved = approved_uids()
    total = len(items)
    valid = sum(1 for item in items if item["validation"].valid)
    invalid = total - valid
    warnings = sum(1 for item in items if item["validation"].security_warnings)
    resolved = sum(1 for item in items if item["row"]["uid"] in approved and item["validation"].valid)
    score = round((valid / total) * 100, 1) if total else 0.0
    return {
        "summary": {
            "total": total,
            "valid": valid,
            "invalid": invalid,
            "quality_score": score,
            "resolved_exceptions": resolved,
            "unresolved_exceptions": invalid,
            "security_warnings": warnings,
        },
        "charts": {
            "validation_status": [
                {"name": "Valid", "value": valid, "key": "valid"},
                {"name": "Invalid", "value": invalid, "key": "invalid"},
            ],
            "errors_by_rule": _errors_by_rule(items),
            "currency": _counts(items, "currency"),
            "payment_status": _counts(items, "payment_status"),
        },
    }


def _errors_by_rule(items: list[dict]) -> list[dict]:
    counts = {rule_id: 0 for rule_id in RULE_NAMES}
    for item in items:
        for rule_id in item["validation"].failed_rules:
            counts[rule_id] = counts.get(rule_id, 0) + 1
    return [
        {"rule_id": rule_id, "name": RULE_NAMES[rule_id], "count": counts[rule_id]}
        for rule_id in RULE_NAMES
        if counts[rule_id] > 0
    ]


def _counts(items: list[dict], field: str) -> list[dict]:
    counts: dict[str, int] = {}
    for item in items:
        label = item["row"].get(field) or "(blank)"
        counts[label] = counts.get(label, 0) + 1
    return [{"name": name, "value": counts[name], "key": name} for name in sorted(counts)]
