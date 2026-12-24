"""Chat stylist and order import.

router         mounted at /api/assistant (signed-in user)
public_router  mounted at /api/public/assistant (no login: the inbound order-email webhook)
"""
import json
import logging
import queue
import threading
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import entitlements
from app.assistant import chat, importer
from app.database import SessionLocal, get_db
from app.deps import get_current_db_user, require_feature
from app.models import ChatConversation, ChatMessage, ImportBatch, ImportCandidate, User
from app.outfit_rules import MAX_CATEGORY
from app.ratelimit import client_ip, enforce

logger = logging.getLogger(__name__)

router = APIRouter()
public_router = APIRouter()

chat_router = APIRouter(dependencies=[Depends(require_feature("chat_stylist"))])
import_router = APIRouter(dependencies=[Depends(require_feature("order_import"))])
public_import_router = APIRouter(dependencies=[Depends(require_feature("order_import"))])

CONVERSATION_LIST_LIMIT = 50
IMPORT_LIST_LIMIT = 20
INBOUND_PER_MINUTE = 20


# --- Schemas ----------------------------------------------------------------

class WeatherIn(BaseModel):
    temperature: float | None = None
    condition: Literal["clear", "cloudy", "rain", "snow"] | None = None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=chat.MAX_MESSAGE_CHARS)
    conversation_id: int | None = None
    weather: WeatherIn | None = None


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=120)


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class ImportTextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=importer.MAX_TEXT_CHARS)


class ImportScreenshotRequest(BaseModel):
    # Base64 data, or a data: URL
    image: str = Field(min_length=1, max_length=12 * 1024 * 1024)
    media_type: str | None = None
    # Optional text that came with the screenshot (e.g. copied from the page)
    text: str | None = Field(default=None, max_length=importer.MAX_TEXT_CHARS)


class CandidateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=importer.MAX_NAME_CHARS)
    category: int | None = Field(default=None, ge=0, le=MAX_CATEGORY)
    color: str | None = Field(default=None, max_length=40)
    brand: str | None = Field(default=None, max_length=60)
    price: float | None = Field(default=None, ge=0, lt=100000)
    currency: str | None = Field(default=None, max_length=3)
    image_url: str | None = Field(default=None, max_length=1000, pattern=r"^https://")
    selected: bool | None = None


class CandidateEdit(CandidateIn):
    id: int


class ConfirmRequest(BaseModel):
    # Edits made in the review list, applied before the items are created
    candidates: list[CandidateEdit] = Field(default_factory=list, max_length=importer.MAX_CANDIDATES * 2)


class InboundEmail(BaseModel):
    to: str = Field(min_length=3, max_length=500)
    sender: str | None = Field(default=None, alias="from", max_length=500)
    subject: str | None = Field(default=None, max_length=500)
    text: str = Field(min_length=1, max_length=importer.MAX_TEXT_CHARS)


# --- Chat -------------------------------------------------------------------

def _own_conversation(db: Session, user: User, conversation_id: int) -> ChatConversation:
    conversation = db.query(ChatConversation).filter(
        ChatConversation.id == conversation_id, ChatConversation.user_id == user.id,
    ).first()
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


def _start_turn(db: Session, user: User, req: ChatRequest) -> ChatConversation:
    """Checks everything that can fail before the stylist runs, so errors keep their status codes."""
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Message is empty")
    conversation = _own_conversation(db, user, req.conversation_id) if req.conversation_id else None
    entitlements.consume(db, user, "chat_messages")
    if conversation is None:
        conversation = ChatConversation(user_id=user.id)
        db.add(conversation)
        db.commit()
        db.refresh(conversation)
    return conversation


