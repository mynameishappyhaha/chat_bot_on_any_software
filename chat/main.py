import argparse
import signal
import sys

from src.agent import ChatAutomationAgent
from src.config import load_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Automation chat agent with MiniMax + RAG")
    parser.add_argument("--config", default="config.yaml", help="Path to config yaml")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    config = load_config(args.config)
    agent = ChatAutomationAgent(config)

    def _handle_signal(_sig, _frame):
        agent.stop("Signal interruption")

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    try:
        agent.run()
    except KeyboardInterrupt:
        agent.stop("Keyboard interrupt")
    except Exception as exc:  # noqa: BLE001
        agent.logger.exception("Fatal error: %s", exc)
        agent.stop("Fatal error")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
