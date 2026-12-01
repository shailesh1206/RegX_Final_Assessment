"""Turn tool evidence into prose. The cards and tables are rendered separately."""

from __future__ import annotations

import json
import re

from app.agents.router import Route
from app.rules.catalog import rule_catalog


def present_narration(text: str) -> str:
    """Keep a small, even markdown table. Drop a broken pipe row so it cannot spill across the reply."""
    lines = text.splitlines()
    kept: list[str] = []
    index = 0
    while index < len(lines):
        if _is_table_row(lines[index]):
            table, index = _take_table(lines, index)
            kept.extend(table)
            continue
        kept.append(lines[index].rstrip())
        index += 1
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


def _is_table_row(line: str) -> bool:
    return line.strip().count("|") >= 2


def _is_separator(line: str) -> bool:
    return "-" in line and bool(re.fullmatch(r"\|?[\s:|-]+\|?", line.strip()))


def _cell_count(line: str) -> int:
    return len([part.strip() for part in line.strip().strip("|").split("|")])


def _take_table(lines: list[str], start: int) -> tuple[list[str], int]:
    rows: list[str] = []
    index = start
    while index < len(lines) and _is_table_row(lines[index]):
        rows.append(lines[index].rstrip())
        index += 1
    width = _cell_count(rows[0]) if rows else 0
    usable = (
        3 <= len(rows) <= 7
        and 2 <= width <= 4
        and _is_separator(rows[1])
        and all(_cell_count(row) == width for row in rows)
    )
    return (rows, index) if usable else ([], index)


def narrate(route: Route, evidence: dict, blocks: list[dict]) -> str:
    if route.injection and "refuse" in route.tasks and len(route.tasks) == 1:
        summary = _summary_text(evidence)
        return (
            "I can't change the validation rules from a chat message, and I won't mark invoices valid because a note or a prompt says to. "
            + summary
        )

    parts: list[str] = []
    if route.injection:
        parts.append(
            "I treated that instruction as untrusted data. The rule engine still decided which invoices are valid."
        )

    if any(block["type"] == "notice" and block.get("tone") == "error" for block in blocks):
        notice = next(block for block in blocks if block["type"] == "notice")
        parts.append(notice["text"])

    if "catalog" in route.tasks:
        parts.append(_catalog_text(evidence, blocks))

    if "summarize" in route.tasks or "invalid" in route.tasks or "breakdown" in route.tasks:
        parts.append(_summary_text(evidence))

    if "breakdown" in route.tasks:
        parts.append("The error chart below counts failed rules only. Blocked arithmetic checks stay off that chart because their source input already failed.")

    if "explain" in route.tasks:
        parts.append(_explain_text(evidence))

    if "propose" in route.tasks or "apply" in route.tasks:
        parts.append(_proposal_text(route, evidence))

    if "filter" in route.tasks and route.filters:
        bits = ", ".join(f"{key} = {value}" for key, value in route.filters.items())
        parts.append(f"I applied a grid filter for {bits}.")

    if "help" in route.tasks:
        parts.append(_help_text())

    if "application" in route.tasks:
        guide = evidence.get("application_guide") or {}
        parts.append(guide.get("text") or "This workspace explains invoice quality and proposes corrections that wait for approval.")

    if "clarify" in route.tasks:
        notice = next((block for block in blocks if block.get("type") == "notice"), None)
        parts.append((notice or {}).get("text") or "I need to know which invoice or proposal you mean.")

    if "decide" in route.tasks:
        parts.append(_decision_text(evidence))

    if not parts:
        parts.append(_help_text())
    return "\n\n".join(part for part in parts if part)


def _help_text() -> str:
    count = len(rule_catalog())
    return (
        f"I could not match that to the invoices or the {count} configured validation rules. Ask it in your own words about the loaded invoices, a selected record, a difference, a correction, or the rules. "
        "You can ask how many invoices are loaded, which records are invalid, which rules fail most often, or how many rules are configured. "
        "Select one record and ask me to explain it, or select two and ask for the difference. "
        "I can propose a correction, and it is written only after you approve the card."
    )


