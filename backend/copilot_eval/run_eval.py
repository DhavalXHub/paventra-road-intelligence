"""Reproducible evaluation of the AI Copilot retrieval and (optionally) generation.

    python copilot_eval/run_eval.py                 # retrieval metrics only; uses the real local embedding model
    LLM_PROVIDER=openai_compatible LLM_API_KEY=... python copilot_eval/run_eval.py   # adds generation metrics

Runs against a throw-away database, never the application database. Results go to results/latest.json.
Nothing here is hand-entered: every number is computed from this run.
"""
from __future__ import annotations

import asyncio
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(BACKEND))

_tmp = tempfile.mkdtemp(prefix="copilot-eval-")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{Path(_tmp, 'eval.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(Path(_tmp, "uploads"))
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("MODEL_ENABLED", "false")

from app.core.config import settings                        # noqa: E402
from app.db.database import AsyncSessionLocal, init_db      # noqa: E402
from app.services.copilot import store                      # noqa: E402
from app.services.copilot.extract import extract_pages      # noqa: E402
from app.services.copilot.llm import LLMNotConfigured, get_provider  # noqa: E402
from app.services.copilot.rag import answer_question        # noqa: E402

CORPUS = (BACKEND / settings.COPILOT_CORPUS_DIR).resolve()


def norm(text: str) -> str:
    return " ".join(text.lower().replace("’", "'").split())


def pct(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p * (len(ordered) - 1))))]


