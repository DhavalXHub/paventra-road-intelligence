"""Split page text into overlapping chunks that remember which pages they came from."""
from __future__ import annotations

import re
from dataclasses import dataclass

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'])|\n\n")


@dataclass(frozen=True)
class ChunkDraft:
    text: str
    page_start: int
    page_end: int


def _units(pages: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Sentence-like units tagged with their page; very long unbroken runs are cut at the size limit later."""
    out: list[tuple[int, str]] = []
    for page_no, text in pages:
        for part in _SENTENCE_END.split(text):
            part = " ".join(part.split())
            if part:
                out.append((page_no, part))
    return out


def chunk_pages(pages: list[tuple[int, str]], size: int = 900, overlap: int = 150) -> list[ChunkDraft]:
    if size < 100:
        raise ValueError("size must be at least 100 characters")
    overlap = max(0, min(overlap, size // 2))
    units: list[tuple[int, str]] = []
    for page_no, unit in _units(pages):
        while len(unit) > size:                       # no punctuation: hard-split on a space where possible
            cut = unit.rfind(" ", 0, size)
            cut = cut if cut > size // 2 else size
            units.append((page_no, unit[:cut].strip()))
            unit = unit[cut:].strip()
        if unit:
            units.append((page_no, unit))

    chunks: list[ChunkDraft] = []
    cur: list[tuple[int, str]] = []
    cur_len = 0
    for page_no, unit in units:
        if cur and cur_len + len(unit) + 1 > size:
            chunks.append(ChunkDraft(" ".join(u for _, u in cur), cur[0][0], cur[-1][0]))
            keep: list[tuple[int, str]] = []          # carry the tail of the chunk into the next one
            kept = 0
            for item in reversed(cur):
                if kept + len(item[1]) > overlap:
                    break
                keep.insert(0, item)
                kept += len(item[1]) + 1
            cur, cur_len = keep, kept
        cur.append((page_no, unit))
        cur_len += len(unit) + 1
    if cur:
        text = " ".join(u for _, u in cur)
        if not chunks or text != chunks[-1].text:
            chunks.append(ChunkDraft(text, cur[0][0], cur[-1][0]))
    return chunks
