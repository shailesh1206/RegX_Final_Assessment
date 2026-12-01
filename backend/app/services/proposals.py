"""Approval gate. Chat can propose a change. Only this service writes a row."""

from __future__ import annotations

from app.rules.engine import validate_dataset
from app.store import (
    get_proposal,
    get_row,
    list_rows,
    record_approval,
    row_hash,
    set_proposal_status,
    update_row,
)


class ApprovalError(Exception):
    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def approve(proposal_id: str) -> dict:
    proposal = _require(proposal_id)
    if proposal["status"] != "pending" or proposal.get("mode") != "auto":
        raise ApprovalError("This proposal cannot be written. Manual review does not approve a guess, and a closed proposal is unchanged.")
    row = get_row(proposal["uid"])
    if row is None:
        raise ApprovalError("The invoice row no longer exists.", 404)
    if row_hash(row) != proposal["row_hash"]:
        raise ApprovalError("The row changed after this proposal was created. Validate it again before writing.")
    before = dict(row)
    changes = {change["field"]: change["new"] for change in proposal.get("changes") or []}
    updated = update_row(row["uid"], changes)
    validation = _validation_for(updated["uid"])
    if not validation.valid:
        update_row(row["uid"], {column: before[column] for column in changes})
        raise ApprovalError("Revalidation still failed, so the write was rolled back and the row is unchanged.")
    set_proposal_status(proposal_id, "approved")
    record_approval(proposal_id, row["uid"], row["record_id"], "approve", before, updated)
    fresh = _validation_for(updated["uid"])
    return {
        "proposal_id": proposal_id,
        "status": "approved",
        "uid": updated["uid"],
        "record_id": updated["record_id"],
        "valid": fresh.valid,
        "failed_rules": fresh.failed_rules,
        "record": updated,
    }


def reject(proposal_id: str) -> dict:
    proposal = _require(proposal_id)
    if proposal["status"] not in {"pending", "manual"}:
        raise ApprovalError("This proposal is already closed. The invoice row was left unchanged.")
    row = get_row(proposal["uid"])
    set_proposal_status(proposal_id, "rejected")
    if row is not None:
        record_approval(proposal_id, row["uid"], row["record_id"], "reject", row, None)
    return {
        "proposal_id": proposal_id,
        "status": "rejected",
        "uid": proposal.get("uid"),
        "record_id": proposal.get("record_id"),
        "unchanged": True,
    }


def _require(proposal_id: str) -> dict:
    proposal = get_proposal(proposal_id)
    if proposal is None:
        raise ApprovalError("Proposal not found.", 404)
    return proposal


def _validation_for(uid: int):
    rows = list_rows()
    validations = validate_dataset(rows)
    for row, validation in zip(rows, validations):
        if row["uid"] == uid:
            return validation
    raise ApprovalError("The invoice row no longer exists.", 404)
