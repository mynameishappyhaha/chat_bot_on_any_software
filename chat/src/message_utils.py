from __future__ import annotations

import re
import unicodedata
from typing import Any


def normalize_messages(raw_messages: list[dict[str, Any]]) -> list[dict[str, str]]:
    cleaned: list[dict[str, str]] = []
    for i, m in enumerate(raw_messages):
        sender = str(m.get("sender", "")).strip().lower()
        if sender not in {"me", "partner"}:
            continue
        text = str(m.get("text", "")).strip()
        if not text:
            continue
        idx = str(m.get("index", i))
        cleaned.append({"sender": sender, "text": text, "index": idx})
    return cleaned


def detect_new_messages(previous_visible_messages: list[str], current_visible_messages: list[str]) -> list[str]:
    if not previous_visible_messages:
        return []

    prev = previous_visible_messages
    cur = current_visible_messages
    max_overlap = min(len(prev), len(cur))

    overlap = 0
    for k in range(max_overlap, -1, -1):
        if prev[-k:] == cur[:k]:
            overlap = k
            break
    return cur[overlap:]


def normalize_text_for_compare(text: str) -> str:
    compact = re.sub(r"\s+", "", text or "")
    compact = compact.lower()
    return compact


def is_exact_same_message(a: str, b: str) -> bool:
    return normalize_text_for_compare(a) == normalize_text_for_compare(b)


def strip_punctuation(text: str) -> str:
    out_chars: list[str] = []
    for ch in text or "":
        if unicodedata.category(ch).startswith("P"):
            continue
        out_chars.append(ch)
    collapsed = "".join(out_chars)
    collapsed = re.sub(r"\s+", " ", collapsed).strip()
    return collapsed


def split_reply_text(text: str, chunks: int) -> list[str]:
    body = (text or "").strip()
    if not body:
        return []
    if chunks <= 1:
        return [body]

    parts = [p.strip() for p in re.split(r"(?<=[。！？!?；;\n])", body) if p.strip()]
    if len(parts) >= chunks:
        out = []
        base = len(parts) // chunks
        rem = len(parts) % chunks
        idx = 0
        for i in range(chunks):
            take = base + (1 if i < rem else 0)
            seg = "".join(parts[idx : idx + take]).strip()
            if seg:
                out.append(seg)
            idx += take
        return out

    avg_len = max(1, len(body) // chunks)
    out: list[str] = []
    start = 0
    for _ in range(chunks - 1):
        end = min(len(body), start + avg_len)
        if end <= start:
            break
        out.append(body[start:end].strip())
        start = end
    tail = body[start:].strip()
    if tail:
        out.append(tail)

    out = [x for x in out if x]
    return out if out else [body]
