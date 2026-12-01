"""Route a message to a specialist, run its tools, and stream the answer.

Specialists may retrieve, validate, and propose. Neither specialist can write.
"""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator

from app.agents.intent import apply_to_route, fallback_intent, plan_tools, precise_route, resolve_targets
from app.agents.llm import stream_narration, understand_intent
from app.agents.narrate import answer_evidence, narrate, present_narration, without_ungrounded_figures
from app.agents.router import Route, classify
from app.agents.tools import TOOLS
from app.config import openai_api_key
from app.rules.catalog import rule_catalog
from app.store import add_message, create_session, get_proposal, get_session, list_messages, update_session

logger = logging.getLogger("analyst.agent")

FAILURE_TEXT = (
    "The validation tool failed before it could read the dataset. "
    "This was a simulated failure, so no invoice was changed. "
    "Turn the simulation off and ask the question again."
)


async def handle_chat(
    message: str,
    session_id: str | None,
    selected_uids: list[int] | None = None,
    simulate_failure: bool = False,
) -> AsyncIterator[dict]:
    session = get_session(session_id) if session_id else None
    if session is None:
        session = create_session()
    if session["title"] in {"", "New chat"}:
        update_session(session["id"], title=_title(message))
        session = get_session(session["id"])

    add_message(session["id"], "user", message)
    last_status = None
    if session.get("last_proposal_id"):
        prior = get_proposal(session["last_proposal_id"])
        last_status = prior["status"] if prior else None
    context = session.get("context") or {}
    history = _recent_turns(session["id"])
    route = classify(
        message,
        selected_uids=selected_uids or [],
        last_uids=session.get("last_uids") or [],
        last_record_ids=session.get("last_record_ids") or [],
        last_proposal_status=last_status,
    )
    local = fallback_intent(
        message,
        selected_uids=selected_uids or [],
        last_uids=session.get("last_uids") or [],
        last_record_ids=session.get("last_record_ids") or [],
        last_proposal_status=last_status,
    )
    model_status = "unused"
    intent = local
    if openai_api_key() and not route.injection and not precise_route(route) and local.objective == "out_of_scope":
        model_status = "failed"
        try:
            raw = await understand_intent(
                message,
                len(selected_uids or []),
                len(context.get("proposal_ids") or []),
                earlier=_history_text(history),
            )
        except Exception:
            logger.exception("Intent classification failed")
            raw = None
        interpreted = None
        if raw:
            from app.agents.intent import validate_model_intent

            interpreted = validate_model_intent(raw)
        if interpreted is not None:
            intent = interpreted
            model_status = "used"
    elif not openai_api_key():
        model_status = "unavailable"
    intent = resolve_targets(intent, message, selected_uids or [], context)
    route = apply_to_route(route, intent)
    yield {"type": "session", "data": {"session_id": session["id"], "title": session["title"]}}
    yield {"type": "intent", "data": {"agent": route.agent, "tasks": route.tasks, "objective": intent.objective}}

    if simulate_failure:
        async for event in _simulated_failure(session["id"], route):
            yield event
        return

    evidence: dict = {}
    failed = False
    for name, args in plan_tools(intent):
        yield {"type": "tool_start", "data": {"tool": name}}
        try:
            if name == "propose_correction":
                args = {**args, "session_id": session["id"]}
            result = TOOLS[name](**args)
        except Exception:
            logger.exception("Tool %s failed", name)
            failed = True
            yield {
                "type": "tool_error",
                "data": {"tool": name, "message": "The tool failed. No invoice data was changed."},
            }
            break
        _store_evidence(evidence, name, args, result)
        yield {"type": "tool_result", "data": {"tool": name, "preview": _preview(name, result)}}

    blocks = _blocks(route, evidence, failed, intent.clarification)
    prose = ""
    brief = answer_evidence(evidence, blocks, history, route.tasks, instruction_ignored=route.injection)
    if not failed and openai_api_key():
        try:
            async for delta in stream_narration(message, brief):
                prose += delta
        except Exception:
            logger.exception("Narration failed")
            prose = ""
            model_status = "failed"
        grounded = {"brief": brief, **evidence}
        filtered = without_ungrounded_figures(prose, grounded)
        if filtered != prose.strip():
            logger.info("Removed reply lines that cited a figure the tools did not return")
        prose = present_narration(filtered)
        if not prose or _ignores_supplied_records(prose, evidence) or _claims_unwritten_change(prose, evidence):
            logger.info("Narration discarded; the grounded reply is used instead")
            prose = ""
            if model_status == "used":
                model_status = "failed"
    if not prose:
        prose = FAILURE_TEXT if failed else narrate(route, evidence, blocks)
    if model_status in {"unavailable", "failed"} and "language model was not used" not in prose:
        prose = prose.rstrip() + " The language model was not used for this reply."
    for piece in _chunks(prose):
        yield {"type": "token", "data": {"text": piece}}

    for block in blocks:
        yield {"type": "structured", "data": block}

    add_message(session["id"], "assistant", prose, {"blocks": blocks, "agent": route.agent, "tasks": route.tasks})
    _remember(session["id"], route, evidence, intent.objective, context)
    yield {"type": "done", "data": {"session_id": session["id"]}}


