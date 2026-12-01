"""Build a correction proposal from a validation result.

A proposal is writable only when every failure can be derived. Missing
identifiers, bad dates, unknown codes, and impossible inputs stay in manual
review. This module does not write.
"""

from __future__ import annotations

from app.config import FIELD_LABELS
from app.rules.engine import CURRENCIES, RowValidation

DERIVED_FIELDS = (
    ("subtotal", "R06"),
    ("tax_amount", "R07"),
    ("total_amount", "R08"),
)


def build_proposal(row: dict, validation: RowValidation) -> dict:
    failures = [rule for rule in validation.rules if rule.status == "fail"]
    manual = []
    auto = []
    currency = str(row.get("currency") or "").strip()
    for rule in failures:
        if rule.rule_id == "R03" and currency.upper() in CURRENCIES and currency not in CURRENCIES:
            auto.append(rule)
        elif rule.rule_id in {"R06", "R07", "R08"}:
            auto.append(rule)
        else:
            manual.append(rule)

    invoice_id = str(row.get("invoice_id") or "").strip()
    base = {
        "uid": row.get("uid"),
        "record_id": validation.record_id,
        "invoice_id": invoice_id,
        "rules": [rule.rule_id for rule in failures],
        "security_warnings": list(validation.security_warnings),
    }

    if not failures:
        summary = "This record passes every invoice rule."
        if validation.security_warnings:
            summary = "This record is valid. A security warning was recorded and was not followed."
        return {
            **base,
            "mode": "none",
            "status": "none",
            "approve_enabled": False,
            "changes": [],
            "reasons": [],
            "summary": summary,
        }

    if manual:
        return {
            **base,
            "mode": "manual",
            "status": "manual",
            "approve_enabled": False,
            "changes": [],
            "reasons": [rule.message for rule in manual],
            "summary": "Manual review is required. No replacement value can be derived without inventing data.",
        }

    changes = []
    if any(rule.rule_id == "R03" for rule in auto):
        normalized = currency.upper()
        if currency != normalized:
            changes.append(_change("currency", currency, normalized, "R03"))
    if any(rule.rule_id in {"R06", "R07", "R08"} for rule in auto):
        for field_name, rule_id in DERIVED_FIELDS:
            new_value = validation.calculated.get(field_name)
            old_value = str(row.get(field_name) or "").strip()
            if new_value and old_value != new_value:
                changes.append(_change(field_name, old_value, new_value, rule_id))

    if not changes:
        return {
            **base,
            "mode": "manual",
            "status": "manual",
            "approve_enabled": False,
            "changes": [],
            "reasons": ["The failure is real, but no safe derived value is available."],
            "summary": "Manual review is required.",
        }

    return {
        **base,
        "mode": "auto",
        "status": "pending",
        "approve_enabled": True,
        "changes": changes,
        "reasons": [rule.message for rule in auto],
        "summary": "The proposed values are recalculated from valid inputs. Nothing is written until approval.",
    }


def _change(field_name: str, old: str, new: str, rule_id: str) -> dict:
    return {
        "field": field_name,
        "label": FIELD_LABELS.get(field_name, field_name),
        "old": old or "(empty)",
        "new": new,
        "rule_id": rule_id,
    }

