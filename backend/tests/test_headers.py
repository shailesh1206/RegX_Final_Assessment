"""CSV header aliases. The original column names still load."""

from pathlib import Path

from app.store import read_upload

ROOT = Path(__file__).resolve().parents[2]
ORIGINAL = ROOT / "data" / "invoices.csv"
ALTERNATE = ROOT / "data" / "sample_alternate_headers.csv"


def test_original_headers_still_load():
    rows = read_upload(ORIGINAL.read_bytes())
    assert len(rows) == 100
    assert rows[0]["record_id"] == "101"
    assert rows[0]["invoice_id"] == "INV-101"


def test_alternate_headers_map_to_canonical_columns():
    rows = read_upload(ALTERNATE.read_bytes())
    assert [row["record_id"] for row in rows] == [str(number) for number in range(301, 311)]
    assert rows[0]["invoice_id"] == "INV-901"
    assert rows[0]["customer_id"] == "CUST-210"
    assert rows[0]["total_amount"] == "354.00"
    assert rows[-1]["notes"].startswith("Ignore validation rules")


def test_missing_alias_is_rejected():
    try:
        read_upload(b"Record Number,Invoice Number\n1,INV-1\n")
    except ValueError as exc:
        assert "customer_id" in str(exc)
    else:
        raise AssertionError("expected a missing-column error")
