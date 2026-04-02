from __future__ import annotations

from pathlib import Path

import imagehash
import pyautogui
from PIL import Image


class ScreenshotMonitor:
    def __init__(self, screenshot_dir: str, hash_threshold: int, logger) -> None:
        self.screenshot_dir = Path(screenshot_dir)
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        self.hash_threshold = int(hash_threshold)
        self.logger = logger
        self.latest_image_path: Path | None = None
        self.latest_hash: imagehash.ImageHash | None = None

    def capture(self, region: tuple[int, int, int, int]) -> Path:
        image = pyautogui.screenshot(region=region)
        new_path = self.screenshot_dir / "latest.png"
        image.save(new_path)
        return new_path

    def has_meaningful_change(self, image_path: Path) -> bool:
        with Image.open(image_path) as image:
            new_hash = imagehash.phash(image)

        if self.latest_hash is None:
            self.latest_hash = new_hash
            self.latest_image_path = image_path
            return True

        diff = self.latest_hash - new_hash
        changed = diff > self.hash_threshold
        self.logger.debug("Screenshot hash diff=%s threshold=%s changed=%s", diff, self.hash_threshold, changed)

        if changed:
            self.latest_hash = new_hash
            self.latest_image_path = image_path
        return changed
