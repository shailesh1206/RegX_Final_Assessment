"""HTTP API for the dataset, the dashboard, chat, and the approval gate."""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agents.runtime import handle_chat
from app.config import openai_api_key, openai_model
from app.services.analytics import analytics
from app.services.conversations import present_sessions, refresh_messages
from app.services.dataset import (
    apply_filters,
    facets,
    paginate,
    public_item,
    sort_items,
    validated_rows,
)
from app.services.proposals import ApprovalError, approve, reject
from app.store import get_proposal, get_session, list_messages, list_sessions, read_upload, replace_rows, reset_from_sample, create_session

logger = logging.getLogger("analyst.api")
router = APIRouter(prefix="/api")


class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str = Field(min_length=1, max_length=4000)
    selected_uids: list[int] = Field(default_factory=list)
    simulate_failure: bool = False


class SessionRequest(BaseModel):
    title: str = "New chat"


@router.get("/health")
def health():
    configured = bool(openai_api_key())
    return {"status": "ok", "llm_configured": configured, "model": openai_model() if configured else None}


@router.get("/records")
def records(
    status: str = "all",
    currency: str = "",
    rule: str = "",
    payment: str = "",
    q: str = "",
    sort: str = "record_id",
    direction: str = "asc",
    page: int = 1,
    page_size: int = 8,
):
    items = validated_rows()
    available = facets(items)
    filtered = apply_filters(items, {"status": status, "currency": currency, "rule": rule, "payment": payment, "q": q})
    ordered = sort_items(filtered, sort, direction)
    page_items, total = paginate(ordered, page, page_size)
    return {
        "items": [public_item(item) for item in page_items],
        "total": total,
        "page": max(page, 1),
        "page_size": min(max(page_size, 1), 100),
        "facets": available,
    }


@router.get("/records/{uid}")
def record_detail(uid: int):
    for item in validated_rows():
        if item["row"]["uid"] == uid:
            payload = public_item(item)
            payload["rules"] = [rule.to_dict() for rule in item["validation"].rules]
            payload["calculated"] = item["validation"].calculated
            return payload
    raise HTTPException(status_code=404, detail="Record not found.")


@router.get("/analytics")
def dashboard(status: str = "all", currency: str = "", rule: str = "", payment: str = "", q: str = ""):
    return analytics({"status": status, "currency": currency, "rule": rule, "payment": payment, "q": q})


@router.post("/datasets/upload")
async def upload_dataset(file: UploadFile = File(...)):
    raw = await file.read()
    if len(raw) > 2_000_000:
        raise HTTPException(status_code=413, detail="CSV is larger than 2 MB.")
    try:
        rows = read_upload(raw)
        count = replace_rows(rows)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"loaded": count}


@router.post("/datasets/reset")
def reset_dataset():
    try:
        count = reset_from_sample()
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {"loaded": count}


@router.get("/sessions")
def sessions():
    return {"sessions": present_sessions(list_sessions())}


@router.post("/sessions")
def open_session(body: SessionRequest):
    return create_session(body.title)


@router.get("/sessions/{session_id}/messages")
def messages(session_id: str):
    if get_session(session_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"messages": refresh_messages(list_messages(session_id))}


@router.post("/chat/stream")
async def chat_stream(body: ChatRequest):
    async def generate():
        try:
            async for event in handle_chat(body.message, body.session_id, body.selected_uids, body.simulate_failure):
                yield _encode(event)
        except Exception:
            logger.exception("Chat stream failed")
            yield _encode({"type": "error", "data": {"message": "The assistant failed before writing any invoice data."}})
            yield _encode({"type": "done", "data": {}})

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/proposals/{proposal_id}")
def proposal_detail(proposal_id: str):
    proposal = get_proposal(proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Proposal not found.")
    return proposal


@router.post("/proposals/{proposal_id}/approve")
def approve_proposal(proposal_id: str):
    try:
        return approve(proposal_id)
    except ApprovalError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: str):
    try:
        return reject(proposal_id)
    except ApprovalError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


def _encode(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"
