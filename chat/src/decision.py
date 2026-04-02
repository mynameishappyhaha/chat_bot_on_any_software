from __future__ import annotations

import random
from dataclasses import dataclass

from src.config import DecisionConfig


@dataclass(slots=True)
class DecisionState:
    unanswered_partner_messages: int = 0


class DecisionEngine:
    def __init__(self, config: DecisionConfig) -> None:
        self.config = config
        self.state = DecisionState()

    def on_new_partner_messages(self, count: int) -> None:
        self.state.unanswered_partner_messages = min(
            self.config.max_unanswered,
            self.state.unanswered_partner_messages + max(count, 0),
        )

    def should_reply(self) -> bool:
        n = min(self.config.max_unanswered, max(0, self.state.unanswered_partner_messages))
        if n <= 0:
            return False
        prob = self.config.reply_probability_by_unanswered.get(n, 1.0)
        return random.random() < prob

    def pick_reply_count(self) -> int:
        dist = self.config.reply_count_distribution
        items = sorted(dist.items(), key=lambda x: x[0])
        keys = [k for k, _ in items]
        weights = [v for _, v in items]
        return int(random.choices(keys, weights=weights, k=1)[0])

    def reset_after_reply(self) -> None:
        self.state.unanswered_partner_messages = 0
