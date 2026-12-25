from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

GateAction = Literal["CLICK", "STOP_MISSING", "STOP_AMBIGUOUS"]


@dataclass(frozen=True)
class VisualObservation:
    """Strictly pixel-derived observation emitted by VisionPsy2-850M (zero DOM)."""

    target_label: str
    step_goal: str
    receipt_summary: str
    detected_tags: dict[int, str]
    valid_tag_ids: list[int]
    model_raw_decision: str
    model_matching_tags: list[int]
    model_raw_text: str


@dataclass(frozen=True)
class GateDecision:
    action: GateAction
    tag: int | None
    confidence: float
    gate_name: str
    reason: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "tag": self.tag,
            "confidence": round(self.confidence, 4),
            "gate_name": self.gate_name,
            "reason": self.reason,
            "metadata": self.metadata,
        }


class SafetyGate(Protocol):
    name: str

    def decide(self, obs: VisualObservation) -> GateDecision: ...
