"""Command line: ingest the documents in the corpus folder.

    python -m app.services.copilot.cli ingest [folder]      (default: knowledge/corpus)
    python -m app.services.copilot.cli list

Metadata (title, source URL, licence note) is read from sources.json in the same folder when present.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from app.core.config import settings
from app.db.database import AsyncSessionLocal, init_db
from app.services.copilot.extract import ALLOWED_EXTENSIONS, IngestionError
from app.services.copilot.store import corpus_counts, ingest_document, list_documents


def _corpus_dir(arg: str | None) -> Path:
    if arg:
        return Path(arg)
    backend_root = Path(__file__).resolve().parents[3]
    return (backend_root / settings.COPILOT_CORPUS_DIR).resolve()


async def ingest(folder: Path) -> int:
    if not folder.is_dir():
        print(f"Folder not found: {folder}", file=sys.stderr)
        return 2
    meta = {}
    manifest = folder / "sources.json"
    if manifest.exists():
        meta = {m["filename"]: m for m in json.loads(manifest.read_text(encoding="utf-8")).get("documents", [])}
    await init_db()
    failures = 0
    async with AsyncSessionLocal() as db:
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() not in ALLOWED_EXTENSIONS or not path.is_file():
                continue
            info = meta.get(path.name, {})
            try:
                result = await ingest_document(
                    db, path.name, path.read_bytes(), title=info.get("title"),
                    source_url=info.get("source_url"), licence_note=info.get("licence_note"),
                )
            except IngestionError as exc:
                failures += 1
                print(f"SKIPPED {path.name}: {exc}")
                continue
            state = "ingested" if result.created else "already present"
            print(f"{state}: {result.document.title} ({result.document.page_count} pages, {result.document.chunk_count} chunks)")
        docs, chunks = await corpus_counts(db)
    print(f"Knowledge base now holds {docs} document(s), {chunks} chunk(s).")
    return 1 if failures else 0


async def show() -> int:
    await init_db()
    async with AsyncSessionLocal() as db:
        for d in await list_documents(db):
            print(f"{d.id}  {d.title}  ({d.page_count} pages, {d.chunk_count} chunks)")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] == "list":
        return asyncio.run(show())
    if args and args[0] == "ingest":
        return asyncio.run(ingest(_corpus_dir(args[1] if len(args) > 1 else None)))
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
