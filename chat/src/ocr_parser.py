from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageOps
from rapidocr_onnxruntime import RapidOCR

from src.config import OcrConfig


class OcrMessageParser:
    def __init__(self, config: OcrConfig, logger) -> None:
        self.config = config
        self.logger = logger
        self.engine = RapidOCR()

    def extract_visible_messages(self, image_path: Path) -> list[str]:
        if not self.config.enabled:
            return []

        with Image.open(image_path) as src:
            image = src.convert("RGB")

        prepared = self._preprocess(image)
        result, _ = self.engine(np.array(prepared))
        raw_items = result or []

        if self.config.debug_output:
            raw_preview = [str(item[1]).strip() for item in raw_items if len(item) >= 2 and str(item[1]).strip()]
            self.logger.info("OCR raw lines count=%s preview=%s", len(raw_preview), raw_preview[:30])

        rows: list[dict[str, float | str]] = []
        for item in raw_items:
            if len(item) < 3:
                continue
            box, text, score = item[0], str(item[1]).strip(), float(item[2])
            if score < self.config.min_confidence:
                continue
            if len(text) < self.config.min_text_length:
                continue
            if self._is_noise(text):
                continue
            y = float(sum(p[1] for p in box) / len(box))
            rows.append({"text": text, "y": y})

        if self.config.debug_output:
            filtered_preview = [str(r["text"]) for r in rows]
            self.logger.info("OCR filtered lines count=%s preview=%s", len(filtered_preview), filtered_preview[:30])

        if not rows:
            if self.config.debug_output:
                self.logger.info("OCR grouped messages count=0 preview=[]")
            return []

        rows.sort(key=lambda r: float(r["y"]))
        grouped = self._group_lines(rows)

        if self.config.debug_output:
            self.logger.info("OCR grouped messages count=%s preview=%s", len(grouped), grouped[:20])

        return grouped

    def _group_lines(self, rows: list[dict[str, float | str]]) -> list[str]:
        grouped: list[str] = []
        current: list[str] = []
        prev_y: float | None = None

        for row in rows:
            y = float(row["y"])
            text = str(row["text"])
            if prev_y is None or (y - prev_y) <= self.config.line_join_max_gap:
                current.append(text)
            else:
                message = "\n".join(current).strip()
                if message:
                    grouped.append(message)
                current = [text]
            prev_y = y

        if current:
            message = "\n".join(current).strip()
            if message:
                grouped.append(message)

        return grouped

    def _is_noise(self, text: str) -> bool:
        compact = re.sub(r"\s+", "", text)
        if not compact:
            return True
        if re.fullmatch(r"\d{1,2}:\d{2}", compact):
            return True
        for kw in self.config.noise_keywords:
            if kw and kw in compact:
                return True
        return False

    @staticmethod
    def _preprocess(image: Image.Image) -> Image.Image:
        gray = ImageOps.grayscale(image)
        contrast = ImageEnhance.Contrast(gray).enhance(1.8)
        sharp = ImageEnhance.Sharpness(contrast).enhance(1.5)
        return sharp
