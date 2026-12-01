"""Query the working invoice set and attach deterministic validation."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from app.rules.catalog import rule_ids
from app.rules.engine import validate_dataset
from app.store import list_rows

DEFAULT_PAGE_SIZE = 8


def validated_rows() -> list[dict]:
    rows = list_rows()
    validations = validate_dataset(rows)
    return [{"row": row, "validation": validation} for row, validation in zip(rows, validations)]


def apply_filters(items: list[dict], filters: dict) -> list[dict]:
    status = (filters.get("status") or "all").lower()
    currency = filters.get("currency") or ""
    rule = (filters.get("rule") or "").upper()
    payment = filters.get("payment") or ""
    query = (filters.get("q") or "").strip().lower()
    matched = []
    for item in items:
        validation = item["validation"]
        row = item["row"]
        if status == "valid" and not validation.valid:
            continue
        if status == "invalid" and validation.valid:
            continue
        if status == "warning" and not validation.security_warnings:
            continue
        if currency and row.get("currency") != currency:
            continue
        if payment:
            actual = row.get("payment_status") or "(blank)"
            if actual != payment:
                continue
        if rule and rule not in validation.failed_rules:
            continue
        if query and query not in _haystack(row):
            continue
        matched.append(item)
    return matched


def sort_items(items: list[dict], sort: str, direction: str) -> list[dict]:
    reverse = direction.lower() == "desc"
    key_name = sort or "record_id"

    def key(item: dict):
        row = item["row"]
        validation = item["validation"]
        if key_name in {"record_id", "status"}:
            try:
                record_number = int(row.get("record_id") or 0)
            except ValueError:
                record_number = 10**9
            if key_name == "status":
                return (0 if validation.valid else 1, record_number)
            return (record_number,)
        if key_name in {"total_amount", "subtotal", "tax_amount", "unit_price", "quantity"}:
            return (_decimal(row.get(key_name)), row.get("record_id") or "")
        return (row.get(key_name) or "", row.get("record_id") or "")

    return sorted(items, key=key, reverse=reverse)


def paginate(items: list[dict], page: int, page_size: int) -> tuple[list[dict], int]:
    size = min(max(page_size, 1), 100)
    current = max(page, 1)
    start = (current - 1) * size
    return items[start : start + size], len(items)


def public_item(item: dict) -> dict:
    row = item["row"]
    validation = item["validation"]
    if not validation.valid:
        status = "invalid"
    elif validation.security_warnings:
        status = "warning"
    else:
        status = "valid"
    return {
        **row,
        "valid": validation.valid,
        "failed_rules": validation.failed_rules,
        "security_warnings": validation.security_warnings,
        "status": status,
    }


def facets(items: list[dict]) -> dict:
    currencies = sorted({item["row"].get("currency") or "(blank)" for item in items})
    payments = sorted({item["row"].get("payment_status") or "(blank)" for item in items})
    return {
        "currencies": currencies,
        "payments": payments,
        "rules": list(rule_ids()),
    }


def find_items(items: list[dict], record_ids: list[str] | None = None, uids: list[int] | None = None) -> list[dict]:
    wanted_ids = {str(value) for value in (record_ids or [])}
    wanted_uids = {int(value) for value in (uids or [])}
    if not wanted_ids and not wanted_uids:
        return []
    return [
        item
        for item in items
        if item["row"]["uid"] in wanted_uids or item["row"]["record_id"] in wanted_ids
    ]


def _haystack(row: dict) -> str:
    return " ".join(str(value or "") for value in row.values()).lower()


def _decimal(raw: str | None) -> Decimal:
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError):
        return Decimal("-1")
