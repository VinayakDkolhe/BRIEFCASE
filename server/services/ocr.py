"""OCR for scanned notices.

Uses pdfium to render pages and Tesseract to read them. The English language
pack is installed by ``brew install tesseract``. Indian-language packs come from
``brew install tesseract-lang``; if a pack is missing we fall back to English and
record a warning instead of failing the whole job.
"""

from __future__ import annotations

import logging

from server.config import get_settings

logger = logging.getLogger(__name__)

# NyayaDost language -> Tesseract traineddata name.
_TESSERACT_LANG = {
    "en": "eng",
    "hi": "hin",
    "mr": "mar",
    "gu": "guj",
    "ta": "tam",
    "te": "tel",
    "bn": "ben",
}


class OCRUnavailable(RuntimeError):
    pass


def ocr_pdf_bytes(data: bytes, language: str = "en") -> tuple[str, int, list[str]]:
    """Return ``(text, pages_read, warnings)`` for a PDF in memory."""
    settings = get_settings()
    warnings: list[str] = []
    try:
        import pypdfium2 as pdfium
        import pytesseract
    except ImportError as exc:  # pragma: no cover - installation issue
        raise OCRUnavailable(
            "OCR is not installed on this server. Run: brew install tesseract"
        ) from exc

    try:
        document = pdfium.PdfDocument(data)
    except Exception as exc:
        raise OCRUnavailable("That scanned PDF could not be opened") from exc

    total = len(document)
    pages = min(total, settings.ocr_max_pages)
    if pages < total:
        warnings.append(f"Only the first {pages} of {total} pages were scanned.")

    preferred = _TESSERACT_LANG.get(language, "eng")
    available = set(pytesseract.get_languages(config="")) if preferred != "eng" else {"eng"}
    lang = preferred if preferred in available else "eng"
    if lang != preferred:
        warnings.append(
            "The scanned text was read in English because the Indian-language OCR pack is not installed."
        )

    texts: list[str] = []
    for index in range(pages):
        try:
            page = document[index]
            bitmap = page.render(scale=2.0)  # about 144 dpi, a good speed/quality balance
            image = bitmap.to_pil()
            text = pytesseract.image_to_string(image, lang=lang)
            if text.strip():
                texts.append(text)
        except Exception as exc:
            logger.warning("OCR failed on page %s: %s", index + 1, exc)
            warnings.append(f"Page {index + 1} could not be read.")
    return "\n\n".join(texts).strip(), pages, warnings
