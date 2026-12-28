from __future__ import annotations

import io
import subprocess
import tempfile
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel


@dataclass(frozen=True)
class TranscriptResult:
    text: str
    language: str
    elapsed_sec: float
    backend: str

    def to_dict(self) -> dict[str, object]:
        return {
            "text": self.text,
            "language": self.language,
            "elapsed_sec": round(self.elapsed_sec, 3),
            "backend": self.backend,
        }


def decode_wav_to_16k_float32(wav_bytes: bytes) -> np.ndarray:
    """Decode PCM WAV bytes directly to 16 kHz mono float32 using stdlib wave + numpy."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sample_rate = wf.getframerate()
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)

    if sampwidth == 2:
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 4:
        audio = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    elif sampwidth == 1:
        audio = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes")

    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)

    if sample_rate != 16000 and audio.size > 0:
        target_len = max(1, int(round(audio.size * 16000.0 / sample_rate)))
        old_idx = np.linspace(0.0, 1.0, num=audio.size, endpoint=False)
        new_idx = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
        audio = np.interp(new_idx, old_idx, audio).astype(np.float32)

    return np.ascontiguousarray(audio, dtype=np.float32)


def _decode_audio_to_16k_float32(audio_path: Path) -> np.ndarray:
    data = audio_path.read_bytes()
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return decode_wav_to_16k_float32(data)

    # Fallback for non-WAV uploads (mp3, ogg, webm) via PyAV without deprecated kwargs
    import av

    resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=16000)
    chunks: list[np.ndarray] = []
    with av.open(str(audio_path), mode="r") as container:
        for frame in container.decode(audio=0):
            for out_frame in resampler.resample(frame):
                arr = out_frame.to_ndarray().reshape(-1)
                chunks.append(arr.astype(np.float32) / 32768.0)
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.ascontiguousarray(np.concatenate(chunks), dtype=np.float32)


class LocalSTT:
    """
    Local CPU speech-to-text engine.

    Uses faster-whisper (CTranslate2 int8, zero external binaries) by default,
    and automatically supports Tether's optional TranscribePsy2 CLI binary
    (`qvac-fabric-speech`) when SIGHTLINE_TRANSCRIBEPSY_BIN and
    SIGHTLINE_TRANSCRIBEPSY_MODEL are configured.
    """

    def __init__(
        self,
        model_name: str = "base.en",
        download_root: Path | None = None,
        transcribepsy_bin: str | None = None,
        transcribepsy_model: str | None = None,
    ) -> None:
        self.model_name = model_name
        self.download_root = download_root
        self.transcribepsy_bin = transcribepsy_bin
        self.transcribepsy_model = transcribepsy_model
        self._whisper: WhisperModel | None = None
        self._lock = threading.Lock()

    def _use_transcribepsy(self) -> bool:
        return bool(
            self.transcribepsy_bin
            and self.transcribepsy_model
            and Path(self.transcribepsy_bin).exists()
            and Path(self.transcribepsy_model).exists()
        )

    def _get_whisper(self) -> WhisperModel:
        with self._lock:
            if self._whisper is None:
                kwargs: dict[str, object] = {
                    "device": "cpu",
                    "compute_type": "int8",
                }
                if self.download_root is not None:
                    self.download_root.mkdir(parents=True, exist_ok=True)
                    kwargs["download_root"] = str(self.download_root)
                self._whisper = WhisperModel(self.model_name, **kwargs)  # type: ignore[arg-type]
            return self._whisper

    def transcribe_file(self, audio_path: Path) -> TranscriptResult:
        if not audio_path.exists():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")

        t0 = time.perf_counter()
        if self._use_transcribepsy():
            assert self.transcribepsy_bin and self.transcribepsy_model
            proc = subprocess.run(
                [
                    self.transcribepsy_bin,
                    "--model",
                    self.transcribepsy_model,
                    "--input",
                    str(audio_path),
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=60,
            )
            elapsed = time.perf_counter() - t0
            return TranscriptResult(
                text=proc.stdout.strip(),
                language="en",
                elapsed_sec=elapsed,
                backend="transcribepsy2",
            )

        waveform = _decode_audio_to_16k_float32(audio_path)
        if waveform.size == 0:
            return TranscriptResult(
                text="",
                language="en",
                elapsed_sec=time.perf_counter() - t0,
                backend=f"faster-whisper:{self.model_name}",
            )
        model = self._get_whisper()
        with self._lock:
            segments, info = model.transcribe(
                waveform,
                beam_size=1,
                vad_filter=False,
                initial_prompt=(
                    "SightLine Chaos Arena commands: original, mirrored, rearranged, "
                    "missing target, duplicate target, local gate, Jev gate, LoRA, fine-tuned, "
                    "TypeSafe, OpenRouter, VisionPsy2, explain verdict."
                ),
            )
            text = " ".join(seg.text.strip() for seg in segments).strip()
        elapsed = time.perf_counter() - t0
        return TranscriptResult(
            text=text,
            language=getattr(info, "language", "en") or "en",
            elapsed_sec=elapsed,
            backend=f"faster-whisper:{self.model_name}",
        )

    def transcribe_bytes(self, audio_bytes: bytes, suffix: str = ".wav") -> TranscriptResult:
        if not audio_bytes:
            raise ValueError("Audio payload is empty")
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
            tmp.write(audio_bytes)
            tmp.flush()
            return self.transcribe_file(Path(tmp.name))
