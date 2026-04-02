from __future__ import annotations

import threading

import keyboard


class EmergencyStop:
    def __init__(self, hotkey: str, logger) -> None:
        self.hotkey = hotkey
        self.logger = logger
        self._event = threading.Event()
        self._hook = None

    def start(self) -> None:
        self._hook = keyboard.add_hotkey(self.hotkey, self._trigger)
        self.logger.info("Emergency stop hotkey registered: %s", self.hotkey)

    def _trigger(self) -> None:
        self.logger.warning("Emergency stop hotkey triggered")
        self._event.set()

    def is_stopped(self) -> bool:
        return self._event.is_set()

    def stop(self) -> None:
        if self._hook is not None:
            keyboard.remove_hotkey(self._hook)
            self._hook = None
