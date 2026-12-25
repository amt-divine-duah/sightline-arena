from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODELS_DIR = PROJECT_ROOT / "models"
DEFAULT_RUNS_DIR = PROJECT_ROOT / "runs"


@dataclass(frozen=True)
class Settings:
    lm_model_path: Path = DEFAULT_MODELS_DIR / "VisionPsy2-850M-q5_k_m-imat.gguf"
    mmproj_path: Path = DEFAULT_MODELS_DIR / "mmproj-VisionPsy2-850M-q8.gguf"
    llama_server_bin: str = os.environ.get(
        "SIGHTLINE_LLAMA_SERVER_BIN",
        str(Path.home() / ".local" / "bin" / "llama-server"),
    )
    llama_server_url: str = os.environ.get(
        "SIGHTLINE_LLAMA_SERVER_URL", "http://127.0.0.1:8081"
    )
    portal_host: str = "127.0.0.1"
    portal_port: int = 8095
    chrome_executable: str = os.environ.get(
        "SIGHTLINE_CHROME_BIN", "/usr/bin/google-chrome"
    )
    openrouter_api_key: str | None = os.environ.get("OPENROUTER_API_KEY") or None
    jev_model: str = os.environ.get("SIGHTLINE_JEV_MODEL", "typesafe/jev-latest")
    viewport_width: int = 1280
    viewport_height: int = 800