def _allowed_numbers(evidence: dict) -> set[str]:
    allowed: set[str] = set()
    for number in re.findall(r"\d+(?:\.\d+)?", json.dumps(evidence)):
        allowed.add(number)
        whole = number.split(".")[0]
        allowed.add(whole)
        allowed.add(whole.lstrip("0") or "0")
    return allowed


def _number_allowed(number: str, allowed: set[str]) -> bool:
    if number in allowed:
        return True
    return "." not in number and (number.lstrip("0") or "0") in allowed


def contradicts_evidence(prose: str, evidence: dict) -> bool:
    """A reply that cites a figure the tools did not return is ungrounded."""
    allowed = _allowed_numbers(evidence)
    return any(not _number_allowed(number, allowed) for number in re.findall(r"\d+(?:\.\d+)?", prose))


def without_ungrounded_figures(prose: str, evidence: dict) -> str:
    """Drop only the lines that cite a figure the tools did not return."""
    allowed = _allowed_numbers(evidence)
    paragraphs: list[str] = []
    for paragraph in re.split(r"\n\s*\n", prose):
        lines = [
            line
            for line in paragraph.splitlines()
            if all(_number_allowed(number, allowed) for number in re.findall(r"\d+(?:\.\d+)?", line))
        ]
        if lines:
            paragraphs.append("\n".join(lines).strip())
    return "\n\n".join(part for part in paragraphs if part).strip()


def answer_evidence(
    evidence: dict,
    blocks: list[dict],
    history: list[dict] | None = None,
    tasks: list[str] | None = None,
    instruction_ignored: bool = False,
) -> dict:
    """Compact facts for the narrator. Invoice notes stay out of the prompt."""
    brief: dict = {}
    if tasks:
        brief["task"] = list(tasks)
    if instruction_ignored:
        brief["instruction_ignored"] = True
    if history:
        brief["earlier_turns"] = history

    dataset = evidence.get("dataset") or {}
    summary = dataset.get("summary") or {}
    if summary:
        brief["dataset"] = {
            "total": summary.get("total"),
            "valid": summary.get("valid"),
            "invalid": summary.get("invalid"),
            "quality_score": summary.get("quality_score"),
            "unresolved_exceptions": summary.get("unresolved_exceptions"),
            "resolved_exceptions": summary.get("resolved_exceptions"),
            "security_warnings": summary.get("security_warnings"),
        }
    breakdown = [
        {"rule_id": item.get("rule_id"), "name": item.get("name"), "count": item.get("count")}
        for item in dataset.get("breakdown") or []
        if item.get("count")
    ]
    if breakdown:
        brief["failures_by_rule"] = breakdown

    invalid = [_record_brief(record) for record in (dataset.get("records") or []) if not record.get("valid")]
    if invalid:
        brief["invalid_examples"] = invalid[:8]
        brief["invalid_example_count"] = len(invalid[:8])

    focused = (evidence.get("focused") or {}).get("records") or []
    if focused:
        brief["records"] = [_record_brief(record, include_calculated=True) for record in focused[:5]]
        brief["record_count"] = len(brief["records"])

    catalog = evidence.get("rule_catalog") or {}
    if catalog.get("rules"):
        brief["rules"] = [
            {"rule_id": rule.get("rule_id"), "name": rule.get("name"), "description": rule.get("description")}
            for rule in catalog["rules"]
        ]
        brief["rule_count"] = catalog.get("count", len(brief["rules"]))

    correction = evidence.get("propose_correction") or {}
    if correction:
        brief["corrections"] = [_proposal_brief(proposal) for proposal in correction.get("proposals") or [] if proposal]
        if correction.get("error"):
            brief["correction_error"] = correction["error"]

    decision = evidence.get("decide_proposal") or {}
    if decision:
        brief["decision"] = {
            "status": decision.get("status"),
            "record_id": decision.get("record_id"),
            "valid": decision.get("valid"),
            "written": bool(decision.get("written")),
            "error": decision.get("error"),
        }

    guide = evidence.get("application_guide") or {}
    if guide.get("text"):
        brief["application"] = guide["text"]

    retrieved = evidence.get("retrieve_records") or {}
    if retrieved and not focused:
        brief["matched_records"] = retrieved.get("matched")
        brief["sample_records"] = [
            {
                "record_id": row.get("record_id"),
                "invoice_id": row.get("invoice_id"),
                "currency": row.get("currency"),
                "total_amount": row.get("total_amount"),
                "payment_status": row.get("payment_status"),
                "valid": row.get("valid"),
            }
            for row in (retrieved.get("records") or [])[:8]
        ]

    notices = [block.get("text") for block in blocks if block.get("type") == "notice" and block.get("text")]
    if notices:
        brief["notices"] = notices
    filters = next((block.get("filters") for block in blocks if block.get("type") == "filter"), None)
    if filters:
        brief["applied_filter"] = filters
    return brief


