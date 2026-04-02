from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

import keyboard
from pynput import mouse

from src.config import HotkeyConfig


@dataclass(slots=True)
class CalibrationResult:
    input_box: tuple[int, int]
    send_button: tuple[int, int]
    chat_region: tuple[int, int, int, int]


class Calibrator:
    def __init__(self, logger, hotkey_config: HotkeyConfig) -> None:
        self.logger = logger
        self.hotkey = hotkey_config
        self._mouse = mouse.Controller()

    def calibrate(self) -> CalibrationResult:
        self.logger.info("进入热键标定模式，请把聊天窗口放在前台并保持不拖动。")

        input_box = self._capture_point("输入框", self.hotkey.calibrate_input_box)
        send_button = self._capture_point("发送按钮", self.hotkey.calibrate_send_button)
        top_left = self._capture_point("聊天区域左上角", self.hotkey.calibrate_chat_top_left)
        bottom_right = self._capture_point("聊天区域右下角", self.hotkey.calibrate_chat_bottom_right)

        left, right = sorted((top_left[0], bottom_right[0]))
        top, bottom = sorted((top_left[1], bottom_right[1]))

        result = CalibrationResult(
            input_box=input_box,
            send_button=send_button,
            chat_region=(left, top, right - left, bottom - top),
        )
        self.logger.info("标定完成: %s", result)
        return result

    def _capture_point(self, label: str, key_name: str) -> tuple[int, int]:
        target = key_name.lower()
        self.logger.info(
            "请把鼠标移到[%s]，按 [%s] 记录坐标；若热键被占用，可按 [ENTER] 记录；按 [ESC] 取消。",
            label,
            key_name.upper(),
        )

        last_tip = time.time()
        while True:
            event = keyboard.read_event(suppress=False)
            if event.event_type != "down":
                continue
            name = (event.name or "").lower()

            if name in {target, "enter"}:
                source = f"hotkey:{name}"
                return self._record_point(label, source)

            if name == "esc":
                raise KeyboardInterrupt("Calibration canceled by ESC")

            if time.time() - last_tip > 8:
                self.logger.info("仍在等待[%s]采点：[%s]/[ENTER]/[ESC]", label, key_name.upper())
                last_tip = time.time()

    def _record_point(self, label: str, source: str) -> tuple[int, int]:
        x, y = self._mouse.position
        point = (int(x), int(y))
        self.logger.info("已记录[%s]坐标: (%s, %s) via %s", label, point[0], point[1], source)
        time.sleep(0.12)
        return point


def wait_for_user_confirm(prompt: str, input_fn: Callable[[str], str] = input) -> str:
    return input_fn(prompt)
