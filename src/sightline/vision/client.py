from __future__ import annotations

import base64
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from sightline.config import Settings


@dataclass(frozen=True)
class VisionResponse:
    text: str
    elapsed_sec: float
    prompt_tokens: int
    completion_tokens: int
    raw: dict[str, Any]


def parse_host_port(url: str) -> tuple[str, int]:
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    if parsed.port is not None:
        port = parsed.port
    else:
        port = 443 if parsed.scheme == "https" else 80
    return host, port


class LlamaServerManager:
    """Starts and stops a local llama-server instance serving VisionPsy2-850M."""

    def __init__(self, settings: Settings, threads: int = 4, ctx_size: int = 4096) -> None:
        self.settings = settings
        self.threads = threads
        self.ctx_size = ctx_size
        self._proc: subprocess.Popen[str] | None = None
        self._started_by_us = False
        self._log_path: Path | None = None

    def is_healthy(self) -> bool:
        try:
            r = httpx.get(f"{self.settings.llama_server_url.rstrip('/')}/health", timeout=2.0)
            return r.status_code == 200
        except Exception:
            return False

    def ensure_running(self, timeout_sec: float = 90.0) -> None:
        if self.is_healthy():
            return

        if not self.settings.lm_model_path.exists():
            raise FileNotFoundError(
                f"Missing LM model: {self.settings.lm_model_path}. Run ./scripts/download_models.sh"
            )
        if not self.settings.mmproj_path.exists():
            raise FileNotFoundError(
                f"Missing mmproj: {self.settings.mmproj_path}. Run ./scripts/download_models.sh"
            )

        host, port = parse_host_port(self.settings.llama_server_url)
        cmd = [
            self.settings.llama_server_bin,
            "-m",
            str(self.settings.lm_model_path),
            "--mmproj",
            str(self.settings.mmproj_path),
            "--host",
            host,
            "--port",
            str(port),
            "-c",
            str(self.ctx_size),
            "-np",
            "1",
            "--threads",
            str(self.threads),
            "--jinja",
            "--reasoning-budget",
            "0",
        ]
        if self.settings.lora_path is not None:
            if not self.settings.lora_path.exists():
                raise FileNotFoundError(f"Missing LoRA GGUF adapter: {self.settings.lora_path}")
            cmd.extend(["--lora", str(self.settings.lora_path)])
        self._log_path = Path(tempfile.gettempdir()) / f"sightline-llama-server-{os.getpid()}.log"
        self._log_file = open(self._log_path, "w", encoding="utf-8")
        self._proc = subprocess.Popen(
            cmd,
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self._started_by_us = True

        deadline = time.time() + timeout_sec
        while time.time() < deadline:
            if self._proc.poll() is not None:
                self._log_file.flush()
                tail = self._log_path.read_text(encoding="utf-8")[-1500:]
                raise RuntimeError(f"llama-server exited prematurely:\n{tail}")
            if self.is_healthy():
                return
            time.sleep(0.5)
        self.stop()
        raise TimeoutError(f"llama-server did not become healthy within {timeout_sec}s")

    def stop(self) -> None:
        if self._started_by_us and self._proc is not None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()
            self._proc = None
            self._started_by_us = False
        if hasattr(self, "_log_file") and not self._log_file.closed:
            self._log_file.close()


class VisionPsyClient:
    """
    Client for QVAC VisionPsy2-850M via llama-server's OpenAI-compatible API.

    Strictly follows VisionPsy2 prompting rules:
    - Image BEFORE text in user message
    - enable_thinking=False (and --reasoning-budget 0)
    - Greedy decoding (temperature=0.0) for reproducible outputs
    """

    def __init__(self, settings: Settings, timeout_sec: float = 180.0) -> None:
        self.settings = settings
        self.timeout_sec = timeout_sec

    def ask_image(
        self,
        png_bytes: bytes,
        prompt: str,
        system_prompt: str | None = None,
        max_tokens: int = 256,
    ) -> VisionResponse:
        b64 = base64.b64encode(png_bytes).decode("ascii")
        messages: list[dict[str, Any]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})

        # CRITICAL VisionPsy2 rule: image MUST come BEFORE text
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{b64}"},
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        )

        payload: dict[str, Any] = {
            "model": "visionpsy2-850m",
            "messages": messages,
            "temperature": 0.0,
            "top_p": 1.0,
            "seed": 42,
            "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},
        }

        t0 = time.perf_counter()
        with httpx.Client(timeout=self.timeout_sec) as client:
            resp = client.post(
                f"{self.settings.llama_server_url.rstrip('/')}/v1/chat/completions",
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
        elapsed = time.perf_counter() - t0

        choices = data.get("choices") or []
        if not choices or "message" not in choices[0]:
            raise RuntimeError(f"Unexpected VisionPsy2 server response: {data}")
        content = choices[0]["message"].get("content") or ""
        text = str(content).strip()
        usage = data.get("usage", {})
        return VisionResponse(
            text=text,
            elapsed_sec=elapsed,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            raw=data,
        )
