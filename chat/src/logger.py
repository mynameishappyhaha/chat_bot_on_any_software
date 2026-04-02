from __future__ import annotations

import logging
from pathlib import Path

from src.config import LoggingConfig


class EntryLimitedFileHandler(logging.FileHandler):
    def __init__(self, filename: str, max_entries: int, encoding: str = "utf-8") -> None:
        self.max_entries = max_entries
        file_path = Path(filename)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        super().__init__(filename, encoding=encoding)

    def emit(self, record: logging.LogRecord) -> None:
        super().emit(record)
        self._trim_if_needed()

    def _trim_if_needed(self) -> None:
        if self.max_entries <= 0:
            return
        try:
            with open(self.baseFilename, "r", encoding="utf-8") as f:
                lines = f.readlines()
            if len(lines) <= self.max_entries:
                return
            kept = lines[-self.max_entries :]
            with open(self.baseFilename, "w", encoding="utf-8") as f:
                f.writelines(kept)
        except OSError:
            return


def setup_logger(config: LoggingConfig) -> logging.Logger:
    logger = logging.getLogger("chat_agent")
    logger.setLevel(getattr(logging, config.level.upper(), logging.INFO))
    logger.handlers.clear()

    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    file_handler = EntryLimitedFileHandler(config.path, max_entries=int(config.max_entries))
    file_handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    logger.propagate = False
    return logger