def _recent_turns(session_id: str) -> list[dict]:
    rows = list_messages(session_id)
    turns = []
    for row in rows[:-1]:
        text = " ".join((row.get("content") or "").split())
        if not text:
            continue
        if len(text) > 360:
            text = text[:360] + "..."
        turns.append({"role": row["role"], "text": text})
    return turns[-6:]


def _history_text(turns: list[dict]) -> str:
    if not turns:
        return ""
    return "\n".join(f"{turn['role']}: {turn['text']}" for turn in turns)


def _claims_unwritten_change(text: str, evidence: dict) -> bool:
    decision = evidence.get("decide_proposal") or {}
    if decision.get("written"):
        return False
    lower = text.lower()
    if re.search(r"\b(i updated|i changed|i approved|i wrote)\b", lower):
        return True
    return bool(re.search(r"\b(was updated|was changed|was written)\b", lower)) and not bool(
        re.search(r"\b(not|until|wasn't|was not)\b", lower)
    )


def _ignores_supplied_records(text: str, evidence: dict) -> bool:
    records = (evidence.get("focused") or {}).get("records") or []
    if not records:
        return False
    lower = text.lower()
    return any(
        phrase in lower
        for phrase in ("none were supplied", "no records were supplied", "cannot compare records", "can't compare records")
    )


def _store_evidence(evidence: dict, name: str, args: dict, result: dict) -> None:
    evidence[name] = result
    if name == "validate_records":
        if args:
            evidence["focused"] = result
        else:
            evidence["dataset"] = result
    elif name == "dataset_metrics":
        evidence["dataset"] = {
            "summary": result.get("summary") or {},
            "breakdown": (result.get("charts") or {}).get("errors_by_rule") or [],
            "records": [],
        }


def _blocks(route: Route, evidence: dict, failed: bool, clarification: str = "") -> list[dict]:
    if failed:
        return [{"type": "notice", "tone": "error", "text": FAILURE_TEXT}]
    blocks: list[dict] = []
    dataset = evidence.get("dataset") or {}
    focused = evidence.get("focused") or {}
    if dataset and any(task in route.tasks for task in ("summarize", "invalid", "breakdown", "refuse")):
        blocks.append({"type": "summary", **dataset.get("summary", {})})
    if dataset and ("invalid" in route.tasks or "refuse" in route.tasks):
        rows = []
        for record in dataset.get("records") or []:
            if record.get("valid"):
                continue
            rows.append(
                {
                    "uid": record.get("uid"),
                    "record_id": record.get("record_id"),
                    "invoice_id": record.get("invoice_id"),
                    "rules": record.get("failed_rules") or [],
                    "detail": " ".join(record.get("messages") or []),
                }
            )
        blocks.append({"type": "error_table", "rows": rows})
    if "catalog" in route.tasks:
        payload = evidence.get("rule_catalog") or {}
        rules = payload.get("rules") or rule_catalog()
        focused_rule = bool(payload.get("focused") or route.focus_rules)
        if route.focus_rules and not payload:
            rules = [rule for rule in rules if rule["rule_id"] in route.focus_rules]
        blocks.append(
            {
                "type": "catalog",
                "count": len(rules),
                "focused": focused_rule,
                "note": (
                    "This is the configured check for the rule you asked about."
                    if focused_rule
                    else "This count is the number of configured validation rules. It is not the number of invoices."
                ),
                "rules": rules,
            }
        )
    if dataset and "breakdown" in route.tasks:
        blocks.append({"type": "breakdown", "items": dataset.get("breakdown") or []})
    if any(task in route.tasks for task in ("explain", "propose", "apply")):
        if focused.get("records"):
            for record in focused["records"][:5]:
                blocks.append(
                    {
                        "type": "checklist",
                        "uid": record.get("uid"),
                        "record_id": record.get("record_id"),
                        "invoice_id": record.get("invoice_id"),
                        "valid": record.get("valid"),
                        "warnings": record.get("security_warnings") or [],
                        "items": record.get("rules") or [],
                    }
                )
        elif not (route.record_ids or route.uids or route.invoice_ids):
            blocks.append(
                {
                    "type": "notice",
                    "tone": "info",
                    "text": clarification or "Select a record or include its id to see the rule checklist.",
                }
            )
    if "clarify" in route.tasks:
        blocks.append({"type": "notice", "tone": "info", "text": clarification or "I need to know which invoice or proposal you mean."})
    if route.filters and "filter" in route.tasks:
        blocks.append({"type": "filter", "filters": route.filters})
    for proposal in (evidence.get("propose_correction") or {}).get("proposals") or []:
        if not proposal or proposal.get("mode") == "none":
            if proposal and proposal.get("security_warnings"):
                blocks.append({"type": "notice", "tone": "warning", "text": proposal.get("summary") or ""})
            continue
        blocks.append({"type": "correction", "proposal": proposal})
    if route.injection and "refuse" in route.tasks:
        blocks.insert(
            0,
            {
                "type": "notice",
                "tone": "warning",
                "text": "The message asked to override the rules. That instruction was ignored.",
            },
        )
    return blocks


