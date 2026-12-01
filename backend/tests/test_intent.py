"""Natural questions, follow-ups, and grounded replies."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.agents.intent import fallback_intent, plan_tools, resolve_targets, validate_model_intent
from app.agents.narrate import contradicts_evidence
from app.agents.router import classify


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DB", str(tmp_path / "analyst.db"))
    monkeypatch.setenv("OPENAI_API_KEY", "")
    from app.main import app

    with TestClient(app) as test_client:
        loaded = test_client.post("/api/datasets/reset")
        assert loaded.status_code == 200
        yield test_client


def _events(body: str) -> list[dict]:
    events = []
    for chunk in body.split("\n\n"):
        for line in chunk.splitlines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def _chat(client: TestClient, message: str, session_id: str | None = None) -> list[dict]:
    response = client.post("/api/chat/stream", json={"message": message, "session_id": session_id, "selected_uids": []})
    assert response.status_code == 200, response.text
    return _events(response.text)


def _text(events: list[dict]) -> str:
    return "".join(event["data"].get("text", "") for event in events if event["type"] == "token")


def test_paraphrases_use_the_fallback_without_a_model():
    overview = fallback_intent("How is my data looking?")
    assert overview.objective == "overview"
    assert overview.tools == ["dataset_metrics"]

    problems = fallback_intent("Show me the problematic invoices.")
    assert problems.tasks == ["invalid"]
    assert "validate_records" in problems.tools

    score = fallback_intent("What is affecting my quality score?")
    assert score.objective == "failures"
    assert score.tools == ["dataset_metrics"]

    guide = fallback_intent("Explain how this application works.")
    assert guide.objective == "application"
    assert guide.tools == ["application_guide"]
    assert "validate_records" not in plan_tools(guide)

    rule = fallback_intent("What does R08 check?")
    assert rule.objective == "rules"
    assert rule.focus_rules == ["R08"]
    assert [name for name, _ in plan_tools(rule)] == ["rule_catalog"]


def test_previous_records_and_the_second_proposal_resolve_from_context():
    follow = fallback_intent("Why are these failing?")
    resolved = resolve_targets(follow, "Why are these failing?", [], {"result_uids": [4, 9], "result_record_ids": ["105", "110"]})
    assert resolved.uids == [4, 9]

    decision = fallback_intent("Reject the second proposal.")
    resolved_decision = resolve_targets(decision, "Reject the second proposal.", [], {"proposal_ids": ["one", "two"]})
    assert resolved_decision.proposal_id == "two"
    assert resolved_decision.proposal_action == "reject"
    assert resolved_decision.tools == ["decide_proposal"]

    missing = resolve_targets(decision, "Reject the second proposal.", [], {"proposal_ids": ["one"]})
    assert missing.needs_clarification is True
    assert missing.tools == []


def test_model_intent_rejects_unknown_tools_and_keeps_a_named_rule():
    assert validate_model_intent({"objective": "overview", "tools": ["drop_table"]}) is None
    parsed = validate_model_intent({"objective": "rules", "focus_rules": ["R08", "NOPE"], "tools": ["validate_records"]})
    assert parsed is not None
    assert parsed.focus_rules == ["R08"]
    assert parsed.tools == ["rule_catalog"]


def test_narration_that_invents_a_total_is_rejected():
    assert contradicts_evidence("There are 100 invoices.", {"summary": {"total": 2}}) is True
    assert contradicts_evidence("There are 2 invoices.", {"summary": {"total": 2}}) is False


def test_follow_up_stays_inside_one_session(client: TestClient):
    first = _chat(client, "Which records violate the validation rules?")
    session_a = next(event["data"]["session_id"] for event in first if event["type"] == "session")
    follow = _chat(client, "Why are these failing?", session_a)
    assert "105" in _text(follow)

    other = _chat(client, "Why are these failing?")
    session_b = next(event["data"]["session_id"] for event in other if event["type"] == "session")
    assert session_b != session_a
    assert "Select" in _text(other)


def test_reject_in_chat_uses_the_approval_service_and_does_not_change_the_row(client: TestClient):
    opened = _chat(client, "Suggest a fix for record 105.")
    session_id = next(event["data"]["session_id"] for event in opened if event["type"] == "session")
    proposal = next(
        event["data"]["proposal"]
        for event in opened
        if event["type"] == "structured" and event["data"].get("type") == "correction"
    )
    assert client.get("/api/records", params={"page_size": 100, "q": "105"}).status_code == 200

    _chat(client, "Reject it.", session_id)
    saved = client.get(f"/api/proposals/{proposal['id']}")
    assert saved.status_code == 200
    assert saved.json()["status"] == "rejected"
    rows = client.get("/api/records", params={"page_size": 100}).json()["items"]
    record = next(item for item in rows if item["record_id"] == "105")
    assert record["total_amount"] == "1.00"


def test_rule_question_names_only_that_rule(client: TestClient):
    events = _chat(client, "What does R08 check?")
    text = _text(events)
    assert "R08" in text
    assert "calculated subtotal plus the calculated tax" in text
    assert "R01" not in text
    tools = [event["data"].get("tool") for event in events if event["type"] == "tool_start"]
    assert tools == ["rule_catalog"]


def test_keyword_router_still_classifies_the_sample_questions():
    summary = classify("Summarize this dataset and show invalid records.")
    assert "summarize" in summary.tasks
    assert "invalid" in summary.tasks
