from __future__ import annotations

import time
from dataclasses import dataclass, field

from src.automation import AutomationExecutor
from src.calibration import Calibrator, wait_for_user_confirm
from src.config import Config
from src.decision import DecisionEngine
from src.hotkey import EmergencyStop
from src.llm import MiniMaxClient
from src.logger import setup_logger
from src.message_utils import detect_new_messages, is_exact_same_message, split_reply_text, strip_punctuation
from src.ocr_parser import OcrMessageParser
from src.profile_store import ProfileMemoryStore
from src.rag import RagStore
from src.screenshot import ScreenshotMonitor


@dataclass(slots=True)
class RuntimeState:
    running: bool = True
    initialized_baseline: bool = False
    saw_empty_before_baseline: bool = False


@dataclass(slots=True)
class ReplyState:
    pending_partner_queue: list[str] = field(default_factory=list)
    recent_sent_messages: list[str] = field(default_factory=list)


class ChatAutomationAgent:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.logger = setup_logger(config.logging)

        self.llm_client = MiniMaxClient(config.minimax, self.logger)
        self.ocr_parser = OcrMessageParser(config.ocr, self.logger)
        self.decision_engine = DecisionEngine(config.decision)
        self.automation = AutomationExecutor(config.delays, self.logger)
        self.screenshot_monitor = ScreenshotMonitor(
            screenshot_dir=config.runtime.screenshot_dir,
            hash_threshold=config.runtime.hash_threshold,
            logger=self.logger,
        )
        self.profile_store = ProfileMemoryStore(config.profile)
        self.rag = RagStore(config.rag, self.logger)
        self.hotkey = EmergencyStop(config.hotkey.emergency_stop, self.logger)

        self.runtime = RuntimeState()
        self.reply_state = ReplyState()
        self.conversation_history: list[dict[str, str]] = []
        self.previous_visible_messages: list[str] = []
        self.partner_username = ""
        self.partner_profile_summary = ""
        self.calibration = None
        self.start_last_is_me = True

    def run(self) -> None:
        self.logger.info("Starting chat automation agent")
        self.logger.info("Step 1/6: waiting for target username input")
        self.partner_username = wait_for_user_confirm("请输入本次对话目标用户名: ").strip()
        if not self.partner_username:
            raise ValueError("目标用户名不能为空")

        yn = wait_for_user_confirm("启动时聊天窗口最后一条是否是你发的? (y/n): ").strip().lower()
        self.start_last_is_me = yn == "y"
        self.logger.info("Startup option: last_visible_is_me=%s", self.start_last_is_me)

        self.logger.info("Step 2/6: loading profile memory for user=%s", self.partner_username)
        self.partner_profile_summary = self.profile_store.load_summary(self.partner_username)
        if self.partner_profile_summary:
            self.logger.info(
                "Loaded existing profile summary for user: %s (len=%s)",
                self.partner_username,
                len(self.partner_profile_summary),
            )
        else:
            self.logger.info("No existing profile summary for user: %s", self.partner_username)

        self.logger.info("Step 3/6: building or updating RAG index")
        self.rag.build_or_update()

        self.logger.info("Step 4/6: hotkey calibration (F1/F2/F3/F4 by default)")
        self.calibration = Calibrator(self.logger, self.config.hotkey).calibrate()

        self.logger.info("Step 5/6: registering emergency hotkey")
        self.hotkey.start()

        self.logger.info("Step 6/6: entering monitor loop")
        self.logger.info(
            "Initialization completed, monitoring loop starts in %.2f seconds. Press %s to stop.",
            self.config.runtime.startup_wait_seconds,
            self.config.hotkey.emergency_stop.upper(),
        )
        time.sleep(self.config.runtime.startup_wait_seconds)

        while self.runtime.running:
            if self.hotkey.is_stopped():
                self.stop("Emergency stop")
                break

            screenshot_path = self.screenshot_monitor.capture(self.calibration.chat_region)
            if not self.screenshot_monitor.has_meaningful_change(screenshot_path):
                self.logger.debug("No meaningful screenshot change, skip OCR")
                time.sleep(self.config.runtime.poll_interval_seconds)
                continue

            self.logger.info("Detected screenshot change, running OCR for full message list...")
            self._process_changed_screenshot(screenshot_path)
            time.sleep(self.config.runtime.poll_interval_seconds)

        self._flush_summary_on_exit()
        self.hotkey.stop()
        self.logger.info("Agent stopped")

    def stop(self, reason: str) -> None:
        self.logger.warning("Stopping agent: %s", reason)
        self.runtime.running = False

    def _process_changed_screenshot(self, screenshot_path) -> None:
        try:
            visible_messages = self.ocr_parser.extract_visible_messages(screenshot_path)
        except Exception as exc:  # noqa: BLE001
            self.logger.exception("OCR failed: %s", exc)
            return

        if not visible_messages:
            if not self.runtime.initialized_baseline:
                self.runtime.saw_empty_before_baseline = True
                self.logger.info("OCR is empty before baseline, waiting for first real message")
            else:
                self.logger.info("OCR parsed no visible messages this round")
            return

        self.logger.info("OCR extracted %s visible message blocks", len(visible_messages))

        seed_new_messages: list[str] = []
        if not self.runtime.initialized_baseline:
            self.previous_visible_messages = visible_messages
            self.runtime.initialized_baseline = True

            if self.runtime.saw_empty_before_baseline:
                seed_new_messages = visible_messages
                self.logger.info("Baseline initialized from prior-empty state; current visible messages treated as new")
            elif not self.start_last_is_me and visible_messages:
                seed_new_messages = [visible_messages[-1]]
                historical = visible_messages[:-1]
                for text in historical:
                    self.conversation_history.append({"sender": "partner", "text": text})
                self.logger.info("Startup option indicates last message is partner; enqueue last visible message")
            else:
                for text in visible_messages:
                    self.conversation_history.append({"sender": "partner", "text": text})
                self.logger.info("Baseline initialized, historical messages will not trigger reply")
                return

        if seed_new_messages:
            new_messages = seed_new_messages
        else:
            new_messages = detect_new_messages(self.previous_visible_messages, visible_messages)
            self.previous_visible_messages = visible_messages

        if not new_messages:
            self.logger.debug("No new visible messages detected")
            return

        partner_new_count = 0
        for text in new_messages:
            if self._is_message_from_me(text):
                self.logger.info("Detected self message echo from OCR, ignore as partner: %s", text)
                continue
            self.reply_state.pending_partner_queue.append(text)
            self.conversation_history.append({"sender": "partner", "text": text})
            partner_new_count += 1

        if partner_new_count == 0:
            self.logger.info("All new OCR messages treated as self echo, no partner update")
            return

        self.logger.info(
            "Partner queue appended %s messages, pending_queue_size=%s",
            partner_new_count,
            len(self.reply_state.pending_partner_queue),
        )
        self.decision_engine.on_new_partner_messages(partner_new_count)

        if not self.decision_engine.should_reply():
            self.logger.info(
                "Decision: skip reply this round (unanswered=%s, pending_queue_size=%s)",
                self.decision_engine.state.unanswered_partner_messages,
                len(self.reply_state.pending_partner_queue),
            )
            return

        if not self.reply_state.pending_partner_queue:
            self.logger.info("Decision says reply, but queue is empty; skip")
            return

        pending_text = "\n".join(self.reply_state.pending_partner_queue)
        split_count = self.decision_engine.pick_reply_count()
        self.logger.info(
            "Decision: reply now, split_count=%s, merged_partner_messages=%s",
            split_count,
            len(self.reply_state.pending_partner_queue),
        )

        rag_snippets = self.rag.retrieve(self.reply_state.pending_partner_queue[-1])
        self.logger.info("RAG returned %s snippets", len(rag_snippets))

        try:
            single_reply = self.llm_client.generate_single_reply(
                conversation=self.conversation_history,
                rag_snippets=rag_snippets,
                profile_summary=self.partner_profile_summary,
                pending_partner_message=pending_text,
            )
        except Exception as exc:  # noqa: BLE001
            self.logger.exception("Failed to generate single reply: %s", exc)
            return

        replies = split_reply_text(single_reply, split_count)
        replies = [strip_punctuation(x) for x in replies]
        replies = [x for x in replies if x]
        if not replies:
            self.logger.warning("Split reply result empty after punctuation strip, skip sending")
            return

        self.logger.info("Generated 1 reply and split into %s messages", len(replies))
        self.automation.send_messages(
            input_box=self.calibration.input_box,
            send_button=self.calibration.send_button,
            replies=replies,
            is_test=self.config.runtime.is_test,
        )

        for text in replies:
            self.conversation_history.append({"sender": "me", "text": text})
            self._remember_sent_message(text)

        self.reply_state.pending_partner_queue.clear()
        self.decision_engine.reset_after_reply()

    def _is_message_from_me(self, text: str) -> bool:
        target = (text or "").strip()
        if not target:
            return False

        recent = self.reply_state.recent_sent_messages[-12:]
        for sent in recent:
            if is_exact_same_message(target, sent):
                return True

        if (
            self.config.ocr.llm_echo_check_enabled
            and len(target) >= self.config.ocr.llm_echo_check_min_len
            and recent
        ):
            recent_subset = recent[-self.config.ocr.llm_echo_check_max_recent :]
            try:
                if self.llm_client.is_likely_ocr_echo(target, recent_subset):
                    self.logger.info("LLM echo-check marked as self echo: %s", target)
                    return True
            except Exception as exc:  # noqa: BLE001
                self.logger.warning("LLM echo-check exception ignored: %s", exc)

        return False

    def _remember_sent_message(self, text: str) -> None:
        body = (text or "").strip()
        if not body:
            return
        self.reply_state.recent_sent_messages.append(body)
        if len(self.reply_state.recent_sent_messages) > 30:
            self.reply_state.recent_sent_messages = self.reply_state.recent_sent_messages[-30:]

    def _flush_summary_on_exit(self) -> None:
        if not self.conversation_history:
            self.logger.info("No conversation history, skip summary flush")
            return
        try:
            self.logger.info("Summarizing conversation and writing profile memory...")
            summary = self.llm_client.summarize_conversation(self.conversation_history)
            if not summary:
                self.logger.warning("Summary output empty, skip saving")
                return
            path = self.profile_store.save_summary(self.partner_username, summary)
            self.logger.info("Saved profile summary to: %s", path)
        except Exception as exc:  # noqa: BLE001
            self.logger.exception("Failed to summarize conversation on exit: %s", exc)
