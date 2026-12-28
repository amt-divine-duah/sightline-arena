from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODELS_DIR = PROJECT_ROOT / "models"
DEFAULT_RUNS_DIR = PROJECT_ROOT / "runs"


@dataclass(frozen=True)
class Settings:
    lm_model_path: Path = field(
        default_factory=lambda: Path(
            os.environ.get(
                "SIGHTLINE_LM_MODEL",
                str(DEFAULT_MODELS_DIR / "VisionPsy2-850M-q5_k_m-imat.gguf"),
            )
        )
    )
    mmproj_path: Path = field(
        default_factory=lambda: Path(
            os.environ.get(
                "SIGHTLINE_MMPROJ_MODEL",
                str(DEFAULT_MODELS_DIR / "mmproj-VisionPsy2-850M-q8.gguf"),
            )
        )
    )
    lora_path: Path | None = field(
        default_factory=lambda: (
            Path(os.environ["SIGHTLINE_LORA_PATH"])
            if os.environ.get("SIGHTLINE_LORA_PATH")
            else None
        )
    )
    llama_server_bin: str = field(
        default_factory=lambda: os.environ.get(
            "SIGHTLINE_LLAMA_SERVER_BIN",
            str(Path.home() / ".local" / "bin" / "llama-server"),
        )
    )
    llama_server_url: str = field(
        default_factory=lambda: os.environ.get(
            "SIGHTLINE_LLAMA_SERVER_URL", "http://127.0.0.1:8081"
        )
    )
    portal_host: str = "127.0.0.1"
    portal_port: int = 8095
    chrome_executable: str = field(
        default_factory=lambda: os.environ.get(
            "SIGHTLINE_CHROME_BIN", "/usr/bin/google-chrome"
        )
    )
    openrouter_api_key: str | None = field(
        default_factory=lambda: os.environ.get("OPENROUTER_API_KEY") or None
    )
    jev_model: str = field(
        default_factory=lambda: os.environ.get(
            "SIGHTLINE_JEV_MODEL", "typesafe/jev-latest"
        )
    )
    viewport_width: int = 1280
    viewport_height: int = 800
    piper_voice_path: Path = field(
        default_factory=lambda: Path(
            os.environ.get(
                "SIGHTLINE_PIPER_VOICE",
                str(DEFAULT_MODELS_DIR / "voice" / "en_US-lessac-medium.onnx"),
            )
        )
    )
    whisper_model_name: str = field(
        default_factory=lambda: os.environ.get("SIGHTLINE_WHISPER_MODEL", "base.en")
    )
    whisper_download_root: Path = field(
        default_factory=lambda: Path(
            os.environ.get(
                "SIGHTLINE_WHISPER_DIR",
                str(DEFAULT_MODELS_DIR / "voice" / "whisper"),
            )
        )
    )
    transcribepsy_bin: str | None = field(
        default_factory=lambda: os.environ.get("SIGHTLINE_TRANSCRIBEPSY_BIN") or None
    )
    transcribepsy_model: str | None = field(
        default_factory=lambda: os.environ.get("SIGHTLINE_TRANSCRIBEPSY_MODEL") or None
    )
    arena_host: str = "127.0.0.1"
    arena_port: int = 8096
