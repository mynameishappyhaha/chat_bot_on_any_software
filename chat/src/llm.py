from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path
from typing import Any

import requests

from src.config import ApiConfig


class MiniMaxClient:
    def __init__(self, config: ApiConfig, logger) -> None:
        self.config = config
        self.logger = logger
        self.session = requests.Session()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }

    def _chat(self, messages: list[dict[str, Any]], temperature: float | None = None, max_tokens: int | None = None) -> str:
        url = f"{self.config.base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature if temperature is None else temperature,
            "max_tokens": self.config.max_tokens if max_tokens is None else max_tokens,
        }
        self.logger.debug("MiniMax request payload keys=%s", list(payload.keys()))

        max_attempts = max(1, int(self.config.max_retries) + 1)
        backoff = max(0.1, float(self.config.retry_backoff_seconds))
        last_error: Exception | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                response = self.session.post(
                    url,
                    headers=self._headers(),
                    json=payload,
                    timeout=self.config.timeout_seconds,
                )
                response.raise_for_status()
                data = response.json()
                content = self._extract_content(data)
                if not content.strip():
                    raise ValueError(f"MiniMax returned empty content: {data}")
                return content
            except requests.HTTPError as exc:
                status = exc.response.status_code if exc.response is not None else None
                if status in {429, 500, 502, 503, 504, 529} and attempt < max_attempts:
                    wait_s = backoff * (2 ** (attempt - 1))
                    self.logger.warning(
                        "MiniMax HTTP %s on attempt %s/%s, retry in %.2fs",
                        status,
                        attempt,
                        max_attempts,
                        wait_s,
                    )
                    time.sleep(wait_s)
                    last_error = exc
                    continue
                raise
            except (requests.RequestException, ValueError) as exc:
                if attempt < max_attempts:
                    wait_s = backoff * (2 ** (attempt - 1))
                    self.logger.warning(
                        "MiniMax call failed on attempt %s/%s (%s), retry in %.2fs",
                        attempt,
                        max_attempts,
                        type(exc).__name__,
                        wait_s,
                    )
                    time.sleep(wait_s)
                    last_error = exc
                    continue
                raise

        if last_error is not None:
            raise last_error
        raise RuntimeError("MiniMax call failed unexpectedly")

    def generate_single_reply(
        self,
        conversation: list[dict[str, str]],
        rag_snippets: list[str],
        profile_summary: str,
        pending_partner_message: str,
    ) -> str:
        convo_text = "\n".join([f"[{m['sender']}] {m['text']}" for m in conversation[-20:]])
        rag_text = "\n\n".join([f"- {s}" for s in rag_snippets]) if rag_snippets else "- (none)"
        prompt = (
            "Write exactly one natural Chinese reply as plain user chat. "
            "Do not output analysis, thoughts, markdown, XML tags, or tool calls. "
            "Return strict JSON only: {\"reply\":\"...\"}.\n\n"
            "Known partner profile summary:\n"
            f"{profile_summary or '(none)'}\n\n"
            "Relevant reference knowledge (RAG):\n"
            f"{rag_text}\n\n"
            "New pending partner messages to answer now:\n"
            f"{pending_partner_message}\n\n"
            "Recent conversation:\n"
            f"{convo_text}"
        )
        messages = [
            {"role": "system", "content": "Output JSON only. Never include thinking traces."},
            {"role": "user", "content": prompt},
        ]
        content = self._chat(messages)
        try:
            parsed = self._extract_json(content)
            reply = str(parsed.get("reply", "")).strip()
            if reply:
                return reply
        except ValueError:
            pass

        fallback = self._extract_reply_fallback(content)
        if fallback:
            maybe = self._extract_reply_from_json_text(fallback)
            if maybe:
                return maybe
            self.logger.warning("LLM returned non-JSON; using fallback text extraction")
            return fallback
        raise ValueError("No valid reply generated")

    def is_likely_ocr_echo(self, ocr_text: str, recent_sent_messages: list[str]) -> bool:
        if not ocr_text.strip() or not recent_sent_messages:
            return False

        candidates = recent_sent_messages[-8:]
        prompt = (
            "Determine whether OCR text is the same as one of recent self-sent messages, "
            "considering ONLY OCR noise like typo, punctuation removal, spaces, emoji loss, line break split. "
            "Do NOT treat semantically similar but different wording as same. "
            "Return strict JSON only: {\"is_echo\":true|false}.\n\n"
            f"ocr_text: {ocr_text}\n"
            f"recent_sent_messages: {json.dumps(candidates, ensure_ascii=False)}"
        )
        messages = [
            {"role": "system", "content": "Output JSON only."},
            {"role": "user", "content": prompt},
        ]
        try:
            content = self._chat(messages, temperature=0.0, max_tokens=100)
            parsed = self._extract_json(content)
            return bool(parsed.get("is_echo", False))
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("LLM echo-check failed, fallback to False: %s", exc)
            return False

    def summarize_conversation(self, conversation: list[dict[str, str]]) -> str:
        if not conversation:
            return ""
        convo_text = "\n".join([f"[{m['sender']}] {m['text']}" for m in conversation])
        prompt = (
            "Summarize the partner's preferences, facts, topics, communication style, and useful follow-up cues "
            "for future chats. Write in Chinese bullet points. Keep only durable info, avoid temporary details."
            "\n\nConversation:\n"
            f"{convo_text}"
        )
        messages = [
            {"role": "system", "content": "You create concise long-term memory summaries."},
            {"role": "user", "content": prompt},
        ]
        return self._chat(messages, temperature=0.3, max_tokens=1200).strip()

    @staticmethod
    def _extract_content(data: dict[str, Any]) -> str:
        try:
            content = data["choices"][0]["message"]["content"]
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"Unexpected MiniMax response: {data}") from exc

        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, dict):
                    if item.get("type") == "text" and item.get("text"):
                        parts.append(str(item["text"]))
                    elif item.get("text"):
                        parts.append(str(item["text"]))
            return "\n".join(parts)
        return str(content)

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        raw = text.strip()
        if not raw:
            raise ValueError("LLM returned empty text, cannot parse JSON")

        if raw.startswith("```"):
            match = re.search(r"```(?:json)?\s*(\{[\s\S]*\})\s*```", raw)
            if match:
                raw = match.group(1).strip()

        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass

        match = re.search(r"(\{[\s\S]*\})", raw)
        if match:
            candidate = match.group(1).strip()
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                pass

        preview = raw[:300].replace("\n", " ")
        raise ValueError(f"LLM output is not valid JSON. preview={preview}")

    @staticmethod
    def _extract_reply_fallback(text: str) -> str:
        raw = text.strip()
        if not raw:
            return ""

        raw = re.sub(r"<think>[\s\S]*?</think>", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\[TOOL_CALL\][\s\S]*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"^\s*#.*$", "", raw, flags=re.MULTILINE)
        raw = re.sub(r"```[\s\S]*?```", "", raw)

        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if not lines:
            return ""

        candidates = [ln for ln in lines if len(ln) >= 2]
        if not candidates:
            return ""

        for ln in reversed(candidates):
            if re.search(r"[。！？!?]", ln) or len(ln) >= 6:
                return ln[:200]
        return candidates[-1][:200]

    @staticmethod
    def _extract_reply_from_json_text(text: str) -> str:
        raw = (text or "").strip()
        if not raw:
            return ""
        if not (raw.startswith("{") and raw.endswith("}")):
            return ""
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return ""
        value = str(data.get("reply", "")).strip()
        return value
