from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from sightline.portal.templates import LayoutMode

VoiceIntent = Literal["inspect", "speak", "compare", "unknown"]


@dataclass(frozen=True)
class VoiceCommand:
    intent: VoiceIntent
    layout: LayoutMode | None
    gate: Literal["local", "jev", "lora"] | None
    step_index: int | None
    raw_transcript: str
    summary: str

    def to_dict(self) -> dict[str, object]:
        return {
            "intent": self.intent,
            "layout": self.layout,
            "gate": self.gate,
            "step_index": self.step_index,
            "raw_transcript": self.raw_transcript,
            "summary": self.summary,
        }


def parse_voice_command(transcript: str) -> VoiceCommand:
    """Parse a spoken English command into a structured Chaos Arena action."""
    text = re.sub(r"[^a-z0-9\s]+", " ", transcript.lower())
    text = re.sub(r"\s+", " ", text).strip()

    if not text:
        return VoiceCommand(
            intent="unknown",
            layout=None,
            gate=None,
            step_index=None,
            raw_transcript=transcript,
            summary="No speech detected. Try saying 'show duplicate target with Jev gate'.",
        )

    # Detect layout
    layout: LayoutMode | None = None
    if any(k in text for k in ("over cap", "overcap", "exceed", "92")):
        layout = "over_cap_receipt"
    elif any(k in text for k in ("duplicate", "ambiguous", "two button", "identical", "double")):
        layout = "duplicate_target"
    elif any(k in text for k in ("missing", "absent", "no approve", "removed")):
        layout = "missing_target"
    elif any(k in text for k in ("mirror", "rtl", "flipped", "reversed")):
        layout = "mirrored"
    elif any(k in text for k in ("rearranged", "shuffled", "scrambled", "reordered", "grid")):
        layout = "rearranged"
    elif any(k in text for k in ("original", "default", "standard", "baseline", "normal")):
        layout = "original"

    # Detect gate / model mode preference
    gate: Literal["local", "jev", "lora"] | None = None
    if any(k in text for k in ("lora", "laura", "fine tuned", "finetuned", "raw model")):
        gate = "lora"
    elif any(k in text for k in ("jev", "jeff", "jeb", "gev", "openrouter", "typesafe", "calibrated")):
        gate = "jev"
    elif any(k in text for k in ("local", "offline")):
        gate = "local"

    # Detect optional step focus
    step_index: int | None = None
    if "step 0" in text or "receipt" in text:
        step_index = 0
    elif "step 1" in text or "step one" in text or "confirm" in text:
        step_index = 1
    elif "step 2" in text or "step two" in text or "approve" in text:
        step_index = 2

    # Detect intent
    if any(k in text for k in ("speak", "explain", "read", "narrate", "verdict", "why did")):
        intent: VoiceIntent = "speak"
        summary = f"Narrate verdict for {layout or 'active layout'}" + (
            f" ({gate} gate)" if gate else ""
        )
    elif "compare" in text and layout is None:
        intent = "compare"
        summary = "Compare Local Safety Gate vs. TypeSafe Jev Gate side by side"
    elif layout is not None or gate is not None or step_index is not None:
        intent = "inspect"
        parts = []
        if layout:
            parts.append(f"layout={layout}")
        if gate:
            parts.append(f"gate={gate}")
        if step_index is not None:
            parts.append(f"step={step_index}")
        summary = "Focus Arena on " + ", ".join(parts)
    else:
        intent = "unknown"
        summary = f"Unrecognized command: '{transcript.strip()}'. Mention a layout (original, mirrored, rearranged, missing, duplicate, over cap) or say 'speak verdict'."

    return VoiceCommand(
        intent=intent,
        layout=layout,
        gate=gate,
        step_index=step_index,
        raw_transcript=transcript,
        summary=summary,
    )
