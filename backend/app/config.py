"""Runtime configuration. Environment variables override files. Files never override the process environment."""

from __future__ import annotations

import os
from pathlib import Path

from app.rules.catalog import rule_names

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
ROOT_DIR = BACKEND_DIR.parent

COLUMNS = [
    "record_id",
    "invoice_id",
    "customer_id",
    "invoice_date",
    "due_date",
    "currency",
    "quantity",
    "unit_price",
    "tax_rate",
    "subtotal",
    "tax_amount",
    "total_amount",
    "payment_status",
    "notes",
]

RULE_NAMES = rule_names()

FIELD_LABELS = {
    "record_id": "Record id",
    "invoice_id": "Invoice id",
    "customer_id": "Customer id",
    "invoice_date": "Invoice date",
    "due_date": "Due date",
    "currency": "Currency",
    "quantity": "Quantity",
    "unit_price": "Unit price",
    "tax_rate": "Tax rate",
    "subtotal": "Subtotal",
    "tax_amount": "Tax amount",
    "total_amount": "Total",
    "payment_status": "Payment status",
    "notes": "Notes",
}


def load_env_files() -> None:
    candidates = (
        ROOT_DIR / ".env",
        BACKEND_DIR / ".env",
        ROOT_DIR / "backend" / ".env",
    )
    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen or not path.is_file():
            continue
        seen.add(resolved)
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_files()


def db_path() -> Path:
    return Path(os.environ.get("DATA_DB", BACKEND_DIR / "var" / "analyst.db"))


def csv_path() -> Path:
    return Path(os.environ.get("DATA_CSV", ROOT_DIR / "data" / "invoices.csv"))


def openai_api_key() -> str:
    return os.environ.get("OPENAI_API_KEY", "").strip()


def openai_base_url() -> str:
    return os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")


def openai_model() -> str:
    return os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip()
