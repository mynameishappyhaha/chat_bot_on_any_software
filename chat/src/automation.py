from __future__ import annotations

import random
import time

import pyautogui
import pyperclip

from src.config import DelayConfig


class AutomationExecutor:
    def __init__(self, delays: DelayConfig, logger) -> None:
        self.delays = delays
        self.logger = logger

    @staticmethod
    def _sleep_range(low_high: tuple[float, float]) -> None:
        low, high = low_high
        time.sleep(random.uniform(low, high))

    def send_messages(
        self,
        input_box: tuple[int, int],
        send_button: tuple[int, int],
        replies: list[str],
        is_test: bool,
    ) -> None:
        if is_test:
            self.logger.info("[TEST MODE] Skip sending. Planned replies: %s", replies)
            return

        for idx, text in enumerate(replies):
            self._sleep_range(self.delays.before_click_range)
            pyautogui.click(*input_box)

            self._sleep_range(self.delays.before_paste_range)
            pyperclip.copy(text)
            pyautogui.hotkey("ctrl", "v")

            self._sleep_range(self.delays.before_send_range)
            pyautogui.click(*send_button)
            self.logger.info("Sent message %s/%s", idx + 1, len(replies))

            if idx < len(replies) - 1:
                self._sleep_range(self.delays.between_messages_range)
