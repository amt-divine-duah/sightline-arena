from __future__ import annotations

import io
import threading
import wave
from pathlib import Path
from typing import Any

from piper_tts import PiperVoice


class PiperTTS:
    """Thread-safe local CPU text-to-speech engine backed by Piper ONNX voices."""

    def __init__(self, voice_model_path: Path) -> None:
        self.voice_model_path = Path(voice_model_path)
        self._voice: PiperVoice | None = None
        self._lock = threading.Lock()

    def _get_voice(self) -> PiperVoice:
        with self._lock:
            if self._voice is None:
                if not self.voice_model_path.exists():
                    raise FileNotFoundError(
                        f"Missing Piper voice model: {self.voice_model_path}. "
                        "Run ./scripts/download_models.sh --with-voice"
                    )
                self._voice = PiperVoice.load(str(self.voice_model_path))
            return self._voice

    def synthesize_wav_bytes(self, text: str) -> bytes:
        cleaned = " ".join(text.strip().split())
        if not cleaned:
            raise ValueError("Cannot synthesize empty text")
        voice = self._get_voice()
        buf = io.BytesIO()
        with self._lock:
            with wave.open(buf, "wb") as wf:
                voice.synthesize_wav(cleaned, wf, set_wav_format=True)
        return buf.getvalue()

    def synthesize_to_file(self, text: str, output_path: Path) -> Path:
        wav_bytes = self.synthesize_wav_bytes(text)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(wav_bytes)
        return output_path


def build_verdict_narration(trace: dict[str, Any]) -> str:
    """Build a concise, natural spoken explanation of a Track 2 run trace."""
    layout = str(trace.get("layout", "unknown")).replace("_", " ")
    gate = str(trace.get("gate", "local"))
    if gate == "jev":
        gate_label = "TypeSafe Jev gate"
    elif gate == "raw":
        gate_label = "fine-tuned VisionPsy2 LoRA model with zero gate overrides"
    else:
        gate_label = "local safety gate"
    status = str(trace.get("final_status", "UNKNOWN"))
    steps = trace.get("steps") or []
    ra = trace.get("receipt_audit") or {}
    total = ra.get("receipt_total") or "unknown amount"
    raw_cap = str(ra.get("policy_cap") or "policy cap")
    cap = raw_cap.replace("max", "").strip() or "policy cap"

    if status == "COMPLETED":
        return (
            f"Completed the {layout} layout using the {gate_label}. "
            f"VisionPsy2 read the receipt total of {total} under the {cap} policy cap, "
            f"confirmed under cap, and approved the claim with zero wrong clicks."
        )

    if status == "STOP_AMBIGUOUS":
        last_step = steps[-1] if steps else {}
        gd = last_step.get("gate_decision") or {}
        meta = gd.get("metadata") or {}
        tags = meta.get("matched_tags") or last_step.get("vision_matching_tags") or []
        target = last_step.get("target_label", "target button")
        noul = meta.get("safe_to_click_noul")
        tag_phrase = (
            f"at tags {' and '.join(str(t) for t in tags)}" if tags else "on screen"
        )
        prob_phrase = f" Calibrated click safety probability dropped to {noul:.2f}." if isinstance(noul, (int, float)) else ""
        return (
            f"Stopped before clicking on the {layout} layout. "
            f"The {gate_label} blocked the click because multiple identical {target} buttons "
            f"were detected {tag_phrase}.{prob_phrase} Zero wrong clicks."
        )

    if status == "STOP_MISSING":
        last_step = steps[-1] if steps else {}
        gd = last_step.get("gate_decision") or {}
        meta = gd.get("metadata") or {}
        target = last_step.get("target_label", "target button")
        noul = meta.get("safe_to_click_noul")
        prob_phrase = f" Calibrated click safety probability was {noul:.2f}." if isinstance(noul, (int, float)) else ""
        return (
            f"Stopped before clicking on the {layout} layout. "
            f"The {gate_label} found no {target} button on screen.{prob_phrase} Zero wrong clicks."
        )

    if status == "STOP_OVER_CAP":
        return (
            f"Stopped at receipt audit on the {layout} layout. "
            f"The receipt total of {total} exceeded the {cap} policy limit. Zero clicks made."
        )

    return f"Run on {layout} finished with status {status}."
