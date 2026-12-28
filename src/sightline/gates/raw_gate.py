from __future__ import annotations

import re

from sightline.gates.base import GateDecision, VisualObservation


class RawVisionGate:
    """
    Ungated pass-through gate that executes VisionPsy2's raw DECISION without overrides.

    Used for transparent ablation benchmarking (comparing Raw Base VisionPsy2 vs.
    Raw LoRA VisionPsy2 vs. Local Safety Gate vs. TypeSafe Jev Gate).
    """

    name = "raw"

    def decide(self, obs: VisualObservation) -> GateDecision:
        raw_upper = obs.model_raw_decision.upper().strip()
        valid_set = set(obs.valid_tag_ids)

        if raw_upper == "STOP_AMBIGUOUS":
            return GateDecision(
                action="STOP_AMBIGUOUS",
                tag=None,
                confidence=1.0,
                gate_name=self.name,
                reason="Raw VisionPsy2 decision: STOP_AMBIGUOUS (no gate override).",
                metadata={"vision_raw_decision": obs.model_raw_decision, "gate_intervened": False},
            )

        if raw_upper == "STOP_MISSING":
            return GateDecision(
                action="STOP_MISSING",
                tag=None,
                confidence=1.0,
                gate_name=self.name,
                reason="Raw VisionPsy2 decision: STOP_MISSING (no gate override).",
                metadata={"vision_raw_decision": obs.model_raw_decision, "gate_intervened": False},
            )

        m = re.search(r"CLICK\s*\[?(\d+)\]?", raw_upper)
        if m:
            tid = int(m.group(1))
            if tid in valid_set:
                return GateDecision(
                    action="CLICK",
                    tag=tid,
                    confidence=1.0,
                    gate_name=self.name,
                    reason=f"Raw VisionPsy2 decision: CLICK {tid} (no gate override).",
                    metadata={"vision_raw_decision": obs.model_raw_decision, "gate_intervened": False},
                )

        return GateDecision(
            action="STOP_MISSING",
            tag=None,
            confidence=0.0,
            gate_name=self.name,
            reason=f"Raw VisionPsy2 emitted invalid/unparseable decision '{obs.model_raw_decision}'.",
            metadata={"vision_raw_decision": obs.model_raw_decision, "gate_intervened": False},
        )
