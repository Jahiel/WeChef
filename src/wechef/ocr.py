"""Text on images, read locally with RapidOCR (PP-OCRv5, Latin alphabet): slideshow images at
sync, photos of recipe pages in the new-recipe wizard."""

import logging
import re
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

MIN_SCORE = 0.6  # below it, lines are mostly misread decorations and handwriting


class OcrError(Exception):
    pass


class RapidOcr:
    """One engine per process, built on first use. Its models (~13 MB) are downloaded once
    into `model_dir`, checksums verified by RapidOCR."""

    def __init__(self, model_dir: Path) -> None:
        self._model_dir = model_dir
        self._engine: Any = None
        self._lock = threading.Lock()

    def read(self, images: list[bytes]) -> list[str]:
        """Lines of text on `images`, in order, top to bottom; a line seen before is skipped."""
        lines: list[str] = []
        seen: set[str] = set()
        for image in images:
            for line in self._read_one(image):
                key = re.sub(r"\W+", "", line.casefold())
                if key and key not in seen:
                    seen.add(key)
                    lines.append(line)
        return lines

    def _read_one(self, image: bytes) -> list[str]:
        # shortcut: lines come in RapidOCR's top-to-bottom order, so two-column pages interleave;
        # sort by column if wizard scans of books turn out to need it.
        try:
            with self._lock:  # the engine is shared by the sync thread and web requests
                result = (self._engine or self._build())(image)
        except OcrError:
            raise
        except Exception as error:  # RapidOCR raises bare errors for unreadable images
            logger.warning("OCR failed: %s", type(error).__name__)
            raise OcrError("lecture du texte impossible") from None
        texts, scores = result.txts or (), result.scores or ()
        return [
            text.strip() for text, score in zip(texts, scores, strict=True) if score >= MIN_SCORE
        ]

    def _build(self) -> Any:
        # Imported here: numpy, OpenCV and ONNX Runtime cost ~100 MB, only paid when used.
        from rapidocr import LangDet, LangRec, ModelType, OCRVersion, RapidOCR

        self._model_dir.mkdir(parents=True, exist_ok=True)
        try:
            self._engine = RapidOCR(
                params={
                    "Global.log_level": "warning",
                    "Global.model_root_dir": str(self._model_dir),
                    "Det.ocr_version": OCRVersion.PPOCRV5,
                    "Det.model_type": ModelType.MOBILE,
                    "Det.lang_type": LangDet.CH,  # the detector finds text in any alphabet
                    "Rec.ocr_version": OCRVersion.PPOCRV5,
                    "Rec.model_type": ModelType.MOBILE,
                    "Rec.lang_type": LangRec.LATIN,
                }
            )
        except Exception as error:  # model download or checksum failure
            logger.warning("OCR engine not ready: %s", type(error).__name__)
            raise OcrError("lecture du texte indisponible") from None
        return self._engine
