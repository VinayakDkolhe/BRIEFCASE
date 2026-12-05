"""Optional Google Cloud Vision OCR service for bounding-box document inspection.

When ``GOOGLE_CLOUD_VISION_API_KEY`` is configured, Suitcase calls Google Cloud
Vision ``DOCUMENT_TEXT_DETECTION`` to extract normalized ``[0..1]`` bounding boxes
for paragraphs/blocks alongside Gemini Vision's multimodal reading.

When the key is absent or the endpoint is unreachable, the service returns an
honest ``is_mock=True`` structural block preview derived from the extracted text
so the interactive inspector remains usable offline without faking Cloud Vision.
"""

from __future__ import annotations

import base64
import io
import logging
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import requests

from server.config import Settings, get_settings

logger = logging.getLogger(__name__)

CLOUD_VISION_ENDPOINT = "https://vision.googleapis.com/v1/images:annotate"


@dataclass(frozen=True, slots=True)
class DetectedBlock:
    text: str
    confidence: float
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True, slots=True)
class CloudVisionResult:
    blocks: list[DetectedBlock] = field(default_factory=list)
    language_hints: list[str] = field(default_factory=list)
    provider: str = "offline-layout-preview"
    configured: bool = False
    is_mock: bool = True
    degraded: bool = False
    warning: str | None = None
    latency_ms: int = 0


class CloudVisionService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def detect_blocks(
        self,
        image_bytes: bytes,
        fallback_text: str = "",
    ) -> CloudVisionResult:
        started = time.perf_counter()
        width, height = self._image_size(image_bytes)

        if not self.settings.cloud_vision_configured:
            return self._fallback_blocks(
                fallback_text,
                configured=False,
                degraded=False,
                warning=(
                    "Google Cloud Vision API key is not configured; showing an estimated "
                    "layout preview. Add GOOGLE_CLOUD_VISION_API_KEY for live OCR bounding boxes."
                ),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

        payload = {
            "requests": [
                {
                    "image": {"content": base64.b64encode(image_bytes).decode("ascii")},
                    "features": [{"type": "DOCUMENT_TEXT_DETECTION"}],
                    "imageContext": {
                        "languageHints": ["en", "hi", "mr", "gu", "ta", "te", "bn"]
                    },
                }
            ]
        }

        try:
            response = requests.post(
                CLOUD_VISION_ENDPOINT,
                params={"key": self.settings.google_cloud_vision_api_key},
                json=payload,
                timeout=min(15.0, float(self.settings.gemini_timeout)),
            )
            response.raise_for_status()
            data = response.json()
            first = (data.get("responses") or [{}])[0]
            if "error" in first:
                raise RuntimeError(first["error"].get("message", "Cloud Vision error"))
            annotation = first.get("fullTextAnnotation") or {}
            blocks, langs = self._parse_blocks(annotation, width, height)
            elapsed = int((time.perf_counter() - started) * 1000)
            if not blocks:
                return self._fallback_blocks(
                    fallback_text,
                    configured=True,
                    degraded=True,
                    warning="Cloud Vision returned no blocks for this image; showing estimated layout.",
                    latency_ms=elapsed,
                )
            return CloudVisionResult(
                blocks=blocks,
                language_hints=langs,
                provider="google-cloud-vision",
                configured=True,
                is_mock=False,
                degraded=False,
                latency_ms=elapsed,
            )
        except Exception as exc:
            logger.warning("Google Cloud Vision failed, using fallback preview: %s", exc)
            return self._fallback_blocks(
                fallback_text,
                configured=True,
                degraded=True,
                warning="Google Cloud Vision could not be reached; showing estimated layout preview.",
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

    @staticmethod
    def _image_size(image_bytes: bytes) -> tuple[int, int]:
        try:
            from PIL import Image

            with Image.open(io.BytesIO(image_bytes)) as img:
                w, h = img.size
                return max(1, int(w)), max(1, int(h))
        except Exception:
            return 1000, 1400

    @staticmethod
    def _parse_blocks(
        annotation: dict[str, Any], width: int, height: int
    ) -> tuple[list[DetectedBlock], list[str]]:
        blocks: list[DetectedBlock] = []
        langs: list[str] = []
        seen_langs: set[str] = set()

        for page in annotation.get("pages") or []:
            page_w = max(1, int(page.get("width") or width))
            page_h = max(1, int(page.get("height") or height))
            for lang_info in (page.get("property") or {}).get("detectedLanguages") or []:
                code = str(lang_info.get("languageCode") or "").strip()
                if code and code not in seen_langs:
                    seen_langs.add(code)
                    langs.append(code)

            for block in page.get("blocks") or []:
                for para in block.get("paragraphs") or []:
                    words_text: list[str] = []
                    for word in para.get("words") or []:
                        symbols = "".join(
                            str(sym.get("text") or "") for sym in (word.get("symbols") or [])
                        )
                        if symbols:
                            words_text.append(symbols)
                    text = " ".join(words_text).strip()
                    if not text:
                        continue
                    vertices = (para.get("boundingBox") or {}).get("vertices") or []
                    xs = [max(0, min(page_w, int(v.get("x") or 0))) for v in vertices]
                    ys = [max(0, min(page_h, int(v.get("y") or 0))) for v in vertices]
                    if not xs or not ys:
                        continue
                    min_x, max_x = min(xs), max(xs)
                    min_y, max_y = min(ys), max(ys)
                    conf = float(para.get("confidence") or block.get("confidence") or 0.9)
                    blocks.append(
                        DetectedBlock(
                            text=text[:240],
                            confidence=round(max(0.0, min(1.0, conf)), 2),
                            x=round(min_x / page_w, 4),
                            y=round(min_y / page_h, 4),
                            width=round(max(0.02, (max_x - min_x) / page_w), 4),
                            height=round(max(0.015, (max_y - min_y) / page_h), 4),
                        )
                    )
                    if len(blocks) >= 24:
                        return blocks, langs
        return blocks, langs

    @staticmethod
    def _fallback_blocks(
        fallback_text: str,
        *,
        configured: bool,
        degraded: bool,
        warning: str,
        latency_ms: int,
    ) -> CloudVisionResult:
        lines = [line.strip() for line in fallback_text.splitlines() if line.strip()][:8]
        blocks: list[DetectedBlock] = []
        if lines:
            step = 0.78 / max(1, len(lines))
            for idx, line in enumerate(lines):
                blocks.append(
                    DetectedBlock(
                        text=line[:200],
                        confidence=0.0,
                        x=0.08,
                        y=round(0.10 + idx * step, 4),
                        width=0.84,
                        height=round(max(0.035, step * 0.72), 4),
                    )
                )
        return CloudVisionResult(
            blocks=blocks,
            language_hints=[],
            provider="offline-layout-preview",
            configured=configured,
            is_mock=True,
            degraded=degraded,
            warning=warning,
            latency_ms=latency_ms,
        )


@lru_cache(maxsize=1)
def get_cloud_vision_service() -> CloudVisionService:
    return CloudVisionService()
