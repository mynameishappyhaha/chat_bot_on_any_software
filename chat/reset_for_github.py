from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent

DEFAULT_CONFIG = """minimax:
  api_key: \"YOUR_MINIMAX_API_KEY\"
  base_url: \"https://api.minimax.chat/v1\"
  model: \"MINIMAX-M2.7\"
  temperature: 0.7
  max_tokens: 1024
  timeout_seconds: 60
  max_retries: 3
  retry_backoff_seconds: 1.2

runtime:
  poll_interval_seconds: 2.0
  screenshot_dir: \"runtime/screenshots\"
  hash_threshold: 4
  startup_wait_seconds: 2.0
  is_test: true

delays:
  before_click_range: [0.5, 1.5]
  before_paste_range: [0.5, 2.0]
  before_send_range: [0.5, 1.5]
  between_messages_range: [1.5, 6.0]

decision:
  reply_probability_by_unanswered:
    1: 0.75
    2: 0.80
    3: 0.85
    4: 0.90
    5: 1.00
  reply_count_distribution:
    1: 0.60
    2: 0.25
    3: 0.10
    4: 0.04
    5: 0.01
  max_unanswered: 5

rag:
  enabled: true
  pdf_dir: \"knowledge/pdf\"
  markdown_dir: \"knowledge/markdown\"
  persist_dir: \"runtime/chroma\"
  collection_name: \"chat_knowledge\"
  top_k: 4
  chunk_size: 700
  chunk_overlap: 120
  embedding_model_id: \"sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2\"
  embedding_model_dir: \"runtime/models/paraphrase-multilingual-MiniLM-L12-v2\"
  allow_online_download: false

ocr:
  enabled: true
  min_confidence: 0.45
  min_text_length: 1
  line_join_max_gap: 32
  noise_keywords: [\"发送\", \"输入\", \"聊天信息\", \"在线\", \"语音\", \"视频\", \"更多\"]
  debug_output: true
  llm_echo_check_enabled: true
  llm_echo_check_max_recent: 8
  llm_echo_check_min_len: 2

logging:
  level: \"INFO\"
  path: \"runtime/logs/app.log\"
  max_entries: 2000

hotkey:
  emergency_stop: \"f12\"
  calibrate_input_box: \"f1\"
  calibrate_send_button: \"f2\"
  calibrate_chat_top_left: \"f3\"
  calibrate_chat_bottom_right: \"f4\"

profile:
  dir: \"runtime/profiles\"
  summary_file_ext: \".md\"
"""

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"(?i)(api[_-]?key\s*[:=]\s*[\"\']?)[A-Za-z0-9_\-]{10,}([\"\']?)"),
]

TEXT_EXTS = {".py", ".yaml", ".yml", ".md", ".txt", ".ini", ".toml", ".json"}
SKIP_DIRS = {".git", ".venv", "venv", "env", "__pycache__", "runtime"}


def reset_config() -> None:
    (ROOT / "config.yaml").write_text(DEFAULT_CONFIG, encoding="utf-8")


def remove_runtime() -> None:
    runtime_dir = ROOT / "runtime"
    if runtime_dir.exists():
        shutil.rmtree(runtime_dir)


def remove_pycache() -> None:
    for d in ROOT.rglob("__pycache__"):
        if d.is_dir():
            shutil.rmtree(d, ignore_errors=True)


def scrub_secrets() -> int:
    changed = 0
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        if p.suffix.lower() not in TEXT_EXTS:
            continue
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.name == "reset_for_github.py":
            continue

        try:
            raw = p.read_text(encoding="utf-8")
        except Exception:
            continue

        new = raw
        for pat in SECRET_PATTERNS:
            new = pat.sub(lambda m: f"{m.group(1)}YOUR_API_KEY{m.group(2)}" if m.groups() else "YOUR_API_KEY", new)

        if new != raw:
            p.write_text(new, encoding="utf-8")
            changed += 1
    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset local/private data before pushing to GitHub")
    parser.add_argument("--yes", action="store_true", help="Run without confirmation")
    args = parser.parse_args()

    if not args.yes:
        answer = input("This will remove runtime data and sanitize secrets. Continue? (y/n): ").strip().lower()
        if answer != "y":
            print("Canceled.")
            return 0

    reset_config()
    remove_runtime()
    remove_pycache()
    changed_files = scrub_secrets()

    print("Done.")
    print("- Reset config.yaml to safe defaults")
    print("- Removed runtime/ and __pycache__")
    print(f"- Scrubbed potential secrets in {changed_files} file(s)")
    print("Now review git diff before push.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
