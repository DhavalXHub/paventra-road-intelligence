"""AI Copilot API (coordinators and admins only; switched off unless AI_COPILOT_ENABLED=true).

While the feature is off every route except /copilot/status answers 404, so the rest of the application and
its OpenAPI behaviour are unchanged. The assistant explains and retrieves; it does not take actions.
"""
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import require_admin, require_coordinator
from app.core.rate_limiter import enforce_rate_limit
from app.db.database import get_db
from app.models.audit import AuditEvent
from app.models.user import User
from app.services.copilot import store
from app.services.copilot.extract import IngestionError
from app.services.copilot.live_data import LIVE, answer_live, route_question
from app.services.copilot.llm import LLMNotConfigured, get_provider, probe_provider
from app.services.copilot.rag import answer_mode, answer_question
from app.services.copilot.workorder import draft_work_order, facts_as_text, report_facts
from app.models.report import Report

router = APIRouter(prefix="/copilot", tags=["AI Copilot"])


def require_copilot_enabled() -> None:
    if not settings.AI_COPILOT_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=10)


class SearchRequest(AskRequest):
    pass


def _audit(db: AsyncSession, user: User, action: str, resource_id: str | None, details: dict) -> None:
    db.add(AuditEvent(
        actor_id=user.id, actor_email=user.email, action=action,
        resource_type="knowledge", resource_id=resource_id, details=details,
    ))


@router.get("/status")
async def copilot_status(user: User = Depends(require_coordinator), db: AsyncSession = Depends(get_db)):
    """Always answers for coordinators so the UI can decide whether to show the Copilot."""
    if not settings.AI_COPILOT_ENABLED:
        return {"enabled": False}
    docs, chunks = await store.corpus_counts(db)
    try:
        provider = get_provider()
        llm = {"configured": provider is not None, "provider": provider.name if provider else "none",
               "model": provider.model if provider else None, "problem": None, "reachable": None}
        if provider is not None and hasattr(provider, "base_url"):
            probe = await probe_provider(provider)
            llm["reachable"] = probe["reachable"]
            llm["problem"] = probe["problem"]
    except LLMNotConfigured as exc:
        llm = {"configured": False, "provider": settings.LLM_PROVIDER, "model": None, "problem": str(exc)}
    return {
        "enabled": True, "documents": docs, "chunks": chunks,
        "embedding_model": settings.COPILOT_EMBEDDING_MODEL, "llm": llm,
        "min_score": settings.COPILOT_MIN_SCORE, "top_k": settings.COPILOT_TOP_K,
    }


@router.get("/documents", dependencies=[Depends(require_copilot_enabled)])
async def list_documents(user: User = Depends(require_coordinator), db: AsyncSession = Depends(get_db)):
    docs = await store.list_documents(db)
    return [
        {"id": d.id, "title": d.title, "filename": d.filename, "pages": d.page_count, "chunks": d.chunk_count,
         "source_url": d.source_url, "licence_note": d.licence_note, "created_at": d.created_at}
        for d in docs
    ]


@router.post("/documents", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_copilot_enabled)])
async def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None, max_length=300),
    source_url: str | None = Form(default=None, max_length=600),
    licence_note: str | None = Form(default=None, max_length=300),
    user: User = Depends(require_coordinator),
    db: AsyncSession = Depends(get_db),
):
    limit = settings.COPILOT_MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(limit + 1)                     # never buffer more than the limit
    try:
        result = await store.ingest_document(
            db, (file.filename or "document").split("/")[-1].split("\\")[-1], data, title=title,
            source_url=source_url, licence_note=licence_note, uploaded_by=user.id,
        )
    except IngestionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    doc = result.document
    if result.created:
        _audit(db, user, "knowledge_document_added", doc.id, {"title": doc.title, "chunks": doc.chunk_count})
        await db.commit()
    return {"id": doc.id, "title": doc.title, "pages": doc.page_count, "chunks": doc.chunk_count,
            "created": result.created}


