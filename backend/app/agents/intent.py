"""Validated chat intent. The model may only choose from this schema."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.agents.router import Route, classify
from app.rules.catalog import rule_ids

OBJECTIVES = {
    "overview",
    "records",
    "rules",
    "failures",
    "compare",
    "correct",
    "decide",
    "application",
    "out_of_scope",
    "clarify",
}
TOOL_NAMES = {
    "retrieve_records",
    "validate_records",
    "propose_correction",
    "dataset_metrics",
    "rule_catalog",
    "application_guide",
    "decide_proposal",
}
_OBJECTIVE_TOOLS = {
    "overview": ["dataset_metrics"],
    "records": ["validate_records"],
    "rules": ["rule_catalog"],
    "failures": ["dataset_metrics"],
    "compare": ["validate_records"],
    "correct": ["validate_records", "propose_correction"],
    "decide": ["decide_proposal"],
    "application": ["application_guide"],
    "out_of_scope": [],
    "clarify": [],
}
_OBJECTIVE_TASKS = {
    "overview": ["summarize"],
    "records": ["invalid"],
    "rules": ["catalog"],
    "failures": ["breakdown"],
    "compare": ["explain"],
    "correct": ["propose"],
    "decide": ["decide"],
    "application": ["application"],
    "out_of_scope": ["help"],
    "clarify": ["clarify"],
}
_ORDINALS = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "1st": 1,
    "2nd": 2,
    "3rd": 3,
    "4th": 4,
    "5th": 5,
}
_THESE_RE = re.compile(r"\b(these|those|them)\b", re.IGNORECASE)
_CURRENCIES = {"INR", "USD", "EUR"}
_PAYMENTS = {"PAID", "UNPAID", "PARTIAL"}


@dataclass
class Intent:
    objective: str
    tools: list[str]
    tasks: list[str]
    record_ids: list[str] = field(default_factory=list)
    invoice_ids: list[str] = field(default_factory=list)
    uids: list[int] = field(default_factory=list)
    use_previous: bool = False
    use_selection: bool = False
    ordinal: int | None = None
    proposal_id: str | None = None
    proposal_action: str | None = None
    filters: dict = field(default_factory=dict)
    focus_rules: list[str] = field(default_factory=list)
    needs_clarification: bool = False
    clarification: str = ""
    agent: str = "analyst"
    injection: bool = False
    override_tasks: bool = False
    source: str = "fallback"


def fallback_intent(
    message: str,
    selected_uids: list[int] | None = None,
    last_uids: list[int] | None = None,
    last_record_ids: list[str] | None = None,
    last_proposal_status: str | None = None,
) -> Intent:
    route = classify(
        message,
        selected_uids=selected_uids,
        last_uids=last_uids,
        last_record_ids=last_record_ids,
        last_proposal_status=last_proposal_status,
    )
    if _is_application(message) and not route.injection:
        return _built("application", "")
    if re.search(r"\baffect\w*\b", message.lower()) and re.search(r"\b(quality|score|fail)\b", message.lower()) and not route.injection:
        return _built("failures", "")
    if route.tasks == ["help"] and not route.injection:
        upgraded = _upgrade_help(message)
        if upgraded is not None:
            return upgraded
    intent = intent_from_route(route, message)
    intent.source = "fallback"
    return intent


def intent_from_route(route: Route, message: str = "") -> Intent:
    tasks = list(route.tasks)
    if "catalog" in tasks:
        objective = "rules"
        tools = ["rule_catalog"]
    elif "propose" in tasks or "apply" in tasks:
        objective = "correct"
        tools = ["validate_records", "propose_correction"]
    elif "explain" in tasks:
        count = len(route.uids) + len(route.record_ids) + len(route.invoice_ids)
        objective = "compare" if count > 1 else "records"
        tools = ["validate_records"]
        if count <= 1 and "explain" in tasks:
            tasks = ["explain"]
    elif "filter" in tasks:
        objective = "records"
        tools = ["retrieve_records"]
    elif "breakdown" in tasks:
        objective = "failures"
        tools = ["dataset_metrics"]
    elif "invalid" in tasks or "refuse" in tasks or "summarize" in tasks:
        if "invalid" in tasks or "refuse" in tasks:
            objective = "records" if "invalid" in tasks else "out_of_scope"
            tools = ["validate_records"]
        else:
            objective = "overview"
            tools = ["dataset_metrics"]
    else:
        objective = "out_of_scope"
        tools = []
    return Intent(
        objective=objective,
        tools=tools,
        tasks=tasks,
        record_ids=list(route.record_ids),
        invoice_ids=list(route.invoice_ids),
        uids=list(route.uids),
        use_previous=bool(_THESE_RE.search(message)),
        use_selection=bool(route.uids),
        filters=dict(route.filters),
        focus_rules=list(route.focus_rules),
        agent=route.agent,
        injection=route.injection,
        override_tasks=False,
        source="fallback",
    )


def validate_model_intent(raw: dict | None) -> Intent | None:
    if not isinstance(raw, dict):
        return None
    objective = raw.get("objective")
    if objective not in OBJECTIVES:
        return None
    requested = raw.get("tools") or []
    if not isinstance(requested, list):
        return None
    allowed = set(_OBJECTIVE_TOOLS[objective])
    tools: list[str] = []
    for name in requested:
        if name not in TOOL_NAMES:
            return None
        if name in allowed and name not in tools:
            tools.append(name)
    if not tools:
        tools = list(_OBJECTIVE_TOOLS[objective])
    targets = raw.get("targets") if isinstance(raw.get("targets"), dict) else {}
    record_ids = [str(value) for value in targets.get("record_ids") or [] if str(value).isdigit()]
    invoice_ids = [str(value).upper() for value in targets.get("invoice_ids") or [] if str(value).upper().startswith("INV-")]
    ordinal = targets.get("ordinal")
    if isinstance(ordinal, int) and 1 <= ordinal <= 20:
        parsed_ordinal: int | None = ordinal
    else:
        parsed_ordinal = None
    known = set(rule_ids())
    focus = [rule_id for rule_id in raw.get("focus_rules") or [] if rule_id in known]
    if objective == "rules" and focus:
        tools = ["rule_catalog"]
    filters = _clean_filters(raw.get("filters") if isinstance(raw.get("filters"), dict) else {})
    action = raw.get("proposal_action")
    if action not in {"approve", "reject"}:
        action = None
    if objective == "decide" and action is None:
        action = "reject"
    agent = "correction" if objective in {"correct", "decide"} else "analyst"
    tasks = ["explain"] if objective == "records" and (record_ids or invoice_ids or targets.get("selected") or targets.get("previous")) else list(_OBJECTIVE_TASKS[objective])
    if objective == "records" and "invalid" not in tasks and "explain" not in tasks:
        tasks = ["invalid"]
    return Intent(
        objective=objective,
        tools=tools,
        tasks=tasks,
        record_ids=record_ids,
        invoice_ids=invoice_ids,
        use_previous=bool(targets.get("previous")),
        use_selection=bool(targets.get("selected")),
        ordinal=parsed_ordinal,
        proposal_action=action,
        filters=filters,
        focus_rules=focus,
        needs_clarification=bool(raw.get("needs_clarification")),
        clarification=str(raw.get("clarification") or ""),
        agent=agent,
        override_tasks=True,
        source="model",
    )


def resolve_targets(
    intent: Intent,
    message: str,
    selected_uids: list[int] | None,
    context: dict | None,
) -> Intent:
    state = context or {}
    if intent.ordinal is None:
        intent.ordinal = _ordinal(message)
    if _THESE_RE.search(message):
        intent.use_previous = True
    previous_uids = [int(uid) for uid in state.get("result_uids") or []]
    previous_records = [str(record_id) for record_id in state.get("result_record_ids") or []]
    proposal_ids = [str(value) for value in state.get("proposal_ids") or []]

    if intent.objective == "decide":
        chosen = _pick(proposal_ids, intent.ordinal)
        if chosen is None and len(proposal_ids) == 1 and intent.ordinal is None:
            chosen = proposal_ids[0]
        if chosen is None:
            intent.needs_clarification = True
            intent.clarification = "Say which proposal to approve or reject, for example the first or the second."
            intent.tools = []
            intent.tasks = ["clarify"]
            intent.override_tasks = True
        else:
            intent.proposal_id = chosen
        return intent

    if intent.use_previous and previous_uids and not intent.record_ids and not intent.invoice_ids:
        intent.uids = previous_uids[:8]
        intent.record_ids = previous_records[:8]
    elif intent.ordinal and previous_uids and not intent.record_ids and not intent.invoice_ids:
        chosen_uid = _pick(previous_uids, intent.ordinal)
        if chosen_uid is not None:
            intent.uids = [int(chosen_uid)]
    elif (intent.use_selection or selected_uids) and selected_uids and not intent.uids and not intent.record_ids and not intent.invoice_ids:
        if intent.use_selection or intent.objective in {"compare", "correct", "records"}:
            intent.uids = [int(uid) for uid in selected_uids]

    needs_rows = intent.objective in {"compare", "correct"} or ("explain" in intent.tasks and intent.objective == "records")
    if needs_rows and not intent.uids and not intent.record_ids and not intent.invoice_ids:
        intent.needs_clarification = True
        intent.clarification = "Select the invoices in the grid, or name a record id."
        intent.tools = []
        intent.tasks = ["clarify"]
        intent.override_tasks = True
    if "explain" in intent.tasks and intent.uids and intent.objective == "records":
        intent.tools = ["validate_records"]
    return intent


def apply_to_route(route: Route, intent: Intent) -> Route:
    if intent.override_tasks:
        route.tasks = list(intent.tasks)
    route.uids = list(intent.uids)
    route.record_ids = list(intent.record_ids)
    route.invoice_ids = list(intent.invoice_ids)
    route.focus_rules = list(intent.focus_rules)
    route.filters = {**route.filters, **{key: value for key, value in intent.filters.items() if value}}
    route.agent = intent.agent
    route.injection = route.injection or intent.injection
    return route


def plan_tools(intent: Intent) -> list[tuple[str, dict]]:
    if intent.needs_clarification:
        return []
    steps: list[tuple[str, dict]] = []
    for name in intent.tools:
        if name in TOOL_NAMES:
            steps.append((name, _arguments(name, intent)))
    return steps


def precise_route(route: Route) -> bool:
    if route.injection or route.focus_rules:
        return True
    if route.record_ids and any(task in route.tasks for task in ("explain", "propose", "apply")):
        return True
    if any(task in route.tasks for task in ("propose", "apply", "catalog", "invalid", "breakdown", "summarize", "filter")):
        return True
    return False


def _arguments(name: str, intent: Intent) -> dict:
    target = {
        "record_ids": intent.record_ids,
        "uids": intent.uids,
        "invoice_ids": intent.invoice_ids,
    }
    if name == "retrieve_records":
        status = intent.filters.get("status")
        if not status and "invalid" in intent.tasks and not any(target.values()):
            status = "invalid"
        return {
            **target,
            "currency": intent.filters.get("currency"),
            "status": status,
            "rule": intent.filters.get("rule"),
            "limit": 8,
        }
    if name == "validate_records":
        if not any(target.values()):
            return {}
        return {key: value for key, value in target.items() if value}
    if name == "propose_correction":
        return {key: value for key, value in target.items() if value}
    if name == "dataset_metrics":
        return {
            "currency": intent.filters.get("currency"),
            "status": intent.filters.get("status"),
            "rule": intent.filters.get("rule"),
            "payment": intent.filters.get("payment"),
        }
    if name == "rule_catalog":
        return {"rule_ids": intent.focus_rules}
    if name == "decide_proposal":
        return {"proposal_id": intent.proposal_id, "action": intent.proposal_action or "reject"}
    return {}


def _is_application(message: str) -> bool:
    lower = message.lower()
    return bool(re.search(r"\b(this application|this app|this workspace|approval means|how validation|how correction|how this works)\b", lower))


def _upgrade_help(message: str) -> Intent | None:
    lower = message.lower()
    if _is_application(message):
        return _built("application", "")
    if re.search(r"\b(approve|reject)\b", lower):
        action = "approve" if re.search(r"\bapprove\b", lower) else "reject"
        intent = _built("decide", "")
        intent.proposal_action = action
        intent.ordinal = _ordinal(message)
        return intent
    if re.search(r"\b(problematic|unresolved|major problems|any problems)\b", lower):
        return _built("records", "")
    if re.search(r"\baffect\w*\b", lower) and re.search(r"\b(quality|score|fail)\b", lower):
        return _built("failures", "")
    if re.search(r"\b(data looking|everything okay|everything ok|how is my data|quality score)\b", lower):
        return _built("overview", "")
    if re.search(r"\b(correct|fix)\b", lower) and re.search(r"\b(these|them|those|issues|problems)\b", lower):
        intent = _built("correct", "")
        intent.use_previous = True
        return intent
    return None


def _built(objective: str, clarification: str) -> Intent:
    return Intent(
        objective=objective,
        tools=list(_OBJECTIVE_TOOLS[objective]),
        tasks=list(_OBJECTIVE_TASKS[objective]),
        clarification=clarification,
        agent="correction" if objective in {"correct", "decide"} else "analyst",
        override_tasks=True,
        source="fallback",
    )


def _ordinal(message: str) -> int | None:
    lower = message.lower()
    for word, number in _ORDINALS.items():
        if re.search(rf"\b{re.escape(word)}\b", lower):
            return number
    return None


def _pick(values: list, ordinal: int | None):
    if not values or ordinal is None or ordinal < 1 or ordinal > len(values):
        return None
    return values[ordinal - 1]


def _clean_filters(raw: dict) -> dict:
    filters: dict = {}
    currency = str(raw.get("currency") or "").upper()
    if currency in _CURRENCIES:
        filters["currency"] = currency
    status = str(raw.get("status") or "").lower()
    if status in {"valid", "invalid", "warning"}:
        filters["status"] = status
    payment = str(raw.get("payment") or "").upper()
    if payment in _PAYMENTS:
        filters["payment"] = payment
    rule = str(raw.get("rule") or "").upper()
    if rule in set(rule_ids()):
        filters["rule"] = rule
    return filters
