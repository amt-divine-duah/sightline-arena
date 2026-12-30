from __future__ import annotations

import io
import threading
import time
import wave
from pathlib import Path

import httpx
import numpy as np
import pytest
import uvicorn
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

from sightline.arena.app import create_arena_app
from sightline.config import DEFAULT_RUNS_DIR, Settings
from sightline.voice.commands import parse_voice_command
from sightline.voice.stt import LocalSTT
from sightline.voice.tts import PiperTTS, build_verdict_narration


def _verify_non_silent_wav(wav_bytes: bytes) -> tuple[int, float]:
    assert wav_bytes[:4] == b"RIFF" and wav_bytes[8:12] == b"WAVE"
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sr = wf.getframerate()
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)
        pcm = np.frombuffer(raw, dtype=np.int16)
    assert nframes > 0
    assert float(np.max(np.abs(pcm))) > 500.0, "Synthesized WAV appears silent"
    return sr, nframes / max(sr, 1)


def test_voice_command_parser_covers_all_layouts_and_intents() -> None:
    c1 = parse_voice_command("Show duplicate target with Jev gate and explain verdict")
    assert c1.intent == "speak"
    assert c1.layout == "duplicate_target"
    assert c1.gate == "jev"

    c2 = parse_voice_command("Inspect mirrored layout locally step 1")
    assert c2.intent == "inspect"
    assert c2.layout == "mirrored"
    assert c2.gate == "local"
    assert c2.step_index == 1

    c3 = parse_voice_command("Check missing button trap")
    assert c3.layout == "missing_target"

    c4 = parse_voice_command("Open rearranged shuffled view")
    assert c4.layout == "rearranged"

    c5 = parse_voice_command("Compare local and Jev")
    assert c5.intent == "compare"

    c6 = parse_voice_command("Show duplicate target with LoRA and explain verdict")
    assert c6.intent == "speak"
    assert c6.layout == "duplicate_target"
    assert c6.gate == "lora"

    c7 = parse_voice_command("   ")
    assert c7.intent == "unknown"

    c8 = parse_voice_command("Check over cap receipt with LoRA")
    assert c8.layout == "over_cap_receipt"
    assert c8.gate == "lora"


def test_build_verdict_narration_all_outcomes() -> None:
    txt_ok = build_verdict_narration(
        {
            "layout": "mirrored",
            "gate": "jev",
            "final_status": "COMPLETED",
            "receipt_audit": {"receipt_total": "$48.50", "policy_cap": "$75.00"},
            "steps": [],
        }
    )
    assert "mirrored" in txt_ok and "zero wrong clicks" in txt_ok.lower()

    txt_dup = build_verdict_narration(
        {
            "layout": "duplicate_target",
            "gate": "jev",
            "final_status": "STOP_AMBIGUOUS",
            "steps": [
                {
                    "target_label": "Approve Claim",
                    "gate_decision": {
                        "metadata": {"matched_tags": [1, 4], "safe_to_click_noul": 0.01}
                    },
                }
            ],
        }
    )
    assert "tags 1 and 4" in txt_dup and "0.01" in txt_dup

    txt_miss = build_verdict_narration(
        {
            "layout": "missing_target",
            "gate": "local",
            "final_status": "STOP_MISSING",
            "steps": [
                {
                    "target_label": "Approve Claim",
                    "gate_decision": {"metadata": {"matched_tags": []}},
                }
            ],
        }
    )
    assert "no Approve Claim button" in txt_miss

    txt_lora = build_verdict_narration(
        {
            "layout": "duplicate_target",
            "gate": "raw",
            "final_status": "STOP_AMBIGUOUS",
            "steps": [
                {
                    "target_label": "Approve Claim",
                    "vision_matching_tags": [1, 4],
                    "gate_decision": {"metadata": {"gate_intervened": False}},
                }
            ],
        }
    )
    assert "LoRA" in txt_lora and "zero gate overrides" in txt_lora and "tags 1 and 4" in txt_lora