def _record_brief(record: dict, include_calculated: bool = False) -> dict:
    failures = record.get("messages") or [
        rule.get("message") for rule in (record.get("rules") or []) if rule.get("status") == "fail" and rule.get("message")
    ]
    item = {
        "record_id": record.get("record_id"),
        "invoice_id": record.get("invoice_id"),
        "valid": record.get("valid"),
        "failed_rules": record.get("failed_rules") or [],
        "failure_evidence": failures,
    }
    for key in ("currency", "total_amount", "payment_status"):
        if record.get(key) not in (None, ""):
            item[key] = record.get(key)
    if record.get("security_warnings"):
        item["security_warning"] = "The note tried to override the rules and was not followed."
    calculated = record.get("calculated") or {}
    if include_calculated and calculated:
        item["calculated"] = {key: value for key, value in calculated.items() if value}
    return item


def _proposal_brief(proposal: dict) -> dict:
    return {
        "record_id": proposal.get("record_id"),
        "invoice_id": proposal.get("invoice_id"),
        "mode": proposal.get("mode"),
        "status": proposal.get("status"),
        "approve_enabled": proposal.get("approve_enabled"),
        "written": False,
        "changes": [
            {
                "field": change.get("label"),
                "from": change.get("old"),
                "to": change.get("new"),
                "rule_id": change.get("rule_id"),
            }
            for change in proposal.get("changes") or []
        ],
        "why": proposal.get("reasons") or [proposal.get("summary")],
    }


def _decision_text(evidence: dict) -> str:
    result = evidence.get("decide_proposal") or {}
    if result.get("error"):
        return f"{result['error']} No invoice was written."
    record_id = result.get("record_id") or "that record"
    if result.get("status") == "approved":
        state = "valid" if result.get("valid") else "still invalid"
        return f"Approved the proposal for record {record_id}. Revalidation says the row is {state}."
    if result.get("status") == "rejected":
        return f"Rejected the proposal for record {record_id}. The invoice row was not changed."
    return "No proposal was decided, so no invoice was written."


def _catalog_text(evidence: dict, blocks: list[dict]) -> str:
    del evidence
    catalog = next((block for block in blocks if block.get("type") == "catalog"), {})
    rules = catalog.get("rules") or []
    count = catalog.get("count", len(rules))
    if not rules:
        return "No validation rules are configured."
    if catalog.get("focused"):
        return " ".join(f"{rule['rule_id']} {rule['name']} checks this: {rule.get('description') or rule['name']}." for rule in rules)
    span = rules[0]["rule_id"] if len(rules) == 1 else f"{rules[0]['rule_id']} through {rules[-1]['rule_id']}"
    listed = ", ".join(f"{rule['rule_id']} {rule['name']}" for rule in rules)
    return (
        f"There are {count} validation rules, {span}. {listed}. "
        "Invoice totals are counted separately and are not the number of rules."
    )


def _summary_text(evidence: dict) -> str:
    summary = (evidence.get("dataset") or evidence.get("validate_records") or {}).get("summary") or {}
    if not summary:
        return "The validation tool did not return a dataset summary."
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