async def main() -> int:
    spec = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    await init_db()
    docs = [p for p in sorted(CORPUS.iterdir()) if p.suffix.lower() in (".pdf", ".txt", ".md")]
    if not docs:
        print(f"No documents in {CORPUS}", file=sys.stderr)
        return 2

    full_text = ""
    async with AsyncSessionLocal() as db:
        for path in docs:
            data = path.read_bytes()
            full_text += " " + " ".join(t for _, t in extract_pages(path.name, data))
            await store.ingest_document(db, path.name, data, title=path.stem)
        n_docs, n_chunks = await store.corpus_counts(db)
    full_norm = norm(full_text)

    invalid = [g for q in spec["in_domain"] for g in q["gold"] if norm(g) not in full_norm]
    if invalid:
        print("These gold phrases do not occur in the corpus, so their questions are invalid:", invalid, file=sys.stderr)
        return 2

    ks = (1, 3, 5)

    async def run_mode(db, hybrid: bool) -> list[dict]:
        out = []
        for item in spec["in_domain"]:
            t0 = time.perf_counter()
            hits = await store.search(db, item["q"], top_k=max(ks), min_score=-1.0, hybrid=hybrid)
            ms = (time.perf_counter() - t0) * 1000
            gold = [norm(g) for g in item["gold"]]
            rank = next((i for i, h in enumerate(hits, 1) if any(g in norm(h.text) for g in gold)), None)
            top = (await store.search(db, item["q"], top_k=1, min_score=-1.0, hybrid=False))[0].score
            out.append({"q": item["q"], "rank": rank, "top_score": top, "ms": round(ms, 1)})
        return out

    def summarise(rs: list[dict]) -> dict:
        m = len(rs)
        return {**{f"recall@{k}": round(sum(1 for r in rs if r["rank"] and r["rank"] <= k) / m, 3) for k in ks},
                "mrr": round(sum(1 / r["rank"] for r in rs if r["rank"]) / m, 3),
                "latency_ms_p50": round(statistics.median(r["ms"] for r in rs), 1),
                "latency_ms_p95": round(pct([r["ms"] for r in rs], 0.95), 1)}

    async with AsyncSessionLocal() as db:
        await store.search(db, "warm up", top_k=1, min_score=-1.0)          # load the model before timing
        dense_rows = await run_mode(db, hybrid=False)
        hybrid_rows = await run_mode(db, hybrid=True)
        rows = hybrid_rows if settings.COPILOT_HYBRID_SEARCH else dense_rows
        ood_scores = []
        for q in spec["out_of_domain"] + spec["adjacent_unanswerable"]:
            hits = await store.search(db, q, top_k=1, min_score=-1.0)
            ood_scores.append((q, hits[0].score if hits else 0.0, q in spec["out_of_domain"]))

    n = len(rows)
    in_top = [r["top_score"] for r in rows]
    ood_only = [s for _, s, is_ood in ood_scores if is_ood]
    thresholds = {}
    for th in (0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5):
        thresholds[str(th)] = {
            "in_domain_questions_kept": round(sum(1 for s in in_top if s >= th) / n, 3),
            "out_of_domain_refused": round(sum(1 for s in ood_only if s < th) / len(ood_only), 3),
        }

    result = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "environment": {"python": platform.python_version(), "machine": platform.processor() or platform.machine(),
                        "embedding_model": settings.COPILOT_EMBEDDING_MODEL},
        "corpus": {"documents": n_docs, "chunks": n_chunks, "files": [p.name for p in docs]},
        "questions": {"in_domain": n, "out_of_domain": len(spec["out_of_domain"]),
                      "adjacent_unanswerable": len(spec["adjacent_unanswerable"])},
        "caveat": spec["note"],
        "retrieval_dense_only": summarise(dense_rows),
        "retrieval_hybrid": summarise(hybrid_rows),
        "retrieval": {**summarise(rows), "mode": "hybrid" if settings.COPILOT_HYBRID_SEARCH else "dense",
                      "top1_score_in_domain": {"min": round(min(in_top), 3), "median": round(statistics.median(in_top), 3)},
                      "top1_score_out_of_domain": {"max": round(max(ood_only), 3), "median": round(statistics.median(ood_only), 3)}},
        "threshold_sweep": thresholds,
        "configured_min_score": settings.COPILOT_MIN_SCORE,
        "misses": [{"q": r["q"], "rank": r["rank"]} for r in rows if not r["rank"] or r["rank"] > 5],
    }

    try:
        provider = get_provider()
    except LLMNotConfigured as exc:
        provider, result["generation"] = None, {"skipped": str(exc)}
    if provider is None:
        result.setdefault("generation", {"skipped": "LLM_PROVIDER is 'none': retrieval-only run"})
    else:
        gen = {"model": provider.model, "answered": 0, "with_valid_citation": 0, "gold_cited": 0,
               "grounding": [], "latency_ms": [], "tokens": 0, "errors": 0, "refused_adjacent": 0, "ood_refused": 0}
        async with AsyncSessionLocal() as db:
            for item in spec["in_domain"]:
                res = await answer_question(db, item["q"], provider=provider)
                gen["errors"] += res.status == "llm_unavailable"
                if res.status == "answered":
                    gen["answered"] += 1
                    gen["with_valid_citation"] += bool(res.used_citation_ids)
                    cited = " ".join(norm(c.excerpt) for c in res.citations if c.id in res.used_citation_ids)
                    gen["gold_cited"] += any(norm(g) in cited for g in item["gold"])
                    gen["grounding"].append(res.grounding_score or 0.0)
                gen["latency_ms"].append(res.meta.get("llm_ms", 0))
                gen["tokens"] += (res.meta.get("prompt_tokens") or 0) + (res.meta.get("completion_tokens") or 0)
            for q in spec["adjacent_unanswerable"]:
                res = await answer_question(db, q, provider=provider)
                gen["refused_adjacent"] += res.status in ("insufficient", "no_context")
            for q in spec["out_of_domain"]:
                res = await answer_question(db, q, provider=provider)
                gen["ood_refused"] += res.status in ("insufficient", "no_context")
        result["generation"] = {
            "model": gen["model"], "answered_rate": round(gen["answered"] / n, 3),
            "valid_citation_rate": round(gen["with_valid_citation"] / max(gen["answered"], 1), 3),
            "gold_passage_cited_rate": round(gen["gold_cited"] / max(gen["answered"], 1), 3),
            "mean_grounding_score": round(statistics.mean(gen["grounding"]), 3) if gen["grounding"] else None,
            "llm_latency_ms_p50": round(statistics.median(gen["latency_ms"]), 0) if gen["latency_ms"] else None,
            "total_tokens": gen["tokens"], "provider_errors": gen["errors"],
            "adjacent_unanswerable_refused": f"{gen['refused_adjacent']}/{len(spec['adjacent_unanswerable'])}",
            "out_of_domain_refused": f"{gen['ood_refused']}/{len(spec['out_of_domain'])}",
        }

    out = HERE / "results" / "latest.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    r = result["retrieval"]
    print(f"corpus: {n_docs} document(s), {n_chunks} chunks | model: {settings.COPILOT_EMBEDDING_MODEL}")
    for label, key in (("dense only", "retrieval_dense_only"), ("hybrid    ", "retrieval_hybrid")):
        m = result[key]
        print(f"{label}  recall@1={m['recall@1']}  recall@3={m['recall@3']}  recall@5={m['recall@5']}  "
              f"MRR={m['mrr']}  latency p50={m['latency_ms_p50']} ms p95={m['latency_ms_p95']} ms")
    print(f"configured mode: {r['mode']}")
    print(f"top-1 score  in-domain min/median = {r['top1_score_in_domain']['min']}/{r['top1_score_in_domain']['median']}"
          f"   out-of-domain max/median = {r['top1_score_out_of_domain']['max']}/{r['top1_score_out_of_domain']['median']}")
    print("threshold  kept(in-domain) / refused(out-of-domain)")
    for th, v in thresholds.items():
        mark = "  <- configured" if float(th) == settings.COPILOT_MIN_SCORE else ""
        print(f"   {th}: {v['in_domain_questions_kept']} / {v['out_of_domain_refused']}{mark}")
    print("generation:", json.dumps(result["generation"]))
    print("misses:", result["misses"] or "none")
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