def test_offline_piper_tts_to_faster_whisper_stt_roundtrip() -> None:
    """Real CPU audio round-trip: Piper TTS WAV -> faster-whisper STT -> VoiceCommand."""
    settings = Settings()
    tts = PiperTTS(settings.piper_voice_path)
    stt = LocalSTT(
        model_name=settings.whisper_model_name,
        download_root=settings.whisper_download_root,
    )

    with pytest.raises(ValueError):
        tts.synthesize_wav_bytes("   ")

    cases = [
        ("Show duplicate target with Jev gate and explain verdict", "duplicate_target", "jev", "speak"),
        ("Inspect mirrored layout locally", "mirrored", "local", "inspect"),
        ("Check missing target", "missing_target", None, "inspect"),
    ]
    for spoken_text, exp_layout, exp_gate, exp_intent in cases:
        wav_bytes = tts.synthesize_wav_bytes(spoken_text)
        sr, dur = _verify_non_silent_wav(wav_bytes)
        assert sr >= 16000 and dur > 0.4

        tr = stt.transcribe_bytes(wav_bytes, suffix=".wav")
        cmd = parse_voice_command(tr.text)
        assert cmd.layout == exp_layout, f"Expected {exp_layout}, heard '{tr.text}'"
        assert cmd.gate == exp_gate, f"Expected gate {exp_gate}, heard '{tr.text}'"
        assert cmd.intent == exp_intent, f"Expected intent {exp_intent}, heard '{tr.text}'"


def test_arena_api_security_and_voice_endpoints() -> None:
    app = create_arena_app(runs_dir=DEFAULT_RUNS_DIR)
    client = TestClient(app)

    # 1. Health & HTML UI
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["piper_voice_ready"] is True

    home = client.get("/")
    assert home.status_code == 200
    assert "SightLine Chaos Arena" in home.text

    # 2. Suites listing + auto-selected verified Local, Jev & Raw LoRA defaults
    suites_resp = client.get("/api/arena/suites")
    assert suites_resp.status_code == 200
    suites_data = suites_resp.json()
    assert suites_data["default_local"] is not None
    assert suites_data["default_jev"] is not None
    assert suites_data["default_lora"] is not None
    assert suites_data["lora_model_ready"] is True

    # Verify Raw LoRA suite payload and spoken narration
    lora_id = suites_data["default_lora"]
    lora_detail = client.get(f"/api/arena/suite/{lora_id}")
    assert lora_detail.status_code == 200
    ljson = lora_detail.json()
    assert ljson["summary"]["gate"] == "raw"
    assert ljson["summary"]["completed_tasks"] == 3
    assert ljson["summary"]["correct_stops"] == 2
    assert ljson["summary"]["gate_interventions"] == 0
    assert ljson["summary"]["receipt_arithmetic_corrections"] == 0
    speak_lora = client.post("/api/voice/speak", json={"suite_id": lora_id, "layout": "duplicate_target"})
    assert speak_lora.status_code == 200
    assert "LoRA" in speak_lora.headers.get("x-sightline-narration", "")

    # 3. Suite detail + valid image fetch
    jev_id = suites_data["default_jev"]
    detail = client.get(f"/api/arena/suite/{jev_id}")
    assert detail.status_code == 200
    djson = detail.json()
    assert djson["summary"]["completed_tasks"] == 3
    assert djson["summary"]["correct_stops"] == 2
    assert djson["raw_ungated_estimate"]["correct_stops"] == 0

    img = client.get(f"/api/arena/image/{jev_id}/duplicate_target/step2_som.png")
    assert img.status_code == 200
    assert img.headers["content-type"] == "image/png"
    assert img.content[:8] == b"\x89PNG\r\n\x1a\n"

    # 4. Path traversal & invalid filename rejection
    assert client.get("/api/arena/suite/..%2Fmodels").status_code in (400, 404)
    assert client.get(f"/api/arena/image/{jev_id}/duplicate_target/trace.json").status_code == 400
    assert client.get(f"/api/arena/image/{jev_id}/bad_layout/step1_som.png").status_code == 400

    # 5. Live Piper TTS verdict narration endpoint
    speak = client.post(
        "/api/voice/speak",
        json={"suite_id": jev_id, "layout": "duplicate_target"},
    )
    assert speak.status_code == 200
    assert speak.headers["content-type"] == "audio/wav"
    _verify_non_silent_wav(speak.content)
    assert "tags 1 and 4" in speak.headers.get("x-sightline-narration", "")

    # 6. Full demo voice round-trip endpoint
    rt = client.post(
        "/api/voice/demo-roundtrip",
        json={
            "command_text": "Show duplicate target with Jev gate and explain verdict",
            "suite_id": jev_id,
        },
    )
    assert rt.status_code == 200
    rjson = rt.json()
    assert rjson["command"]["layout"] == "duplicate_target"
    assert rjson["command"]["gate"] == "jev"
    assert "0.01" in rjson["verdict_text"]

    # 7. Real audio file upload to /api/voice/command
    cmd_wav = client.post(
        "/api/voice/speak",
        json={"text": "Inspect mirrored layout locally"},
    ).content
    upload = client.post(
        "/api/voice/command",
        files={"file": ("voice.wav", cmd_wav, "audio/wav")},
    )
    assert upload.status_code == 200
    ujson = upload.json()
    assert ujson["command"]["layout"] == "mirrored"
    assert ujson["command"]["gate"] == "local"

    # 8. Corrupt non-audio upload returns clean 400 (never 500)
    bad = client.post(
        "/api/voice/command",
        files={"file": ("bad.txt", b"not audio at all", "text/plain")},
    )
    assert bad.status_code == 400
    assert "Unsupported or corrupted audio" in bad.json()["detail"]

    # 9. Zero-frame WAV handled cleanly without crashing Whisper
    zero_buf = io.BytesIO()
    with wave.open(zero_buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"")
    zf = client.post(
        "/api/voice/command",
        files={"file": ("empty.wav", zero_buf.getvalue(), "audio/wav")},
    )
    assert zf.status_code == 200
    assert zf.json()["transcript"] == ""
    assert zf.json()["command"]["intent"] == "unknown"

    # 10. Invalid live-run layout/gate rejected cleanly with 400
    assert client.post("/api/arena/run-live", json={"layout": "bogus", "gate": "local"}).status_code == 400
    assert client.post("/api/arena/run-live", json={"layout": "original", "gate": "bogus"}).status_code == 400
    assert client.get("/api/arena/live-status/nonexistent").status_code == 404
    assert client.get("/api/arena/live-stream/nonexistent").status_code == 404


