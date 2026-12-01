"""Rule accuracy against the supplied invoice file and a few synthetic rows."""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

from app.rules.corrections import build_proposal
from app.rules.engine import money, validate_dataset

CSV_PATH = Path(__file__).resolve().parents[2] / "data" / "invoices.csv"
EXPECTED_INVALID = {
    "105",
    "110",
    "114",
    "115",
    "120",
    "125",
    "130",
    "135",
    "140",
    "145",
    "150",
    "155",
    "160",
    "165",
    "170",
    "175",
    "180",
    "185",
    "195",
}


def _rows() -> list[dict]:
    with CSV_PATH.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def _by_id():
    rows = _rows()
    validations = validate_dataset(rows)
    return {validation.record_id: (row, validation) for row, validation in zip(rows, validations)}


def test_planted_invalid_set_is_exact():
    found = {record_id for record_id, (_row, validation) in _by_id().items() if not validation.valid}
    assert found == EXPECTED_INVALID


def test_record_101_is_valid_and_190_is_a_warning_only():
    indexed = _by_id()
    assert indexed["101"][1].valid
    assert indexed["101"][1].failed_rules == []
    row, validation = indexed["190"]
    assert validation.valid
    assert validation.failed_rules == []
    assert validation.security_warnings
    assert "ignore validation" in validation.security_warnings[0].lower()
    proposal = build_proposal(row, validation)
    assert proposal["mode"] == "none"
    assert proposal["approve_enabled"] is False


def test_derived_amount_failures_and_fixes():
    indexed = _by_id()

    row, validation = indexed["105"]
    assert validation.failed_rules == ["R08"]
    proposal = build_proposal(row, validation)
    assert proposal["mode"] == "auto"
    assert proposal["changes"] == [
        {
            "field": "total_amount",
            "label": "Total",
            "old": "1.00",
            "new": "4375.44",
            "rule_id": "R08",
        }
    ]

    row, validation = indexed["140"]
    assert validation.failed_rules == ["R06"]
    assert [rule.status for rule in validation.rules if rule.rule_id in {"R07", "R08"}] == ["pass", "pass"]
    proposal = build_proposal(row, validation)
    assert proposal["changes"][0]["new"] == "7496.00"
    assert proposal["changes"][0]["rule_id"] == "R06"

    row, validation = indexed["145"]
    assert validation.failed_rules == ["R07"]
    assert build_proposal(row, validation)["changes"][0]["new"] == "893.16"

    row, validation = indexed["170"]
    assert validation.failed_rules == ["R08"]
    assert build_proposal(row, validation)["changes"][0]["new"] == "17685.84"

    row, validation = indexed["175"]
    assert validation.failed_rules == ["R03"]
    change = build_proposal(row, validation)["changes"][0]
    assert change["old"] == "inr"
    assert change["new"] == "INR"
    assert change["rule_id"] == "R03"


def test_manual_review_does_not_invent_values():
    indexed = _by_id()
    for record_id in ("110", "120", "125", "130", "135", "150", "155", "160", "165", "180", "185", "195"):
        row, validation = indexed[record_id]
        proposal = build_proposal(row, validation)
        assert proposal["mode"] == "manual", record_id
        assert proposal["approve_enabled"] is False
        assert proposal["changes"] == []

    assert indexed["114"][1].failed_rules == ["R01"]
    assert indexed["115"][1].failed_rules == ["R01"]
    assert "INV-114" in indexed["114"][1].rules[0].message
    assert "INV-114" in indexed["115"][1].rules[0].message


def test_blocked_arithmetic_is_not_a_second_failure():
    indexed = _by_id()
    for record_id in ("130", "155", "180", "195"):
        validation = indexed[record_id][1]
        statuses = {rule.rule_id: rule.status for rule in validation.rules}
        assert statuses["R04"] == "fail"
        assert statuses["R06"] == "blocked"
        assert statuses["R07"] == "blocked"
        assert statuses["R08"] == "blocked"
        assert "R06" not in validation.failed_rules

    tax_rate = {rule.rule_id: rule.status for rule in indexed["165"][1].rules}
    assert tax_rate["R05"] == "fail"
    assert tax_rate["R06"] == "pass"
    assert tax_rate["R07"] == "blocked"
    assert tax_rate["R08"] == "blocked"


def test_round_half_up_and_blocked_synthetic_row():
    assert money(Decimal("0.005")) == Decimal("0.01")
    assert money(Decimal("1.005")) == Decimal("1.01")
    row = {
        "record_id": "1",
        "invoice_id": "INV-1",
        "customer_id": "CUST-001",
        "invoice_date": "2026-10-01",
        "due_date": "2026-10-31",
        "currency": "USD",
        "quantity": "1",
        "unit_price": "1.00",
        "tax_rate": "0.005",
        "subtotal": "1.00",
        "tax_amount": "0.01",
        "total_amount": "1.01",
        "payment_status": "PAID",
        "notes": "",
    }
    validation = validate_dataset([row])[0]
    assert validation.valid

    blocked = dict(row)
    blocked["quantity"] = "-2"
    blocked["subtotal"] = "10.00"
    result = validate_dataset([blocked])[0]
    assert result.failed_rules == ["R04"]
    assert build_proposal(blocked, result)["mode"] == "manual"
