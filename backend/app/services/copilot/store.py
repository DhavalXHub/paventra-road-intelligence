"""Knowledge-base storage and semantic retrieval.

Embeddings live in the database next to the text, and similarity is a NumPy dot product over L2-normalised
vectors. For a corpus of a few thousand chunks that is faster than any network call and needs no extra
service; if the corpus ever outgrows it, swap this module for pgvector or Qdrant behind the same functions.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from dataclasses import dataclass

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from app.services.copilot.chunking import chunk_pages
from app.services.copilot.embeddings import get_embedder
from app.services.copilot.lexical import BM25
from app.services.copilot.extract import extract_pages

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    document_id: str
    title: str
    page_start: int
    page_end: int
    score: float
    text: str


@dataclass(frozen=True)
class IngestResult:
    document: KnowledgeDocument
    created: bool          # False: the same content was already ingested (nothing was added)


_matrix_cache: dict[str, tuple[list[tuple], np.ndarray, BM25]] = {}
RRF_K = 60            # standard reciprocal-rank-fusion constant


def invalidate_cache() -> None:
    _matrix_cache.clear()


async def ingest_document(
    db: AsyncSession,
    filename: str,
    data: bytes,
    title: str | None = None,
    source_url: str | None = None,
    licence_note: str | None = None,
    uploaded_by: str | None = None,
) -> IngestResult:
    """Extract, chunk, embed and store one document. Re-uploading identical content is a no-op."""
    digest = hashlib.sha256(data).hexdigest()
    existing = (await db.execute(
        select(KnowledgeDocument).where(KnowledgeDocument.content_hash == digest)
    )).scalar_one_or_none()
    if existing:
        return IngestResult(existing, created=False)

    pages = extract_pages(filename, data)                    # raises IngestionError
    drafts = chunk_pages(pages, settings.COPILOT_CHUNK_CHARS, settings.COPILOT_CHUNK_OVERLAP)
    if not drafts:
        from app.services.copilot.extract import IngestionError
        raise IngestionError("The document produced no text chunks.")
    embedder = get_embedder()
    vectors = await asyncio.to_thread(embedder.encode, [d.text for d in drafts])

    doc = KnowledgeDocument(
        title=(title or filename.rsplit(".", 1)[0]).strip()[:300],
        filename=filename[:300],
        content_hash=digest,
        source_url=source_url,
        licence_note=licence_note,
        page_count=max(n for n, _ in pages),
        chunk_count=len(drafts),
        uploaded_by=uploaded_by,
    )
    db.add(doc)
    await db.flush()
    for i, (draft, vec) in enumerate(zip(drafts, vectors)):
        db.add(KnowledgeChunk(
            document_id=doc.id, chunk_index=i, page_start=draft.page_start, page_end=draft.page_end,
            text=draft.text, embedding=np.asarray(vec, dtype=np.float32).tobytes(), embedding_model=embedder.name,
        ))
    await db.commit()
    invalidate_cache()
    logger.info("Ingested %r: %d pages, %d chunks", doc.title, doc.page_count, len(drafts))
    return IngestResult(doc, created=True)


async def delete_document(db: AsyncSession, document_id: str) -> bool:
    doc = await db.get(KnowledgeDocument, document_id)
    if not doc:
        return False
    await db.delete(doc)
    await db.commit()
    invalidate_cache()
    return True


async def list_documents(db: AsyncSession) -> list[KnowledgeDocument]:
    return list((await db.execute(select(KnowledgeDocument).order_by(KnowledgeDocument.created_at))).scalars())


async def corpus_counts(db: AsyncSession) -> tuple[int, int]:
    docs = (await db.execute(select(func.count()).select_from(KnowledgeDocument))).scalar_one()
    chunks = (await db.execute(select(func.count()).select_from(KnowledgeChunk))).scalar_one()
    return docs, chunks


async def _load_matrix(db: AsyncSession, model_name: str) -> tuple[list[tuple], np.ndarray, BM25]:
    """All chunks embedded with ``model_name``, as (metadata rows, stacked vectors). Cached until the corpus changes."""
    cached = _matrix_cache.get(model_name)
    if cached:
        return cached
    rows = (await db.execute(
        select(KnowledgeChunk, KnowledgeDocument.title)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(KnowledgeChunk.embedding_model == model_name)
        .order_by(KnowledgeChunk.document_id, KnowledgeChunk.chunk_index)
    )).all()
    meta = [(c.id, c.document_id, title, c.page_start, c.page_end, c.text) for c, title in rows]
    matrix = (np.vstack([np.frombuffer(c.embedding, dtype=np.float32) for c, _ in rows])
              if rows else np.zeros((0, 1), dtype=np.float32))
    bm25 = BM25([m[5] for m in meta])
    _matrix_cache[model_name] = (meta, matrix, bm25)
    return meta, matrix, bm25


async def search(
    db: AsyncSession, query: str, top_k: int | None = None, min_score: float | None = None,
    hybrid: bool | None = None,
) -> list[Hit]:
    """Top-k chunks, best first, keeping only chunks whose cosine similarity is at least ``min_score``.

    With hybrid search the order comes from fusing the dense ranking with a BM25 keyword ranking
    (reciprocal rank fusion); the reported ``score`` and the relevance cut-off always stay the cosine
    similarity, so the threshold means the same thing in both modes and off-topic questions are still refused.
    """
    top_k = top_k or settings.COPILOT_TOP_K
    min_score = settings.COPILOT_MIN_SCORE if min_score is None else min_score
    hybrid = settings.COPILOT_HYBRID_SEARCH if hybrid is None else hybrid
    embedder = get_embedder()
    meta, matrix, bm25 = await _load_matrix(db, embedder.name)
    if not meta:
        return []
    qvec = (await asyncio.to_thread(embedder.encode, [query]))[0]
    if qvec.shape[0] != matrix.shape[1]:
        return []
    scores = matrix @ qvec
    dense_order = np.argsort(-scores)
    if hybrid:
        lexical = bm25.scores(query)
        fused = np.zeros(len(meta), dtype=np.float64)
        for rank, i in enumerate(dense_order, 1):
            fused[i] += 1.0 / (RRF_K + rank)
        for rank, i in enumerate((j for j in np.argsort(-lexical) if lexical[j] > 0), 1):
            fused[i] += 1.0 / (RRF_K + rank)
        order = [i for i in np.argsort(-fused) if scores[i] >= min_score][:top_k]
    else:
        order = [i for i in dense_order[:top_k] if scores[i] >= min_score]
    return [
        Hit(meta[i][0], meta[i][1], meta[i][2], meta[i][3], meta[i][4], float(scores[i]), meta[i][5])
        for i in order
    ]
