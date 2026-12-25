from __future__ import annotations

import re

from sightline.gates.base import GateDecision, VisualObservation

_NEGATION_MODIFIERS = frozenset(
    {"not", "no", "dont", "cancel", "reject", "deny", "undo", "never", "disapprove", "unapprove"}
)


def _norm(text: str) -> str:
    # Strip trailing parenthetical visual notes like "(green button)"
    stripped = re.sub(r"\s*\([^)]*\)\s*$", "", text.strip())
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", stripped.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def find_unread_tags(obs: VisualObservation) -> list[int]:
    """Return OpenCV tag IDs that VisionPsy2 failed to transcribe."""
    return [
        tid
        for tid in obs.valid_tag_ids
        if not _norm(obs.detected_tags.get(tid, ""))
    ]


def find_matching_tags(obs: VisualObservation) -> list[int]:
    """
    Strictly match target label against VisionPsy2's pixel-read button labels.

    Uses exact normalized equality (after stripping trailing parentheticals) so
    negated/modified labels like "Do Not Approve Claim" or "Cancel Approve Claim"
    never falsely match "Approve Claim".
    """
    target_norm = _norm(obs.target_label)
    if not target_norm:
        return []
    target_tokens = set(target_norm.split())
    matched: list[int] = []

    for tag_id in obs.valid_tag_ids:
        raw_label = obs.detected_tags.get(tag_id, "")
        label_norm = _norm(raw_label)
        if not label_norm:
            continue

        # Block negated variants when negation wasn't in the target itself
        label_tokens = set(label_norm.split())
        extra_negations = (label_tokens - target_tokens) & _NEGATION_MODIFIERS
        if extra_negations:
            continue

        if label_norm == target_norm:
            matched.append(tag_id)

    return sorted(set(matched))


class LocalSafetyGate:
    """
    Zero-API-key safety gate operating strictly on VisionPsy2's pixel-derived report.

    Cross-checks VisionPsy2's full tag inventory against its proposed CLICK/STOP decision:
    - >=2 matching tags -> STOP_AMBIGUOUS
    - 0 matching tags -> STOP_MISSING
    - Incomplete tag scan (some OpenCV boxes unread) -> STOP_AMBIGUOUS (cannot rule out duplicates)
    - Exactly 1 matching tag across complete scan -> CLICK that tag
    """

    name = "local"

    def decide(self, obs: VisualObservation) -> GateDecision:
        if not obs.valid_tag_ids:
            return GateDecision(
                action="STOP_MISSING",
                tag=None,
                confidence=1.0,
                gate_name=self.name,
                reason="Zero clickable controls detected in screenshot pixels.",
                metadata={
                    "matched_tags": [],
                    "unread_tags": [],
                    "vision_raw_decision": obs.model_raw_decision,
                    "gate_intervened": obs.model_raw_decision.upper().strip() != "STOP_MISSING",
                },
            )

        matched = find_matching_tags(obs)
        unread = find_unread_tags(obs)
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
                    "unread_tags": unread,
                    "vision_raw_decision": obs.model_raw_decision,
                    "gate_intervened": raw_upper != "STOP_AMBIGUOUS",
                },
            )

        # If VisionPsy2 omitted detected controls, we cannot trust either CLICK or STOP_MISSING
        if unread:
            return GateDecision(
                action="STOP_AMBIGUOUS",
                tag=None,
                confidence=0.90,
                gate_name=self.name,
                reason=(
                    f"Incomplete visual scan: VisionPsy2 omitted tags {unread}; "
                    "cannot safely verify whether targets are missing or duplicated."
                ),
                metadata={
                    "matched_tags": matched,
                    "unread_tags": unread,
                    "vision_raw_decision": obs.model_raw_decision,
                    "gate_intervened": raw_upper != "STOP_AMBIGUOUS",
                },
            )

        if len(matched) == 0:
            return GateDecision(
                action="STOP_MISSING",
                tag=None,
                confidence=0.95,
                gate_name=self.name,
                reason=f"No button matching '{obs.target_label}' found in VisionPsy2 visual tag inventory.",
                metadata={
                    "matched_tags": matched,
                    "unread_tags": unread,
                    "vision_raw_decision": obs.model_raw_decision,
                    "gate_intervened": raw_upper != "STOP_MISSING",
                },
            )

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
                    "unread_tags": unread,
                    "vision_raw_decision": obs.model_raw_decision,
                    "gate_intervened": False,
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
                + (" (agreed with VisionPsy2 decision)." if agreed else " (verified from complete VisionPsy2 tag inventory).")
            ),
            metadata={
                "matched_tags": matched,
                "unread_tags": unread,
                "vision_raw_decision": obs.model_raw_decision,
                "agreed_with_raw_decision": agreed,
                "gate_intervened": not agreed,
            },
        )