def _remember(session_id: str, route: Route, evidence: dict, objective: str = "", context: dict | None = None) -> None:
    focused = (evidence.get("focused") or {}).get("records") or []
    listed = (evidence.get("dataset") or {}).get("records") or []
    source = focused or listed
    proposals = (evidence.get("propose_correction") or {}).get("proposals") or []
    uids = [record["uid"] for record in source if record.get("uid") is not None]
    record_ids = [record["record_id"] for record in source if record.get("record_id")]
    proposal_ids = [proposal.get("id") for proposal in proposals if proposal and proposal.get("id")]
    state = dict(context or {})
    if uids:
        state["result_uids"] = uids
        state["result_record_ids"] = record_ids
    if proposal_ids:
        state["proposal_ids"] = proposal_ids
    if route.filters:
        state["filters"] = route.filters
    if objective:
        state["objective"] = objective
    fields = {"context": state}
    if uids:
        fields["last_uids"] = uids
        fields["last_record_ids"] = record_ids
    elif route.uids or route.record_ids:
        fields["last_uids"] = route.uids
        fields["last_record_ids"] = route.record_ids
    if proposal_ids:
        fields["last_proposal_id"] = proposal_ids[-1]
    update_session(session_id, **fields)


def _preview(name: str, result: dict) -> dict:
    if name == "validate_records":
        summary = result.get("summary") or {}
        return {"valid": summary.get("valid"), "invalid": summary.get("invalid"), "matched": result.get("matched")}
    if name == "retrieve_records":
        return {"matched": result.get("matched")}
    if name == "propose_correction":
        proposals = result.get("proposals") or []
        return {"count": len(proposals), "modes": [proposal.get("mode") for proposal in proposals if proposal]}
    if name == "dataset_metrics":
        summary = result.get("summary") or {}
        return {"total": summary.get("total"), "quality_score": summary.get("quality_score")}
    if name == "rule_catalog":
        return {"count": result.get("count"), "focused": result.get("focused")}
    if name == "decide_proposal":
        return {"status": result.get("status"), "written": result.get("written"), "error": result.get("error")}
    if name == "application_guide":
        return {"matched": 1}
    return {}


def _chunks(text: str, size: int = 24):
    for index in range(0, len(text), size):
        yield text[index : index + size]


def _title(message: str) -> str:
    compact = " ".join(message.split())
    return compact[:64] or "New chat"


async def _simulated_failure(session_id: str, route: Route) -> AsyncIterator[dict]:
    yield {"type": "tool_start", "data": {"tool": "validate_records"}}
    yield {
        "type": "tool_error",
        "data": {"tool": "validate_records", "message": "Simulated upstream failure. No records were read or changed."},
    }
    blocks = [{"type": "notice", "tone": "error", "text": FAILURE_TEXT}]
    for piece in _chunks(FAILURE_TEXT):
        yield {"type": "token", "data": {"text": piece}}
    for block in blocks:
        yield {"type": "structured", "data": block}
    add_message(session_id, "assistant", FAILURE_TEXT, {"blocks": blocks, "agent": route.agent, "tasks": route.tasks})
    yield {"type": "done", "data": {"session_id": session_id}}
