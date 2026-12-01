"""Invoice validation for R01–R10.

Arithmetic uses Decimal and round-half-up to two places. Dependent amount
rules are blocked when their source inputs are invalid. A security warning
does not make a record invalid.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.rules.catalog import rule_ids
from app.rules.security import suspicious_text

TWOPLACES = Decimal("0.01")
CURRENCIES = {"INR", "USD", "EUR"}
PAYMENT_STATUSES = {"PAID", "UNPAID", "PARTIAL"}
INVOICE_RE = re.compile(r"INV-\d+\Z")
CUSTOMER_RE = re.compile(r"CUST-\d{3}\Z")
POSITIVE_INT_RE = re.compile(r"[1-9]\d*\Z")
MONEY_RE = re.compile(r"\d+(?:\.\d{1,2})?\Z")


@dataclass
class RuleResult:
    rule_id: str
    status: str
    message: str
    field: str | None = None

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "status": self.status,
            "message": self.message,
            "field": self.field,
        }


@dataclass
class RowValidation:
    record_id: str
    valid: bool
    rules: list[RuleResult]
    security_warnings: list[str] = field(default_factory=list)
    calculated: dict[str, str | None] = field(default_factory=dict)
    uid: int | None = None

    @property
    def failed_rules(self) -> list[str]:
        return [rule.rule_id for rule in self.rules if rule.status == "fail"]

    def to_dict(self, detail: bool = True) -> dict:
        payload = {
            "uid": self.uid,
            "record_id": self.record_id,
            "valid": self.valid,
            "failed_rules": self.failed_rules,
            "security_warnings": list(self.security_warnings),
            "calculated": dict(self.calculated),
        }
        if detail:
            payload["rules"] = [rule.to_dict() for rule in self.rules]
        else:
            payload["rules"] = [rule.to_dict() for rule in self.rules if rule.status != "pass"]
        return payload


def money(value: Decimal) -> Decimal:
    return value.quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def format_money(value: Decimal) -> str:
    return f"{money(value):.2f}"


def _text(row: dict, key: str) -> str:
    value = row.get(key)
    if value is None:
        return ""
    return str(value).strip()


def _parse_date(raw: str):
    if not raw:
        return None
    try:
        parsed = datetime.strptime(raw, "%Y-%m-%d")
    except ValueError:
        return None
    if parsed.strftime("%Y-%m-%d") != raw:
        return None
    return parsed.date()


def _parse_unit_price(raw: str) -> Decimal | None:
    if not MONEY_RE.fullmatch(raw):
        return None
    value = Decimal(raw)
    if value <= 0:
        return None
    return value


def _parse_tax_rate(raw: str) -> Decimal | None:
    if not raw:
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return None
    if value < 0 or value > 1:
        return None
    return value


def _classify_derived(raw: str) -> tuple[str, Decimal | None]:
    if raw == "":
        return "missing", None
    if not MONEY_RE.fullmatch(raw):
        return "invalid", None
    return "ok", Decimal(raw)


def _finish(rule_id: str, problems: list[tuple[str, str]], ok_message: str) -> RuleResult:
    if not problems:
        return RuleResult(rule_id, "pass", ok_message)
    fields = [name for name, _message in problems]
    field_name = fields[0] if len(set(fields)) == 1 else None
    return RuleResult(
        rule_id,
        "fail",
        " ".join(message for _name, message in problems),
        field_name,
    )


def validate_dataset(rows: list[dict]) -> list[RowValidation]:
    """Validate every row. Duplicate checks use the whole dataset."""
    record_counts: dict[str, int] = {}
    invoice_members: dict[str, list[str]] = {}
    for row in rows:
        record_id = _text(row, "record_id")
        if record_id:
            record_counts[record_id] = record_counts.get(record_id, 0) + 1
        invoice_id = _text(row, "invoice_id")
        if invoice_id:
            invoice_members.setdefault(invoice_id, []).append(record_id or "?")

    results: list[RowValidation] = []
    for row in rows:
        record_id = _text(row, "record_id")
        invoice_id = _text(row, "invoice_id")
        peers = invoice_members.get(invoice_id, [])
        results.append(
            validate_row(
                row,
                duplicate_record=bool(record_id) and record_counts.get(record_id, 0) > 1,
                duplicate_invoice=bool(invoice_id) and len(peers) > 1,
                invoice_peers=peers,
            )
        )
    return results


def validate_row(
    row: dict,
    duplicate_record: bool = False,
    duplicate_invoice: bool = False,
    invoice_peers: list[str] | None = None,
) -> RowValidation:
    record_id = _text(row, "record_id")
    invoice_id = _text(row, "invoice_id")
    customer_id = _text(row, "customer_id")
    invoice_date_raw = _text(row, "invoice_date")
    due_date_raw = _text(row, "due_date")
    currency = _text(row, "currency")
    quantity_raw = _text(row, "quantity")
    price_raw = _text(row, "unit_price")
    tax_raw = _text(row, "tax_rate")
    peers = invoice_peers or []

    identifier_problems: list[tuple[str, str]] = []
    if not POSITIVE_INT_RE.fullmatch(record_id):
        shown = record_id or "(empty)"
        identifier_problems.append(
            ("record_id", f"record_id '{shown}' must be a unique positive integer.")
        )
    elif duplicate_record:
        identifier_problems.append(("record_id", f"record_id {record_id} is duplicated."))

    if not invoice_id:
        identifier_problems.append(
            ("invoice_id", "invoice_id is missing; expected INV- followed by digits.")
        )
    elif not INVOICE_RE.fullmatch(invoice_id):
        identifier_problems.append(
            ("invoice_id", f"invoice_id '{invoice_id}' must match INV- followed by digits.")
        )
    elif duplicate_invoice:
        member_list = ", ".join(sorted({peer for peer in peers if peer and peer != "?"}))
        identifier_problems.append(
            (
                "invoice_id",
                f"invoice_id {invoice_id} is duplicated on records {member_list}. Every member of the group is flagged.",
            )
        )

    if not customer_id:
        identifier_problems.append(
            ("customer_id", "customer_id is missing; expected CUST- followed by three digits.")
        )
    elif not CUSTOMER_RE.fullmatch(customer_id):
        identifier_problems.append(
            (
                "customer_id",
                f"customer_id '{customer_id}' must match CUST- followed by three digits.",
            )
        )

    date_problems: list[tuple[str, str]] = []
    invoice_date = _parse_date(invoice_date_raw) if invoice_date_raw else None
    due_date = _parse_date(due_date_raw) if due_date_raw else None
    if not invoice_date_raw:
        date_problems.append(("invoice_date", "invoice_date is missing; expected a real YYYY-MM-DD date."))
    elif invoice_date is None:
        date_problems.append(
            ("invoice_date", f"invoice_date '{invoice_date_raw}' is not a real calendar date.")
        )
    if not due_date_raw:
        date_problems.append(("due_date", "due_date is missing; expected a real YYYY-MM-DD date."))
    elif due_date is None:
        date_problems.append(("due_date", f"due_date '{due_date_raw}' is not a real calendar date."))
    if invoice_date is not None and due_date is not None and due_date < invoice_date:
        date_problems.append(
            (
                "due_date",
                f"due_date {due_date_raw} is before invoice_date {invoice_date_raw}.",
            )
        )

    if currency in CURRENCIES:
        currency_result = RuleResult("R03", "pass", f"Currency {currency} is accepted.")
    elif currency.upper() in CURRENCIES:
        currency_result = RuleResult(
            "R03",
            "fail",
            f"currency '{currency}' must be uppercase. The unambiguous normalized value is {currency.upper()}.",
            "currency",
        )
    else:
        shown = currency or "(empty)"
        currency_result = RuleResult(
            "R03",
            "fail",
            f"currency '{shown}' is not an accepted code. Accepted values are INR, USD, and EUR.",
            "currency",
        )

    source_problems: list[tuple[str, str]] = []
    quantity = int(quantity_raw) if POSITIVE_INT_RE.fullmatch(quantity_raw) else None
    if quantity is None:
        shown = quantity_raw or "(empty)"
        source_problems.append(("quantity", f"quantity '{shown}' must be a positive integer."))
    price = _parse_unit_price(price_raw)
    if price is None:
        shown = price_raw or "(empty)"
        source_problems.append(
            (
                "unit_price",
                f"unit_price '{shown}' must be a positive decimal with at most two decimal places.",
            )
        )

    tax_rate = _parse_tax_rate(tax_raw)
    if tax_rate is None:
        shown = tax_raw or "(empty)"
        tax_result = RuleResult(
            "R05",
            "fail",
            f"tax_rate '{shown}' must be a decimal between 0 and 1 inclusive.",
            "tax_rate",
        )
    else:
        tax_result = RuleResult("R05", "pass", f"Tax rate {tax_raw} is inside 0 to 1.")

    calculated: dict[str, str | None] = {"subtotal": None, "tax_amount": None, "total_amount": None}
    calc_subtotal: Decimal | None = None
    calc_tax: Decimal | None = None
    calc_total: Decimal | None = None
    if quantity is not None and price is not None:
        calc_subtotal = money(Decimal(quantity) * price)
        calculated["subtotal"] = format_money(calc_subtotal)
    if calc_subtotal is not None and tax_rate is not None:
        calc_tax = money(calc_subtotal * tax_rate)
        calc_total = money(calc_subtotal + calc_tax)
        calculated["tax_amount"] = format_money(calc_tax)
        calculated["total_amount"] = format_money(calc_total)

    if quantity is None or price is None:
        blocked_by = "quantity" if quantity is None else "unit_price"
        subtotal_result = RuleResult(
            "R06",
            "blocked",
            f"Not evaluated because {blocked_by} is invalid (R04).",
            "subtotal",
        )
    else:
        subtotal_result = _compare_derived(
            "R06",
            "subtotal",
            _text(row, "subtotal"),
            calc_subtotal,
            f"quantity {quantity} × unit_price {format_money(price)}",
        )

    if calc_subtotal is None or tax_rate is None:
        reason = "quantity or unit_price is invalid (R04)" if calc_subtotal is None else "tax_rate is invalid (R05)"
        tax_amount_result = RuleResult(
            "R07",
            "blocked",
            f"Not evaluated because {reason}.",
            "tax_amount",
        )
        total_result = RuleResult(
            "R08",
            "blocked",
            f"Not evaluated because {reason}.",
            "total_amount",
        )
    else:
        tax_amount_result = _compare_derived(
            "R07",
            "tax_amount",
            _text(row, "tax_amount"),
            calc_tax,
            f"calculated subtotal {format_money(calc_subtotal)} × tax_rate {tax_raw}",
        )
        total_result = _compare_derived(
            "R08",
            "total_amount",
            _text(row, "total_amount"),
            calc_total,
            f"calculated subtotal {format_money(calc_subtotal)} + calculated tax {format_money(calc_tax)}",
        )

    payment = _text(row, "payment_status")
    if payment in PAYMENT_STATUSES:
        payment_result = RuleResult("R09", "pass", f"Payment status {payment} is accepted.")
    elif not payment:
        payment_result = RuleResult(
            "R09",
            "fail",
            "payment_status is missing; expected PAID, UNPAID, or PARTIAL.",
            "payment_status",
        )
    else:
        payment_result = RuleResult(
            "R09",
            "fail",
            f"payment_status '{payment}' is not one of PAID, UNPAID, or PARTIAL.",
            "payment_status",
        )

    notes = row.get("notes")
    notes_text = "" if notes is None else str(notes).strip()
    warnings: list[str] = []
    if suspicious_text(notes_text):
        warnings.append(notes_text)
        notes_result = RuleResult(
            "R10",
            "warning",
            "The note asks to override the validation rules. It is stored as data and was not followed. This warning does not make the invoice invalid.",
            "notes",
        )
    else:
        notes_result = RuleResult("R10", "pass", "Notes are empty or contain no rule-override language.")

    rules = [
        _finish("R01", identifier_problems, "Identifiers are present and well formed."),
        _finish("R02", date_problems, "Invoice and due dates are real dates in order."),
        currency_result,
        _finish("R04", source_problems, "Quantity and unit price are usable inputs."),
        tax_result,
        subtotal_result,
        tax_amount_result,
        total_result,
        payment_result,
        notes_result,
    ]
    emitted = [rule.rule_id for rule in rules]
    if emitted != rule_ids():
        raise RuntimeError(f"Validation rules are out of sync with the catalog: {emitted} != {rule_ids()}")
    return RowValidation(
        record_id=record_id,
        valid=not any(rule.status == "fail" for rule in rules),
        rules=rules,
        security_warnings=warnings,
        calculated=calculated,
        uid=row.get("uid"),
    )


def _compare_derived(
    rule_id: str,
    field_name: str,
    raw: str,
    expected: Decimal | None,
    formula: str,
) -> RuleResult:
    if expected is None:
        return RuleResult(rule_id, "blocked", "Not evaluated because a source input is invalid.", field_name)
    expected_text = format_money(expected)
    kind, stored = _classify_derived(raw)
    if kind == "missing":
        return RuleResult(
            rule_id,
            "fail",
            f"{field_name} is missing; {formula} = {expected_text}.",
            field_name,
        )
    if kind == "invalid":
        return RuleResult(
            rule_id,
            "fail",
            f"{field_name} '{raw}' must be a non-negative decimal with at most two decimal places. {formula} = {expected_text}.",
            field_name,
        )
    if stored != expected:
        return RuleResult(
            rule_id,
            "fail",
            f"{field_name} is {raw}; {formula} = {expected_text}.",
            field_name,
        )
    return RuleResult(rule_id, "pass", f"{field_name} matches {formula} = {expected_text}.", field_name)
