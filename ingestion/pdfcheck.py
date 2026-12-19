"""PDF integrity checks. A payload is accepted only when it opens as a PDF with at least one page."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class PdfCheck:
    ok: bool
    n_pages: int = 0
    reason: str = ""
    encrypted: bool = False
    has_text_layer: bool | None = None   # informational: False suggests a scan (T1 flags `ocr_needed`)
    title: str = ""
    author: str = ""


HTML_MARKERS = (b"<!doctype html", b"<html", b"just a moment", b"cf-chl", b"captcha", b"access denied")


def validate_pdf(data: bytes, min_bytes: int = 1024) -> PdfCheck:
    if len(data) < min_bytes:
        return PdfCheck(False, reason=f"payload too small ({len(data)} bytes)")
    head = data[:2048].lstrip()
    if not head.startswith(b"%PDF-"):
        low = data[:4096].lower()
        if any(m in low for m in HTML_MARKERS):
            return PdfCheck(False, reason="HTML page instead of a PDF (login, consent or bot-challenge page); "
                                          "download the file manually from the official URL")
        return PdfCheck(False, reason="missing %PDF- header")
    if b"%%EOF" not in data[-2048:]:
        # MuPDF silently repairs truncated files, so a download that was cut short would otherwise pass.
        return PdfCheck(False, reason="PDF appears truncated (no %%EOF marker at the end); download it again")
    try:
        import fitz  # PyMuPDF, the parser used by T1
    except ImportError:  # pragma: no cover - PyMuPDF is a declared dependency
        return _validate_with_pypdf(data)
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        return PdfCheck(False, reason=f"PDF cannot be opened: {str(exc)[:120]}")
    try:
        if doc.page_count < 1:
            return PdfCheck(False, reason="PDF has no pages")
        if doc.is_encrypted and doc.needs_pass:
            return PdfCheck(False, encrypted=True, reason="PDF is password-protected")
        n = doc.page_count
        probe = min(n, 3)
        has_text = any(len(doc[i].get_text("text").strip()) > 50 for i in range(probe))
        md = doc.metadata or {}
        return PdfCheck(True, n_pages=n, encrypted=bool(doc.is_encrypted), has_text_layer=has_text,
                        title=(md.get("title") or "").strip()[:300], author=(md.get("author") or "").strip()[:300])
    except Exception as exc:  # noqa: BLE001
        return PdfCheck(False, reason=f"PDF is corrupt: {str(exc)[:120]}")
    finally:
        doc.close()


def _validate_with_pypdf(data: bytes) -> PdfCheck:  # pragma: no cover
    import io

    from pypdf import PdfReader
    try:
        r = PdfReader(io.BytesIO(data))
        return PdfCheck(len(r.pages) > 0, n_pages=len(r.pages), reason="" if r.pages else "PDF has no pages")
    except Exception as exc:  # noqa: BLE001
        return PdfCheck(False, reason=f"PDF cannot be opened: {str(exc)[:120]}")
