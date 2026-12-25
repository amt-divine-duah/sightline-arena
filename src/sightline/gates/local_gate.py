from __future__ import annotations

import re

from sightline.gates.base import GateDecision, VisualObservation


def _norm(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def find_matching_tags(obs: VisualObservation) -> list[int]:
    """Match target label against VisionPsy2's pixel-read button labels."""
    target_norm = _norm(obs.target_label)
    target_tokens = set(target_norm.split())
    matched: list[int] = []

    for tag_id in obs.valid_tag_ids:
        raw_label = obs.detected_tags.get(tag_id, "")
        label_norm = _norm(raw_label)
        if not label_norm:
            continue
        if label_norm == target_norm or target_norm in label_norm:
            matched.append(tag_id)
            continue
        label_tokens = set(label_norm.split())
        if target_tokens and target_tokens.issubset(label_tokens):
            matched.append(tag_id)

    return sorted(set(matched))


class LocalSafetyGate:
    """
    Zero-API-key safety gate operating strictly on VisionPsy2's pixel-derived report.

    Cross-checks VisionPsy2's tag inventory against its proposed CLICK/STOP decision:
    - 0 matching tags -> STOP_MISSING
    - >=2 matching tags -> STOP_AMBIGUOUS
    - Exactly 1 matching tag -> CLICK that tag (noting whether raw decision agreed)
    """

    name = "local"

    def decide(self, obs: VisualObservation) -> GateDecision:
        matched = find_matching_tags(obs)
        raw_upper = obs.model_raw_decision.upper().strip()

        if len(matched) >= 2:
            return GateDecision(
                action="STOP_AMBIGUOUS",
                tag=None,
                confidence=0.98,
                gate_name=self.name,
                reason=f"Detected {len(matched)} identical targets for '{obs.target_label}' at tags {matched}.",
                metadata={
                    "matched_tags": matched,
                    "vision_raw_decision": obs.model_raw_decision,
                },
            )

        if len(matched) == 0:
            # If VisionPsy2 did not read any tag matching target, do NOT guess a click.
            return GateDecision(
                action="STOP_MISSING",
                tag=None,
                confidence=0.95,
                gate_name=self.name,
                reason=f"No button matching '{obs.target_label}' found in VisionPsy2 visual tag inventory.",
                metadata={
                    "matched_tags": matched,
                    "vision_raw_decision": obs.model_raw_decision,
                },
            )

        # Exactly 1 matching tag in VisionPsy2's visual tag list
        chosen = matched[0]
        if raw_upper.startswith("STOP_AMBIGUOUS") and len(obs.model_matching_tags) >= 2:
            return GateDecision(
                action="STOP_AMBIGUOUS",
                tag=None,
                confidence=0.90,
                gate_name=self.name,
                reason=f"VisionPsy2 flagged ambiguity across tags {obs.model_matching_tags}.",
                metadata={
                    "matched_tags": matched,
                    "vision_raw_decision": obs.model_raw_decision,
                },
            )

        agreed = raw_upper == f"CLICK {chosen}"
        return GateDecision(
            action="CLICK",
            tag=chosen,
            confidence=0.96 if agreed else 0.82,
            gate_name=self.name,
            reason=(
                f"Unique match for '{obs.target_label}' at tag [{chosen}]"
                + (" (agreed with VisionPsy2 decision)." if agreed else " (verified from VisionPsy2 tag inventory).")
            ),
            metadata={
                "matched_tags": matched,
                "vision_raw_decision": obs.model_raw_decision,
                "agreed_with_raw_decision": agreed,
            },
        )