@router.delete("/documents/{document_id}", dependencies=[Depends(require_copilot_enabled)])
async def delete_document(document_id: str, user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    if not await store.delete_document(db, document_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    _audit(db, user, "knowledge_document_removed", document_id, {})
    await db.commit()
    return {"deleted": True}


@router.post("/search", dependencies=[Depends(require_copilot_enabled)])
async def search_knowledge(
    body: SearchRequest, request: Request,
    user: User = Depends(require_coordinator), db: AsyncSession = Depends(get_db),
):
    """Retrieval only: the most relevant passages, no generated text."""
    enforce_rate_limit(request, "copilot_ask", settings.COPILOT_ASK_PER_MINUTE, 60, identity=user.id, what="questions")
    hits = await store.search(db, body.question, top_k=body.top_k)
    return {"results": [
        {"document_id": h.document_id, "title": h.title, "page_start": h.page_start, "page_end": h.page_end,
         "score": round(h.score, 4), "text": h.text} for h in hits
    ]}


@router.post("/ask", dependencies=[Depends(require_copilot_enabled)])
async def ask(
    body: AskRequest, request: Request,
    user: User = Depends(require_coordinator), db: AsyncSession = Depends(get_db),
):
    enforce_rate_limit(request, "copilot_ask", settings.COPILOT_ASK_PER_MINUTE, 60, identity=user.id, what="questions")
    if route_question(body.question) == LIVE:
        live = await answer_live(db, body.question)
        _audit(db, user, "copilot_question", None, {"status": live.status, "route": "live", "question_chars": len(body.question)})
        await db.commit()
        return {
            "status": live.status, "mode": answer_mode(live.status), "answer": live.answer,
            "citations": [], "used_citation_ids": [], "grounding_score": None, "warnings": [],
            "data": {"columns": live.columns, "rows": live.rows, "query": live.query,
                     "definitions": live.definitions, "as_of": live.as_of} if live.status == "live_data" else None,
            "meta": {"route": "live", "provider": "none", "model": None},
        }
    result = await answer_question(db, body.question, top_k=body.top_k)
    # The question text is not stored (it may contain personal details); only that a question was asked.
    _audit(db, user, "copilot_question", None, {"status": result.status, "route": "knowledge", "question_chars": len(body.question)})
    await db.commit()
    return {
        "status": result.status, "mode": answer_mode(result.status), "answer": result.answer, "data": None,
        "citations": [c.__dict__ for c in result.citations], "used_citation_ids": result.used_citation_ids,
        "grounding_score": result.grounding_score, "warnings": result.warnings,
        "meta": {**result.meta, "route": "knowledge"},
    }


class ReportAskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


async def _load_report(db: AsyncSession, report_id: str) -> Report:
    report = await db.get(Report, report_id)
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    return report


@router.post("/reports/{report_id}/ask", dependencies=[Depends(require_copilot_enabled)])
async def ask_about_report(
    report_id: str, body: ReportAskRequest, request: Request,
    user: User = Depends(require_coordinator), db: AsyncSession = Depends(get_db),
):
    """Answer a question about one report: its verified facts as context, repair knowledge from the documents."""
    enforce_rate_limit(request, "copilot_ask", settings.COPILOT_ASK_PER_MINUTE, 60, identity=user.id, what="questions")
    report = await _load_report(db, report_id)
    facts = report_facts(report)
    result = await answer_question(
        db, body.question, report_context=facts_as_text(facts), search_hint=facts["damage_type"],
    )
    _audit(db, user, "copilot_report_question", report_id, {"status": result.status, "question_chars": len(body.question)})
    await db.commit()
    return {
        "report": facts, "status": result.status, "mode": answer_mode(result.status), "answer": result.answer,
        "citations": [c.__dict__ for c in result.citations], "used_citation_ids": result.used_citation_ids,
        "grounding_score": result.grounding_score, "warnings": result.warnings, "meta": result.meta,
    }


@router.post("/reports/{report_id}/work-order-draft", dependencies=[Depends(require_copilot_enabled)])
async def work_order_draft(
    report_id: str, request: Request,
    user: User = Depends(require_coordinator), db: AsyncSession = Depends(get_db),
):
    """A draft for a coordinator to review. Nothing is saved, assigned or approved by this call."""
    enforce_rate_limit(request, "copilot_ask", settings.COPILOT_ASK_PER_MINUTE, 60, identity=user.id, what="requests")
    report = await _load_report(db, report_id)
    draft = await draft_work_order(db, report)
    _audit(db, user, "copilot_work_order_draft", report_id, {"status": draft.status})
    await db.commit()
    return {
        "status": draft.status, "requires_approval": True, "approved": False, "report": draft.facts,
        "sections": draft.sections, "uncertainties": draft.uncertainties,
        "citations": [c.__dict__ for c in draft.citations], "warnings": draft.warnings, "meta": draft.meta,
    }
