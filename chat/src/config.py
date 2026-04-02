from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(slots=True)
class ApiConfig:
    api_key: str
    base_url: str
    model: str
    temperature: float = 0.7
    max_tokens: int = 1024
    timeout_seconds: int = 60
    max_retries: int = 3
    retry_backoff_seconds: float = 1.2


@dataclass(slots=True)
class RuntimeConfig:
    poll_interval_seconds: float = 2.0
    screenshot_dir: str = "runtime/screenshots"
    hash_threshold: int = 4
    startup_wait_seconds: float = 2.0
    is_test: bool = True


@dataclass(slots=True)
class DelayConfig:
    before_click_range: tuple[float, float] = (0.5, 1.5)
    before_paste_range: tuple[float, float] = (0.5, 2.0)
    before_send_range: tuple[float, float] = (0.5, 1.5)
    between_messages_range: tuple[float, float] = (1.5, 6.0)


@dataclass(slots=True)
class DecisionConfig:
    reply_probability_by_unanswered: dict[int, float] = field(
        default_factory=lambda: {1: 0.75, 2: 0.8, 3: 0.85, 4: 0.9, 5: 1.0}
    )
    reply_count_distribution: dict[int, float] = field(
        default_factory=lambda: {1: 0.6, 2: 0.25, 3: 0.1, 4: 0.04, 5: 0.01}
    )
    max_unanswered: int = 5


@dataclass(slots=True)
class RagConfig:
    enabled: bool = True
    pdf_dir: str = "knowledge/pdf"
    markdown_dir: str = "knowledge/markdown"
    persist_dir: str = "runtime/chroma"
    collection_name: str = "chat_knowledge"
    top_k: int = 4
    chunk_size: int = 700
    chunk_overlap: int = 120
    embedding_model_id: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_model_dir: str = "runtime/models/paraphrase-multilingual-MiniLM-L12-v2"
    allow_online_download: bool = False


@dataclass(slots=True)
class OcrConfig:
    enabled: bool = True
    min_confidence: float = 0.45
    min_text_length: int = 1
    line_join_max_gap: int = 32
    noise_keywords: list[str] = field(
        default_factory=lambda: ["发送", "输入", "聊天信息", "在线", "语音", "视频", "更多"]
    )
    debug_output: bool = True
    llm_echo_check_enabled: bool = True
    llm_echo_check_max_recent: int = 8
    llm_echo_check_min_len: int = 2


@dataclass(slots=True)
class LoggingConfig:
    level: str = "INFO"
    path: str = "runtime/logs/app.log"
    max_entries: int = 2000


@dataclass(slots=True)
class HotkeyConfig:
    emergency_stop: str = "f12"
    calibrate_input_box: str = "f1"
    calibrate_send_button: str = "f2"
    calibrate_chat_top_left: str = "f3"
    calibrate_chat_bottom_right: str = "f4"


@dataclass(slots=True)
class ProfileConfig:
    dir: str = "runtime/profiles"
    summary_file_ext: str = ".md"


@dataclass(slots=True)
class Config:
    minimax: ApiConfig
    runtime: RuntimeConfig = field(default_factory=RuntimeConfig)
    delays: DelayConfig = field(default_factory=DelayConfig)
    decision: DecisionConfig = field(default_factory=DecisionConfig)
    rag: RagConfig = field(default_factory=RagConfig)
    ocr: OcrConfig = field(default_factory=OcrConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    hotkey: HotkeyConfig = field(default_factory=HotkeyConfig)
    profile: ProfileConfig = field(default_factory=ProfileConfig)



def _as_tuple(value: Any, default: tuple[float, float]) -> tuple[float, float]:
    if isinstance(value, list) and len(value) == 2:
        return (float(value[0]), float(value[1]))
    if isinstance(value, tuple) and len(value) == 2:
        return (float(value[0]), float(value[1]))
    return default


def _merge_dict(default_obj: Any, data: dict[str, Any] | None) -> Any:
    if not data:
        return default_obj
    for key, value in data.items():
        if hasattr(default_obj, key):
            setattr(default_obj, key, value)
    return default_obj


def load_config(path: str | Path) -> Config:
    path = Path(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    minimax_raw = raw.get("minimax") or {}
    required = ["api_key", "base_url", "model"]
    missing = [k for k in required if not minimax_raw.get(k)]
    if missing:
        raise ValueError(f"Missing minimax config keys: {missing}")

    minimax = ApiConfig(
        **{k: minimax_raw[k] for k in required},
        temperature=float(minimax_raw.get("temperature", 0.7)),
        max_tokens=int(minimax_raw.get("max_tokens", 1024)),
        timeout_seconds=int(minimax_raw.get("timeout_seconds", 60)),
        max_retries=int(minimax_raw.get("max_retries", 3)),
        retry_backoff_seconds=float(minimax_raw.get("retry_backoff_seconds", 1.2)),
    )

    runtime = _merge_dict(RuntimeConfig(), raw.get("runtime"))
    delays = _merge_dict(DelayConfig(), raw.get("delays"))
    decision = _merge_dict(DecisionConfig(), raw.get("decision"))
    rag = _merge_dict(RagConfig(), raw.get("rag"))
    ocr = _merge_dict(OcrConfig(), raw.get("ocr"))
    logging_cfg = _merge_dict(LoggingConfig(), raw.get("logging"))
    hotkey = _merge_dict(HotkeyConfig(), raw.get("hotkey"))
    profile = _merge_dict(ProfileConfig(), raw.get("profile"))

    delays.before_click_range = _as_tuple(getattr(delays, "before_click_range", None), (0.5, 1.5))
    delays.before_paste_range = _as_tuple(getattr(delays, "before_paste_range", None), (0.5, 2.0))
    delays.before_send_range = _as_tuple(getattr(delays, "before_send_range", None), (0.5, 1.5))
    delays.between_messages_range = _as_tuple(getattr(delays, "between_messages_range", None), (1.5, 6.0))

    decision.reply_probability_by_unanswered = {
        int(k): float(v) for k, v in decision.reply_probability_by_unanswered.items()
    }
    decision.reply_count_distribution = {int(k): float(v) for k, v in decision.reply_count_distribution.items()}

    ocr.min_confidence = float(ocr.min_confidence)
    ocr.min_text_length = int(ocr.min_text_length)
    ocr.line_join_max_gap = int(ocr.line_join_max_gap)
    ocr.noise_keywords = [str(x) for x in ocr.noise_keywords]
    ocr.debug_output = bool(ocr.debug_output)
    ocr.llm_echo_check_enabled = bool(ocr.llm_echo_check_enabled)
    ocr.llm_echo_check_max_recent = int(ocr.llm_echo_check_max_recent)
    ocr.llm_echo_check_min_len = int(ocr.llm_echo_check_min_len)

    rag.top_k = int(rag.top_k)
    rag.chunk_size = int(rag.chunk_size)
    rag.chunk_overlap = int(rag.chunk_overlap)
    rag.allow_online_download = bool(rag.allow_online_download)

    return Config(
        minimax=minimax,
        runtime=runtime,
        delays=delays,
        decision=decision,
        rag=rag,
        ocr=ocr,
        logging=logging_cfg,
        hotkey=hotkey,
        profile=profile,
    )