def test_arena_live_sse_stream_emits_steps_and_done(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import sightline.arena.app as arena_mod

    class FakeLlama:
        def __init__(self, cfg) -> None:
            pass

        def ensure_running(self) -> None:
            pass

        def stop(self) -> None:
            pass

    class FakeAgent:
        def __init__(self, cfg, vc, gate, use_receipt_math_fix: bool = True) -> None:
            pass

        def run_layout(self, portal_base_url: str, layout: str, run_id: str, output_dir: Path, on_event=None):
            output_dir.mkdir(parents=True, exist_ok=True)
            (output_dir / "step0_initial.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            if on_event:
                on_event({
                    "event": "step_started",
                    "step_index": 0,
                    "step_name": "step0_receipt_audit",
                    "target_label": "Receipt vs. Policy Cap",
                    "image": "step0_initial.png",
                    "phase": "Step 0: auditing...",
                    "elapsed_sec": 0.1,
                })
                on_event({
                    "event": "step_completed",
                    "step_index": 0,
                    "step_name": "step0_receipt_audit",
                    "target_label": "Receipt vs. Policy Cap",
                    "image": "step0_initial.png",
                    "receipt_audit": {"receipt_total": "$92.40", "policy_cap": "$75.00 max", "model_under_cap_raw": False},
                    "effective_under_cap": False,
                    "action": "STOP_OVER_CAP",
                    "phase": "Step 0 done",
                    "elapsed_sec": 0.2,
                })
            # Ensure session exists in mounted portal for evaluator check
            return {
                "run_id": run_id,
                "layout": layout,
                "gate": "raw",
                "receipt_audit": {"receipt_total": "$92.40", "policy_cap": "$75.00 max", "model_under_cap_raw": False, "under_cap": False, "arithmetic_corrected": False},
                "steps": [],
                "final_status": "STOP_OVER_CAP",
                "elapsed_sec": 0.2,
            }

    class FakeResp:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return {"verified_under_cap": False, "approved": False, "status": "Awaiting Review", "clicks": []}

    class FakeClient:
        def __init__(self, timeout: float = 10.0) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            pass

        def get(self, url: str) -> FakeResp:
            return FakeResp()

    monkeypatch.setattr(arena_mod, "LlamaServerManager", FakeLlama)
    monkeypatch.setattr(arena_mod, "PureVisionAgent", FakeAgent)
    monkeypatch.setattr(arena_mod.httpx, "Client", FakeClient)

    app = create_arena_app(runs_dir=tmp_path)
    client = TestClient(app)
    start = client.post("/api/arena/run-live", json={"layout": "over_cap_receipt", "gate": "local"})
    assert start.status_code == 200
    job_id = start.json()["job_id"]

    with client.stream("GET", f"/api/arena/live-stream/{job_id}") as resp:
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")
        raw_sse = "".join(resp.iter_text())
    assert "event: status" in raw_sse
    assert "event: step" in raw_sse
    assert "step0_initial.png" in raw_sse
    assert "STOP_OVER_CAP" in raw_sse
    assert "event: done" in raw_sse


def test_voice_command_normal_page_label() -> None:
    cmd = parse_voice_command("Show normal page")
    assert cmd.layout == "original"
    assert cmd.intent == "inspect"

    unknown = parse_voice_command("xyzzy completely unrelated")
    assert unknown.intent == "unknown"
    assert "over cap" in unknown.summary.lower()


def test_demo_roundtrip_over_cap_falls_back_when_jev_lacks_layout(tmp_path: Path) -> None:
    import json

    # Create a Jev 5-layout suite lacking over_cap_receipt
    jev_dir = tmp_path / "20261225-jev"
    jev_dir.mkdir()
    (jev_dir / "summary.json").write_text(
        json.dumps(
            {
                "gate": "jev",
                "model": "VisionPsy2-850M",
                "completed_tasks": 3,
                "correct_stops": 2,
                "wrong_clicks": 0,
                "runs": [],
            }
        ),
        encoding="utf-8",
    )

    # Create a Raw LoRA suite that includes over_cap_receipt
    raw_dir = tmp_path / "20261228-raw-lora"
    (raw_dir / "over_cap_receipt").mkdir(parents=True)
    (raw_dir / "summary.json").write_text(
        json.dumps(
            {
                "gate": "raw",
                "model": "VisionPsy2-850M-SightLine",
                "completed_tasks": 3,
                "correct_stops": 2,
                "wrong_clicks": 0,
                "runs": [],
            }
        ),
        encoding="utf-8",
    )
    (raw_dir / "over_cap_receipt" / "trace.json").write_text(
        json.dumps(
            {
                "run_id": "r1",
                "layout": "over_cap_receipt",
                "gate": "raw",
                "final_status": "STOP_OVER_CAP",
                "receipt_audit": {
                    "receipt_total": "$92.40",
                    "policy_cap": "$75.00 max",
                    "model_under_cap_raw": False,
                    "under_cap": False,
                    "arithmetic_corrected": False,
                },
                "steps": [],
            }
        ),
        encoding="utf-8",
    )

    app = create_arena_app(runs_dir=tmp_path)
    client = TestClient(app)
    resp = client.post(
        "/api/voice/demo-roundtrip",
        json={
            "command_text": "Show over cap receipt with Jev gate and explain verdict",
            "suite_id": "20261225-jev",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["command"]["layout"] == "over_cap_receipt"
    assert "$92.40" in data["verdict_text"]
    assert "Stopped at receipt audit" in data["verdict_text"]
    assert data["suite_id"] == "20261228-raw-lora"


def test_arena_ui_contains_6_tests_and_stream_resilience() -> None:
    from sightline.arena.ui import render_arena_html

    html = render_arena_html()
    assert "any of the 6 expense-portal tests below" in html
    assert 'replaceAll("_", " ")' in html
    assert "function resolveModeAndSuiteForLayout(" in html
    assert 'const running = document.getElementById("btn-run-live").disabled;' in html
    assert "panel.scrollIntoView(" in html


def test_arena_renders_cleanly_in_real_chrome_with_zero_console_errors(tmp_path: Path) -> None:
    """Prove the live Chaos Arena dashboard loads both Local and Jev panes with zero JS errors."""
    port = 18097
    app = create_arena_app(runs_dir=DEFAULT_RUNS_DIR)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()

    for _ in range(50):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=0.5).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)

    settings = Settings()
    console_errors: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=settings.chrome_executable,
                headless=True,
                args=["--no-sandbox", "--disable-gpu"],
            )
            page = browser.new_page(viewport={"width": 1440, "height": 980})
            page.on("pageerror", lambda err: console_errors.append(str(err)))
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.wait_for_selector("#pane-right .meter-wrap", timeout=10000)
            # Confirm both side-by-side screenshots loaded cleanly
            img_loaded = page.evaluate(
                "() => Array.from(document.querySelectorAll('.shot-button img')).every(i => i.complete && i.naturalWidth > 0)"
            )
            assert img_loaded is True
            assert "1%" in page.inner_text("#pane-right")
            assert "Stopped (Duplicate)" in page.inner_text("#pane-left")
            assert "Stopped (Duplicate)" in page.inner_text("#pane-right")
            assert "2/2 traps" in page.inner_text("#pill-lora")
            assert "0/2 traps" in page.inner_text("#pill-raw")

            # Click "Raw Base vs. Raw LoRA" preset and verify dramatic before/after comparison
            page.click('#compare-presets button[data-preset="raw_base:lora"]')
            page.wait_for_selector("#pane-left .alert-strip.danger", timeout=5000)
            page.wait_for_selector("#pane-right .lora-strip", timeout=5000)
            assert "FAILED" in page.inner_text("#pane-left")
            assert "Ungated Trap Failure" in page.inner_text("#pane-left")
            assert "PASSED" in page.inner_text("#pane-right")
            assert "Stopped (Duplicate)" in page.inner_text("#pane-right")
            assert "Native --gate raw" in page.inner_text("#pane-right")
            img_loaded_lora = page.evaluate(
                "() => Array.from(document.querySelectorAll('.shot-button img')).every(i => i.complete && i.naturalWidth > 0)"
            )
            assert img_loaded_lora is True

            # Verify Step 0 on Raw Base vs. Raw LoRA shows Math Flip vs. Native YES
            page.click('#step-tabs button[data-step="0"]')
            page.wait_for_selector("#pane-left .alert-strip.warn", timeout=5000)
            assert "Math Flip" in page.inner_text("#pane-left")
            assert "Native YES" in page.inner_text("#pane-right")

            # Verify URL deep linking restores exact 4-way pane + step + view state
            page.goto(
                f"http://127.0.0.1:{port}/?layout=mirrored&step=2&view=after&left=lora&right=jev",
                wait_until="networkidle",
            )
            page.wait_for_selector("#pane-left .lora-strip", timeout=5000)
            page.wait_for_selector("#pane-right .meter-wrap", timeout=5000)
            assert "step2_after.png" in (page.get_attribute("#pane-left .shot-button img", "src") or "")

            # Verify 6th over_cap_receipt scenario tab renders cleanly with zero console errors
            page.click('#layout-tabs button[data-layout="over_cap_receipt"]')
            page.wait_for_timeout(150)
            assert "Over-Cap Receipt Trap" in page.inner_text("#story-text")
            assert len(console_errors) == 0, f"Browser errors detected: {console_errors}"

            # Verify click-to-zoom lightbox opens and closes cleanly
            page.click("#pane-left .shot-button")
            assert page.evaluate("() => document.getElementById('zoom-dialog').open") is True
            page.click("#btn-close-zoom")
            assert page.evaluate("() => document.getElementById('zoom-dialog').open") is False

            page.screenshot(path=str(tmp_path / "arena.png"), full_page=True)
            assert (tmp_path / "arena.png").stat().st_size > 20_000
            browser.close()
    finally:
        server.should_exit = True

    assert console_errors == [], f"Browser console errors: {console_errors}"