@chat_router.get("/conversations")
def list_conversations(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    conversations = (
        db.query(ChatConversation)
        .filter(ChatConversation.user_id == user.id)
        .order_by(ChatConversation.updated_at.desc(), ChatConversation.id.desc())
        .limit(CONVERSATION_LIST_LIMIT)
        .all()
    )
    ids = [conversation.id for conversation in conversations]
    previews = {}
    if ids:
        rows = (
            db.query(ChatMessage.conversation_id, ChatMessage.content, ChatMessage.tool_calls)
            .filter(ChatMessage.conversation_id.in_(ids), ChatMessage.role == "assistant")
            .order_by(ChatMessage.id)
            .all()
        )
        for conversation_id, content, tool_calls in rows:
            if content and not tool_calls:
                previews[conversation_id] = chat.CITATION.sub("", content).strip()[:120]
    return {"results": [chat.conversation_summary(c, previews.get(c.id)) for c in conversations]}


@chat_router.post("/conversations", status_code=201)
def create_conversation(req: ConversationCreate, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    conversation = ChatConversation(user_id=user.id, title=(req.title or "").strip() or None)
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return chat.conversation_summary(conversation)


@chat_router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return chat.serialize_conversation(db, user.id, _own_conversation(db, user, conversation_id))


@chat_router.patch("/conversations/{conversation_id}")
def rename_conversation(conversation_id: int, req: ConversationUpdate, db: Session = Depends(get_db),
                        user: User = Depends(get_current_db_user)):
    conversation = _own_conversation(db, user, conversation_id)
    conversation.title = req.title.strip()
    db.commit()
    return chat.conversation_summary(conversation)


@chat_router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    db.delete(_own_conversation(db, user, conversation_id))
    db.commit()
    return {"response": "Conversation deleted"}


@chat_router.post("/chat")
def send_message(req: ChatRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """One chat turn, answered as JSON once the stylist is done."""
    conversation = _start_turn(db, user, req)
    weather = req.weather.model_dump() if req.weather else None
    reply = chat.run_turn(db, user, conversation, req.message, request_weather=weather)
    db.refresh(conversation)
    return {"conversation": chat.conversation_summary(conversation), "message": reply}


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@chat_router.post("/chat/stream")
def stream_message(req: ChatRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """One chat turn as server-sent events: `conversation`, then a `tool` event per lookup,
    then `message` with the reply (or `error`), then `done`."""
    conversation = _start_turn(db, user, req)
    conversation_id, user_db_id = conversation.id, user.id
    summary = chat.conversation_summary(conversation)
    weather = req.weather.model_dump() if req.weather else None
    events: queue.Queue = queue.Queue()

    def work():
        session = SessionLocal()
        try:
            owner = session.get(User, user_db_id)
            thread_conversation = session.get(ChatConversation, conversation_id)
            reply = chat.run_turn(session, owner, thread_conversation, req.message, request_weather=weather,
                                  on_event=lambda name, data: events.put((name, data)))
            session.refresh(thread_conversation)
            events.put(("message", {"conversation": chat.conversation_summary(thread_conversation), "message": reply}))
        except Exception:  # the client still needs an answer
            logger.exception("Chat turn failed")
            session.rollback()
            events.put(("error", {"detail": "The stylist could not answer. Please try again."}))
        finally:
            session.close()
            events.put(None)

    def generate():
        yield _sse("conversation", summary)
        threading.Thread(target=work, daemon=True).start()
        while True:
            item = events.get()
            if item is None:
                break
            yield _sse(*item)
        yield _sse("done", {})

    return StreamingResponse(generate(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# --- Import -----------------------------------------------------------------

def _own_batch(db: Session, user: User, batch_id: int) -> ImportBatch:
    batch = db.query(ImportBatch).filter(ImportBatch.id == batch_id, ImportBatch.user_id == user.id).first()
    if batch is None:
        raise HTTPException(status_code=404, detail="Import not found")
    return batch


def _apply_edit(candidate: ImportCandidate, changes: dict):
    for field, value in changes.items():
        if field == "id":
            continue
        if field == "name":
            if value is None:
                continue
            value = value.strip()
        if field == "currency" and value:
            value = value.upper()
        if field == "selected" and value is None:
            continue
        setattr(candidate, field, value)


@import_router.post("/imports/text", status_code=201)
def import_text(req: ImportTextRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="Paste the text of an order email")
    entitlements.consume(db, user, "imports")
    extracted = importer.extract(text=req.text)
    batch = importer.create_batch(db, user, "email_text", extracted, raw_text=req.text)
    return importer.batch_shape(batch, demo=extracted["demo"])


@import_router.post("/imports/screenshot", status_code=201)
def import_screenshot(req: ImportScreenshotRequest, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    image = importer.decode_image(req.image, req.media_type)
    entitlements.consume(db, user, "imports")
    extracted = importer.extract(text=req.text, image=image)
    batch = importer.create_batch(db, user, "screenshot", extracted, raw_text=req.text)
    return importer.batch_shape(batch, demo=extracted["demo"])


@import_router.get("/imports")
def list_imports(status: Literal["review", "confirmed", "discarded"] | None = None,
                 limit: int = Query(default=IMPORT_LIST_LIMIT, ge=1, le=50),
                 db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    query = db.query(ImportBatch).filter(ImportBatch.user_id == user.id)
    if status:
        query = query.filter(ImportBatch.status == status)
    batches = query.order_by(ImportBatch.id.desc()).limit(limit).all()
    return {"results": [importer.batch_shape(batch) for batch in batches]}


@import_router.get("/imports/{batch_id}")
def get_import(batch_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return importer.batch_shape(_own_batch(db, user, batch_id))


def _editable_batch(db: Session, user: User, batch_id: int) -> ImportBatch:
    batch = _own_batch(db, user, batch_id)
    if batch.status != "review":
        raise HTTPException(status_code=409, detail="This import has already been handled")
    return batch


@import_router.post("/imports/{batch_id}/candidates", status_code=201)
def add_candidate(batch_id: int, req: CandidateIn, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    batch = _editable_batch(db, user, batch_id)
    if not req.name or not req.name.strip():
        raise HTTPException(status_code=400, detail="Give the item a name")
    if len(batch.candidates) >= importer.MAX_CANDIDATES * 2:
        raise HTTPException(status_code=400, detail="This import has too many items")
    candidate = ImportCandidate(batch_id=batch.id, name=req.name.strip(), store=batch.store, selected=True)
    _apply_edit(candidate, req.model_dump(exclude_unset=True, exclude={"name"}))
    if candidate.category is None:
        candidate.category = importer.guess_category(candidate.name)
    db.add(candidate)
    db.commit()
    db.refresh(candidate)
    return importer.candidate_shape(candidate)


@import_router.patch("/imports/{batch_id}/candidates/{candidate_id}")
def update_candidate(batch_id: int, candidate_id: int, req: CandidateIn, db: Session = Depends(get_db),
                     user: User = Depends(get_current_db_user)):
    batch = _editable_batch(db, user, batch_id)
    candidate = next((c for c in batch.candidates if c.id == candidate_id), None)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Item not found")
    _apply_edit(candidate, req.model_dump(exclude_unset=True))
    db.commit()
    return importer.candidate_shape(candidate)


@import_router.delete("/imports/{batch_id}/candidates/{candidate_id}")
def delete_candidate(batch_id: int, candidate_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    batch = _editable_batch(db, user, batch_id)
    candidate = next((c for c in batch.candidates if c.id == candidate_id), None)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Item not found")
    db.delete(candidate)
    db.commit()
    return {"response": "Item removed"}


@import_router.post("/imports/{batch_id}/confirm")
def confirm_import(batch_id: int, req: ConfirmRequest | None = None, db: Session = Depends(get_db),
                   user: User = Depends(get_current_db_user)):
    batch = _editable_batch(db, user, batch_id)
    by_id = {candidate.id: candidate for candidate in batch.candidates}
    for edit in (req.candidates if req else []):
        candidate = by_id.get(edit.id)
        if candidate is None:
            raise HTTPException(status_code=404, detail="Item not found")
        _apply_edit(candidate, edit.model_dump(exclude_unset=True))
    return importer.confirm_batch(db, user, batch)


@import_router.post("/imports/{batch_id}/discard")
def discard_import(batch_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    batch = _editable_batch(db, user, batch_id)
    batch.status = "discarded"
    db.commit()
    return importer.batch_shape(batch)


@import_router.get("/forwarding-address")
def get_forwarding_address(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return importer.forwarding_address(db, user)


@import_router.post("/forwarding-address/rotate")
def rotate_forwarding_address(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    return importer.forwarding_address(db, user, rotate=True)


@import_router.post("/forwarding-address/demo", status_code=201)
def send_demo_forward(db: Session = Depends(get_db), user: User = Depends(get_current_db_user)):
    """Demo mode: acts as if a sample order email had arrived at the forwarding address."""
    entitlements.consume(db, user, "imports")
    extracted = importer.extract(text=importer.DEMO_FORWARD_EMAIL)
    batch = importer.create_batch(db, user, "forward", extracted, raw_text=importer.DEMO_FORWARD_EMAIL)
    importer.notify_batch(db, user, batch)
    return importer.batch_shape(batch, demo=True)


@public_import_router.post("/inbound-email", status_code=202)
def inbound_email(req: InboundEmail, request: Request, db: Session = Depends(get_db)):
    """Where a mail provider would post forwarded order emails. The unguessable address token
    picks the user. The answer is the same whether or not it matched, so addresses can't be probed."""
    enforce(f"assistant-inbound:{client_ip(request)}", INBOUND_PER_MINUTE)
    user = importer.user_for_address(db, req.to)
    if user is not None:
        try:
            entitlements.consume(db, user, "imports")
        except HTTPException:
            user = None
    if user is not None:
        body = f"Subject: {req.subject}\n\n{req.text}" if req.subject else req.text
        if req.sender:
            body = f"From: {req.sender}\n{body}"
        extracted = importer.extract(text=body)
        batch = importer.create_batch(db, user, "forward", extracted, raw_text=body)
        importer.notify_batch(db, user, batch)
    return {"status": "accepted"}


# Sub-routers are attached last, after their routes exist
router.include_router(chat_router)
router.include_router(import_router)
public_router.include_router(public_import_router)
