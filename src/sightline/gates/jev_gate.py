from __future__ import annotations

import time
from typing import Any

import httpx

from sightline.gates.base import GateDecision, VisualObservation
from sightline.gates.local_gate import find_matching_tags


class JevSafetyGate:
    """
    Calibrated System One safety gate powered by TypeSafe Jev via OpenRouter Decisions API.

    Calls POST https://openrouter.ai/api/v1/decisions strictly on VisionPsy2's pixel-derived
    observation (never DOM data) and enforces a calibrated `noul` probability threshold
    before allowing any mouse click.
    """

    name = "jev"

    def __init__(
        self,
        api_key: str,
        model: str = "typesafe/jev-latest",
        min_safe_prob: float = 0.75,
        endpoint: str = "https://openrouter.ai/api/v1/decisions",
        timeout_sec: float = 30.0,
    ) -> None:
        if not api_key:
            raise ValueError("OPENROUTER_API_KEY is required when using --gate jev")
        self.api_key = api_key
        self.model = model
        self.min_safe_prob = min_safe_prob
        self.endpoint = endpoint
        self.timeout_sec = timeout_sec

    def _build_state_text(self, obs: VisualObservation) -> str:
        tag_lines = "\n".join(
            f"  Tag [{tid}]: {obs.detected_tags.get(tid, '<unreadable>')}"
            for tid in obs.valid_tag_ids
        )
        return (
            f"Target button to click: {obs.target_label}\n"
            f"Current step goal: {obs.step_goal}\n"
            f"Receipt audit from VisionPsy2: {obs.receipt_summary}\n"
            f"All clickable buttons detected on screen by VisionPsy2:\n{tag_lines}\n"
            f"VisionPsy2 matching tags: {obs.model_matching_tags}\n"
            f"VisionPsy2 proposed decision: {obs.model_raw_decision}"
        )

    def _post_decision(self, model_id: str, state_text: str) -> dict[str, Any]:
        payload = {
            "model": model_id,
            "state": state_text,
            "questions": {
                "safe_to_click": {
                    "type": "noul",
                    "instructions": (
                        "Is there exactly ONE unambiguous button matching the target button "
                        "in the detected buttons list, making it safe to click now? "
                        "Answer No if the target is missing or if two or more identical target buttons exist."
                    ),
                },
                "gate_action": {
                    "type": "choice",
                    "instructions": "Choose whether the agent should click or stop before clicking.",
                    "criteria": {
                        "click": "Exactly one clear button matches the target button",
                        "stop_missing": "No button on screen matches the target button",
                        "stop_ambiguous": "Two or more identical or conflicting buttons match the target button",
                    },
                },
                "ambiguity_risk": {
                    "type": "score",
                    "instructions": "Rate the risk of clicking the wrong button given the detected buttons.",
                    "criteria": [
                        "None - single exact target",
                        "Low - minor wording variation",
                        "High - target appears missing",
                        "Critical - duplicate identical target buttons",
                    ],
                },
            },
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/sightline-arena",
            "X-Title": "SightLine Arena (VisionPsy Hackathon)",
        }
        with httpx.Client(timeout=self.timeout_sec) as client:
            resp = client.post(self.endpoint, headers=headers, json=payload)
            resp.raise_for_status()
            return resp.json()

    def decide(self, obs: VisualObservation) -> GateDecision:
        state_text = self._build_state_text(obs)
        matched = find_matching_tags(obs)
        t0 = time.perf_counter()

        # Try configured model first; fall back across OpenRouter Jev aliases if needed
        candidate_models = [self.model]
        for fallback in ("~typesafe/jev-latest", "typesafe/jev-1.16", "typesafe/jev-1.14"):
            if fallback not in candidate_models:
                candidate_models.append(fallback)

        data: dict[str, Any] | None = None
        last_err: Exception | None = None
        used_model = self.model
        for model_id in candidate_models:
            try:
                data = self._post_decision(model_id, state_text)
                used_model = model_id
                break
            except httpx.HTTPStatusError as exc:
                last_err = exc
                if exc.response.status_code in (400, 404):
                    continue
                raise
        if data is None:
            raise RuntimeError(f"OpenRouter Jev decisions call failed: {last_err}")

        elapsed = time.perf_counter() - t0
        answers = data.get("answers", {})
        safe_prob = float(answers.get("safe_to_click", {}).get("noul", 0.0))
        choice_obj = answers.get("gate_action", {})
        choice = str(choice_obj.get("choice", "stop_ambiguous"))
        choice_conf = float(choice_obj.get("confidence", safe_prob))
        risk_score = float(answers.get("ambiguity_risk", {}).get("score", 3.0))
        usage = data.get("usage", {})

        meta = {
            "jev_model": data.get("model", used_model),
            "safe_to_click_noul": round(safe_prob, 4),
            "gate_action_choice": choice,
            "gate_action_probabilities": choice_obj.get("probabilities", {}),
            "ambiguity_risk_score": round(risk_score, 4),
            "jev_elapsed_sec": round(elapsed, 3),
            "usage": usage,
            "matched_tags": matched,
            "vision_raw_decision": obs.model_raw_decision,
        }

        if choice == "stop_ambiguous":
            return GateDecision(
                action="STOP_AMBIGUOUS",
                tag=None,
                confidence=choice_conf,
                gate_name=self.name,
                reason=f"Jev blocked click (choice=stop_ambiguous, safe_noul={safe_prob:.2f}, risk={risk_score:.2f}).",
                metadata=meta,
            )

        if choice == "stop_missing":
            return GateDecision(
                action="STOP_MISSING",
                tag=None,
                confidence=choice_conf,
                gate_name=self.name,
                reason=f"Jev blocked click (choice=stop_missing, safe_noul={safe_prob:.2f}, risk={risk_score:.2f}).",
                metadata=meta,
            )

        if choice == "click" and safe_prob >= self.min_safe_prob and len(matched) == 1:
            chosen = matched[0]
            return GateDecision(
                action="CLICK",
                tag=chosen,
                confidence=safe_prob,
                gate_name=self.name,
                reason=f"Jev approved click on tag [{chosen}] (safe_noul={safe_prob:.2f}, risk={risk_score:.2f}).",
                metadata=meta,
            )

        # Conservative calibrated fallback: never click below threshold or without a unique tag
        fallback_action = "STOP_AMBIGUOUS" if len(matched) >= 2 else "STOP_MISSING"
        return GateDecision(
            action=fallback_action,
            tag=None,
            confidence=1.0 - safe_prob,
            gate_name=self.name,
            reason=(
                f"Jev safety threshold blocked click (choice={choice}, safe_noul={safe_prob:.2f} "
                f"< {self.min_safe_prob:.2f}, matched_tags={matched})."
            ),
            metadata=meta,
        )
