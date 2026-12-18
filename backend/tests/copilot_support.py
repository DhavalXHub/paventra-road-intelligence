"""Helpers for the AI Copilot tests: a tiny valid PDF builder and a scriptable fake LLM."""
from app.services.copilot.llm import LLMError, LLMResult


def make_pdf(pages: list[str]) -> bytes:
    """A minimal valid PDF with one line of Helvetica text per page (enough for pypdf to extract)."""
    objs: list[bytes] = []
    n = len(pages)
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(n))
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode())
    font_id = 3 + 2 * n
    for i, text in enumerate(pages):
        safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 11 Tf 40 760 Td ({safe}) Tj ET".encode() if text else b""
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * i} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()
        )
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


class FakeLLM:
    """Returns scripted text (or raises) and records every prompt it receives."""
    name = "fake"
    model = "fake-model"

    def __init__(self, reply: str = "", error: Exception | None = None):
        self.reply, self.error, self.calls = reply, error, []

    async def complete(self, system: str, user: str) -> LLMResult:
        self.calls.append((system, user))
        if self.error:
            raise self.error
        return LLMResult(self.reply, self.model, 12, 100, 20)


SEALING = ("Crack sealing places a flexible sealant over a working transverse crack to keep water out. "
           "Overbanding the sealant beyond the crack edges should be avoided because it is rough under traffic. "
           "Clean the crack with compressed air before applying the hot pour sealant.")
POTHOLE = ("Pothole repair begins by removing loose material and cutting square vertical edges. "
           "Hot mix asphalt patches placed in a dry cleaned hole and compacted last longer than throw and roll patches.")
