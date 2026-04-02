from __future__ import annotations

import re
from pathlib import Path

from src.config import ProfileConfig


class ProfileMemoryStore:
    def __init__(self, config: ProfileConfig) -> None:
        self.dir = Path(config.dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ext = config.summary_file_ext if config.summary_file_ext.startswith(".") else f".{config.summary_file_ext}"

    @staticmethod
    def _safe_name(name: str) -> str:
        safe = re.sub(r"[\\/:*?\"<>|]", "_", name.strip())
        return safe or "unknown_user"

    def path_for_user(self, username: str) -> Path:
        return self.dir / f"{self._safe_name(username)}{self.ext}"

    def load_summary(self, username: str) -> str:
        path = self.path_for_user(username)
        if not path.exists():
            return ""
        raw = path.read_text(encoding="utf-8", errors="ignore")
        return self._sanitize_summary(raw)

    def save_summary(self, username: str, content: str) -> Path:
        path = self.path_for_user(username)
        path.write_text(content.strip() + "\n", encoding="utf-8")
        return path

    @staticmethod
    def _sanitize_summary(text: str) -> str:
        if not text:
            return ""

        cleaned = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE)
        cleaned = re.sub(r"\[TOOL_CALL\][\s\S]*", "", cleaned, flags=re.IGNORECASE)
        lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]

        kept: list[str] = []
        for ln in lines:
            if ln.startswith("#"):
                continue
            if len(ln) > 300:
                continue
            if re.search(r"[A-Za-z]{15,}", ln):
                continue
            kept.append(ln)

        result = "\n".join(kept).strip()
        return result[:2000]
