"""Text extraction for uploaded documents. Raises IngestionError with a user-safe message on any problem."""
from __future__ import annotations

import io
import re

from app.core.config import settings

ALLOWED_EXTENSIONS = (".pdf", ".txt", ".md")


class IngestionError(ValueError):
    """The document cannot be ingested (wrong type, empty, too large, unreadable)."""


def _clean(text: str) -> str:
    text = text.replace("\x00", " ").replace("­", "")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)          # re-join words hyphenated across lines
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_pages(filename: str, data: bytes) -> list[tuple[int, str]]:
    """Return [(page_number, text)] for the non-empty pages of a PDF, or one page for plain text."""
    name = (filename or "").lower()
    if not name.endswith(ALLOWED_EXTENSIONS):
        raise IngestionError("Unsupported file type. Upload a PDF, .txt or .md file.")
    if not data:
        raise IngestionError("The file is empty.")
    if len(data) > settings.COPILOT_MAX_UPLOAD_MB * 1024 * 1024:
        raise IngestionError(f"The file is larger than {settings.COPILOT_MAX_UPLOAD_MB} MB.")

    if name.endswith(".pdf"):
        if not data.startswith(b"%PDF"):
            raise IngestionError("The file is not a valid PDF.")
        from pypdf import PdfReader
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise IngestionError("Encrypted PDFs are not supported.")
            if len(reader.pages) > settings.COPILOT_MAX_PDF_PAGES:
                raise IngestionError(f"The PDF has more than {settings.COPILOT_MAX_PDF_PAGES} pages.")
            pages = [(i + 1, _clean(page.extract_text() or "")) for i, page in enumerate(reader.pages)]
        except IngestionError:
            raise
        except Exception as exc:  # corrupt or unusual PDFs raise many different pypdf errors
            raise IngestionError("The PDF could not be read.") from exc
    else:
        try:
            pages = [(1, _clean(data.decode("utf-8")))]
        except UnicodeDecodeError as exc:
            raise IngestionError("The text file is not valid UTF-8.") from exc

    pages = [(n, t) for n, t in pages if len(t) >= 20]
    if not pages:
        raise IngestionError("No extractable text was found (a scanned PDF needs OCR first).")
    return pages