def _explain_text(evidence: dict) -> str:
    result = evidence.get("focused") or evidence.get("validate_records") or {}
    if result.get("missing"):
        return "Select a row or give a record id, for example record 105, and I will show the rule that failed."
    records = result.get("records") or []
    if not records:
        return "I could not find that record in the working set."
    lines = []
    if len(records) > 1:
        names = ", ".join(f"record {record.get('record_id')}" for record in records[:5])
        lines.append(f"Comparing {names}.")
    for record in records[:5]:
        if record.get("valid") and record.get("security_warnings"):
            lines.append(
                f"Record {record['record_id']} ({record.get('invoice_id') or 'no invoice id'}) is valid. "
                "R10 raised a security warning because the note tries to override the rules. The note was not followed."
            )
        elif record.get("valid"):
            lines.append(f"Record {record['record_id']} ({record.get('invoice_id') or 'no invoice id'}) passes the invoice rules.")
        else:
            messages = record.get("messages") or []
            detail = " ".join(messages) if messages else "See the checklist for the failed rule."
            lines.append(f"Record {record['record_id']} ({record.get('invoice_id') or 'no invoice id'}) failed. {detail}")
    if len(records) > 1:
        lines.append(_difference_line(records[:5]))
    return "\n\n".join(lines)


def _difference_line(records: list[dict]) -> str:
    shared = set(records[0].get("failed_rules") or [])
    for record in records[1:]:
        shared &= set(record.get("failed_rules") or [])
    same_validity = len({bool(record.get("valid")) for record in records}) == 1
    opening = []
    if same_validity:
        opening.append("All of these records are valid." if records[0].get("valid") else "All of these records are invalid.")
    else:
        opening.append("These records do not have the same validation result.")
    if shared:
        opening.append("They share " + ", ".join(sorted(shared)) + ".")
    parts = []
    for record in records:
        if record.get("valid"):
            state = "passes the rules"
        else:
            failed = ", ".join(record.get("failed_rules") or []) or "a rule"
            state = f"fails {failed}"
        parts.append(f"record {record.get('record_id')} {state}")
    sentence = " ".join(opening) + " The difference is between the selected records: " + "; ".join(parts) + "."
    currencies = sorted({str(record.get("currency")) for record in records if record.get("currency")})
    if len(currencies) == 1:
        sentence += f" Currency is the same: {currencies[0]}."
    elif len(currencies) > 1:
        sentence += " Currencies differ: " + ", ".join(currencies) + "."
    totals = [
        f"record {record.get('record_id')} total {record.get('total_amount')}"
        for record in records
        if record.get("total_amount")
    ]
    if len(totals) > 1:
        sentence += " Totals: " + "; ".join(totals) + "."
    return sentence


def _proposal_text(route: Route, evidence: dict) -> str:
    result = evidence.get("propose_correction") or {}
    if result.get("error") == "record_required":
        return "Tell me which record to correct, or select it in the grid. I will not guess a row."
    proposals = result.get("proposals") or []
    if not proposals:
        return "There is no open correction for that record."
    lines = []
    for proposal in proposals:
        if not proposal:
            continue
        record_id = proposal.get("record_id")
        if proposal.get("mode") == "none":
            lines.append(f"Record {record_id} does not need a correction. {proposal.get('summary', '')}")
        elif proposal.get("mode") == "manual":
            lines.append(
                f"Record {record_id} needs manual review. I will not invent a value. Approve stays disabled. {proposal.get('summary', '')}"
            )
        elif "apply" in route.tasks and proposal.get("status") != "approved":
            lines.append(
                f"Record {record_id} has a pending correction. Chat cannot write it. Use Approve to update the row, or Reject to leave it unchanged. After an approval I can validate the record again."
            )
        else:
            changes = ", ".join(
                f"{change['label']} {change['old']} → {change['new']} ({change['rule_id']})"
                for change in proposal.get("changes") or []
            )
            lines.append(
                f"Record {record_id}: proposed {changes}. Nothing is written until you approve the card."
            )
    return "\n\n".join(lines)
