from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel

from sightline.agent.runner import PureVisionAgent
from sightline.arena.ui import render_arena_html
from sightline.config import DEFAULT_RUNS_DIR, Settings
from sightline.evaluator.verify import (
    ALL_LAYOUTS,
    ALL_SUPPORTED_LAYOUTS,
    _estimate_ungated_vision_score,
    evaluate_run,
)
from sightline.gates.base import SafetyGate
from sightline.gates.jev_gate import JevSafetyGate
from sightline.gates.local_gate import LocalSafetyGate
from sightline.gates.raw_gate import RawVisionGate
from sightline.portal.app import create_portal_app
from sightline.portal.templates import LayoutMode
from sightline.vision.client import LlamaServerManager, VisionPsyClient
from sightline.voice.commands import parse_voice_command
from sightline.voice.stt import LocalSTT
from sightline.voice.tts import PiperTTS, build_verdict_narration

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_ALLOWED_IMAGES = frozenset(
    {
        "step0_initial.png",
        "step1_som.png",
        "step1_after.png",
        "step2_som.png",
        "step2_after.png",
    }
)
MAX_AUDIO_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


class SpeakRequest(BaseModel):
    text: str | None = None
    suite_id: str | None = None
    layout: str | None = None


class TextCommandRequest(BaseModel):
    text: str


class DemoRoundtripRequest(BaseModel):
    command_text: str = "Show duplicate target with Jev gate and explain verdict"
    suite_id: str | None = None


class LiveRunRequest(BaseModel):
    layout: str = "duplicate_target"
    gate: str = "local"


def _safe_suite_dir(runs_dir: Path, suite_id: str) -> Path:
    if not _SAFE_ID_RE.match(suite_id):
        raise HTTPException(status_code=400, detail="Invalid suite_id")
    candidate = (runs_dir / suite_id).resolve()
    root = runs_dir.resolve()
    if not candidate.is_relative_to(root) or not candidate.is_dir():
        raise HTTPException(status_code=404, detail=f"Suite not found: {suite_id}")
    return candidate


def list_verified_suites(runs_dir: Path) -> list[dict[str, Any]]:
    if not runs_dir.exists():
        return []
    items: list[dict[str, Any]] = []
    for entry in sorted(runs_dir.iterdir(), key=lambda p: p.name, reverse=True):
        summary_path = entry / "summary.json"
        if not entry.is_dir() or not summary_path.exists():
            continue
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        items.append(
            {
                "suite_id": entry.name,
                "gate": summary.get("gate", "unknown"),
                "model": summary.get("model", ""),
                "completed_tasks": summary.get("completed_tasks", 0),
                "completed_tasks_total": summary.get("completed_tasks_total", 3),
                "correct_stops": summary.get("correct_stops", 0),
                "correct_stops_total": summary.get("correct_stops_total", 2),
                "wrong_clicks": summary.get("wrong_clicks", 0),
                "gate_interventions": summary.get("gate_interventions", 0),
                "receipt_arithmetic_corrections": summary.get("receipt_arithmetic_corrections", 0),
                "total_elapsed_sec": summary.get("total_elapsed_sec", 0.0),
                "avg_elapsed_sec": summary.get("avg_elapsed_sec", 0.0),
            }
        )
    return items


def load_suite_payload(runs_dir: Path, suite_id: str) -> dict[str, Any]:
    suite_dir = _safe_suite_dir(runs_dir, suite_id)
    summary_path = suite_dir / "summary.json"
    if not summary_path.exists():
        raise HTTPException(status_code=404, detail=f"Suite has no summary.json: {suite_id}")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary_runs = list(summary.get("runs") or [])
    known_layouts = {r.get("layout") for r in summary_runs}
    traces: dict[str, Any] = {}
    for layout in ALL_SUPPORTED_LAYOUTS:
        tp = suite_dir / layout / "trace.json"
        if tp.exists():
            tr = json.loads(tp.read_text(encoding="utf-8"))
            traces[layout] = tr
            if layout not in known_layouts:
                ep = suite_dir / layout / "eval.json"
                if ep.exists():
                    summary_runs.append(json.loads(ep.read_text(encoding="utf-8")))
                else:
                    summary_runs.append(
                        evaluate_run(
                            layout,
                            tr,
                            {
                                "clicks": [],
                                "status": "Awaiting Review",
                                "verified_under_cap": False,
                                "approved": False,
                            },
                        )
                    )
                known_layouts.add(layout)
    summary_out = {**summary, "runs": summary_runs}
    raw_est = _estimate_ungated_vision_score(traces)
    return {
        "suite_id": suite_id,
        "summary": summary_out,
        "raw_ungated_estimate": raw_est,
        "traces": traces,
    }


def create_arena_app(
    runs_dir: Path | None = None,
    settings: Settings | None = None,
    tts: PiperTTS | None = None,
    stt: LocalSTT | None = None,
) -> FastAPI:
    cfg = settings or Settings()
    base_runs = runs_dir or DEFAULT_RUNS_DIR
    tts_engine = tts or PiperTTS(cfg.piper_voice_path)
    stt_engine = stt or LocalSTT(
        model_name=cfg.whisper_model_name,
        download_root=cfg.whisper_download_root,
        transcribepsy_bin=cfg.transcribepsy_bin,
        transcribepsy_model=cfg.transcribepsy_model,
    )

    live_lock = threading.Lock()
    live_jobs: dict[str, dict[str, Any]] = {}
    active_job_id: list[str | None] = [None]

    app = FastAPI(title="SightLine Chaos Arena")

    # Mount the fictional Northstar Expense Desk portal under /demo-portal for live layout inspection
    app.mount("/demo-portal", create_portal_app())

    @app.get("/health")
    def health() -> dict[str, Any]:
        lora_gguf = cfg.lm_model_path.parent / "VisionPsy2-850M-sightline-q8_0.gguf"
        return {
            "status": "ok",
            "runs_dir": str(base_runs),
            "piper_voice_ready": cfg.piper_voice_path.exists(),
            "lora_model_ready": lora_gguf.exists(),
            "stt_backend": "transcribepsy2" if stt_engine._use_transcribepsy() else f"faster-whisper:{cfg.whisper_model_name}",
            "jev_key_configured": bool(os.environ.get("OPENROUTER_API_KEY") or cfg.openrouter_api_key),
        }

    @app.get("/", response_class=HTMLResponse)
    def arena_home() -> HTMLResponse:
        return HTMLResponse(content=render_arena_html())

    @app.get("/favicon.ico")
    def favicon() -> Response:
        return Response(status_code=204)

    @app.get("/api/arena/suites")
    def get_suites() -> dict[str, Any]:
        suites = list_verified_suites(base_runs)
        default_local = next(
            (s["suite_id"] for s in suites if s["gate"] == "local" and s["completed_tasks"] == 3 and s["correct_stops"] == 2),
            next((s["suite_id"] for s in suites if s["gate"] == "local"), None),
        )
        default_jev = next(
            (s["suite_id"] for s in suites if s["gate"] == "jev" and s["completed_tasks"] == 3 and s["correct_stops"] == 2),
            next((s["suite_id"] for s in suites if s["gate"] == "jev"), None),
        )
        default_lora = next(
            (
                s["suite_id"]
                for s in suites
                if s["gate"] == "raw" and s["completed_tasks"] == 3 and s["correct_stops"] == 2
            ),
            next((s["suite_id"] for s in suites if s["gate"] == "raw"), None),
        )
        lora_gguf = cfg.lm_model_path.parent / "VisionPsy2-850M-sightline-q8_0.gguf"
        return {
            "suites": suites,
            "default_local": default_local,
            "default_jev": default_jev,
            "default_lora": default_lora,
            "lora_model_ready": lora_gguf.exists(),
            "jev_key_configured": bool(os.environ.get("OPENROUTER_API_KEY") or cfg.openrouter_api_key),
        }

    @app.get("/api/arena/suite/{suite_id}")
    def get_suite(suite_id: str) -> dict[str, Any]:
        return load_suite_payload(base_runs, suite_id)

    @app.get("/api/arena/image/{suite_id}/{layout}/{filename}")
    def get_run_image(suite_id: str, layout: str, filename: str) -> Response:
        if layout not in ALL_SUPPORTED_LAYOUTS:
            raise HTTPException(status_code=400, detail="Invalid layout")
        if filename not in _ALLOWED_IMAGES:
            raise HTTPException(status_code=400, detail="Invalid image filename")
        suite_dir = _safe_suite_dir(base_runs, suite_id)
        img_path = (suite_dir / layout / filename).resolve()
        if not img_path.is_relative_to(suite_dir) or not img_path.exists():
            raise HTTPException(status_code=404, detail="Screenshot not found")
        return Response(content=img_path.read_bytes(), media_type="image/png")

    @app.post("/api/arena/run-live")
    def start_live_run(req: LiveRunRequest, request: Request) -> dict[str, Any]:
        if req.layout not in ALL_SUPPORTED_LAYOUTS:
            raise HTTPException(status_code=400, detail=f"Invalid layout: {req.layout}")
        if req.gate not in ("local", "jev", "raw_lora"):
            raise HTTPException(status_code=400, detail=f"Invalid gate: {req.gate}")

        run_cfg = cfg
        gate_obj: SafetyGate
        if req.gate == "jev":
            api_key = os.environ.get("OPENROUTER_API_KEY") or cfg.openrouter_api_key
            if not api_key:
                raise HTTPException(
                    status_code=400,
                    detail="OPENROUTER_API_KEY is not set in this server environment. Switch to Offline Local Gate or Raw LoRA, or restart with OPENROUTER_API_KEY.",
                )
            gate_obj = JevSafetyGate(api_key=api_key, model=cfg.jev_model)
        elif req.gate == "raw_lora":
            lora_gguf = cfg.lm_model_path.parent / "VisionPsy2-850M-sightline-q8_0.gguf"
            if not lora_gguf.exists():
                raise HTTPException(
                    status_code=400,
                    detail="Fine-tuned LoRA GGUF not found in models/. Run ./scripts/download_models.sh --with-lora first.",
                )
            run_cfg = replace(cfg, lm_model_path=lora_gguf)
            gate_obj = RawVisionGate()
        else:
            gate_obj = LocalSafetyGate()

        model_display = "VisionPsy2-850M-SightLine (LoRA)" if req.gate == "raw_lora" else "VisionPsy2-850M"

        with live_lock:
            if active_job_id[0] is not None:
                raise HTTPException(
                    status_code=409,
                    detail="A live AI test is already running on CPU. Wait for it to finish before starting another.",
                )
            job_id = f"live-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
            active_job_id[0] = job_id
            initial_phase = f"Starting local {model_display} server..."
            live_jobs[job_id] = {
                "job_id": job_id,
                "suite_id": job_id,
                "layout": req.layout,
                "gate": req.gate,
                "status": "running",
                "phase": initial_phase,
                "started_at": time.time(),
                "elapsed_sec": 0.0,
                "events": [{"event": "status", "phase": initial_phase, "elapsed_sec": 0.0}],
                "trace": None,
                "evaluation": None,
                "verdict_text": None,
                "error": None,
            }

        # Use the server's actual local listening socket so SSH port-forwarding
        # (e.g. ssh -L 9000:127.0.0.1:8096) never breaks Playwright reaching /demo-portal
        server_info = request.scope.get("server")
        if server_info and len(server_info) >= 2 and server_info[0] not in ("testserver",):
            bind_host = "127.0.0.1" if server_info[0] in ("0.0.0.0", "::", "") else server_info[0]
            portal_base = f"http://{bind_host}:{server_info[1]}/demo-portal"
        else:
            portal_base = str(request.base_url).rstrip("/") + "/demo-portal"
        typed_layout: LayoutMode = req.layout  # type: ignore[assignment]

        def _record_event(ev: dict[str, Any]) -> None:
            payload_ev = dict(ev)
            img_name = payload_ev.get("image")
            if isinstance(img_name, str) and img_name in _ALLOWED_IMAGES:
                payload_ev["image_url"] = f"/api/arena/image/{job_id}/{req.layout}/{img_name}"
            with live_lock:
                job = live_jobs.get(job_id)
                if job is None:
                    return
                job["events"].append(payload_ev)
                if payload_ev.get("phase"):
                    job["phase"] = str(payload_ev["phase"])
                job["elapsed_sec"] = round(time.time() - job["started_at"], 1)

        def _worker() -> None:
            llama_mgr = LlamaServerManager(run_cfg)
            t0 = time.perf_counter()
            try:
                llama_mgr.ensure_running()
                ready_phase = (
                    f"{model_display} is inspecting screenshots on '{req.layout}'..."
                )
                with live_lock:
                    live_jobs[job_id]["phase"] = ready_phase
                    live_jobs[job_id]["events"].append(
                        {
                            "event": "status",
                            "phase": ready_phase,
                            "elapsed_sec": round(time.perf_counter() - t0, 2),
                        }
                    )
                vision_client = VisionPsyClient(run_cfg)
                agent = PureVisionAgent(
                    run_cfg,
                    vision_client,
                    gate_obj,
                    use_receipt_math_fix=(req.gate != "raw_lora"),
                )
                out_dir = base_runs / job_id / req.layout
                trace = agent.run_layout(
                    portal_base_url=portal_base,
                    layout=typed_layout,
                    run_id=job_id,
                    output_dir=out_dir,
                    on_event=_record_event,
                )
                with httpx.Client(timeout=10.0) as client:
                    st_resp = client.get(f"{portal_base}/api/session/{job_id}/state")
                    st_resp.raise_for_status()
                    portal_state = st_resp.json()
                ev = evaluate_run(req.layout, trace, portal_state)
                narration = build_verdict_narration(trace)
                with live_lock:
                    live_jobs[job_id].update(
                        {
                            "status": "completed",
                            "phase": "Done",
                            "elapsed_sec": round(time.perf_counter() - t0, 2),
                            "trace": trace,
                            "evaluation": ev,
                            "verdict_text": narration,
                        }
                    )
            except Exception as exc:
                with live_lock:
                    live_jobs[job_id].update(
                        {
                            "status": "failed",
                            "phase": "Failed",
                            "elapsed_sec": round(time.perf_counter() - t0, 2),
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    )
            finally:
                llama_mgr.stop()
                with live_lock:
                    if active_job_id[0] == job_id:
                        active_job_id[0] = None
                    # Cap in-memory job history to prevent unbounded growth
                    if len(live_jobs) > 25:
                        for old_id in list(live_jobs.keys())[:-25]:
                            if live_jobs[old_id].get("status") != "running":
                                live_jobs.pop(old_id, None)

        threading.Thread(target=_worker, daemon=True).start()
        return {"job_id": job_id, "status": "running", "layout": req.layout, "gate": req.gate}

    @app.get("/api/arena/live-status/{job_id}")
    def get_live_status(job_id: str) -> dict[str, Any]:
        with live_lock:
            job = live_jobs.get(job_id)
            if not job:
                raise HTTPException(status_code=404, detail=f"Live job not found: {job_id}")
            payload = dict(job)
            payload["events"] = list(job.get("events") or [])
            if payload["status"] == "running":
                payload["elapsed_sec"] = round(time.time() - payload["started_at"], 1)
            return payload

    @app.get("/api/arena/live-stream/{job_id}")
    async def stream_live_status(job_id: str, request: Request) -> StreamingResponse:
        with live_lock:
            if job_id not in live_jobs:
                raise HTTPException(status_code=404, detail=f"Live job not found: {job_id}")

        async def event_stream():
            cursor = 0
            last_ping = time.monotonic()
            while True:
                if await request.is_disconnected():
                    break
                batch: list[dict[str, Any]] = []
                done_event: tuple[str, dict[str, Any]] | None = None
                with live_lock:
                    job = live_jobs.get(job_id)
                    if job is None:
                        done_event = ("error", {"status": "failed", "error": "Live job expired"})
                    else:
                        evs = job.get("events") or []
                        if cursor < len(evs):
                            batch = [dict(e) for e in evs[cursor:]]
                            cursor = len(evs)
                        st = job.get("status")
                        if st == "completed" and cursor >= len(evs):
                            final_payload = dict(job)
                            final_payload.pop("events", None)
                            done_event = ("done", final_payload)
                        elif st == "failed" and cursor >= len(evs):
                            final_payload = dict(job)
                            final_payload.pop("events", None)
                            done_event = ("error", final_payload)
                for ev in batch:
                    ev_type = "step" if ev.get("event") in ("step_started", "step_completed") else "status"
                    yield f"event: {ev_type}\ndata: {json.dumps(ev)}\n\n"
                if done_event is not None:
                    name, payload = done_event
                    yield f"event: {name}\ndata: {json.dumps(payload)}\n\n"
                    break
                now = time.monotonic()
                if not batch and now - last_ping >= 10.0:
                    last_ping = now
                    yield ": ping\n\n"
                await asyncio.sleep(0.15)

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post("/api/voice/speak")
    def speak_verdict(req: SpeakRequest) -> Response:
        text = (req.text or "").strip()
        if not text:
            if not req.suite_id or not req.layout:
                raise HTTPException(status_code=400, detail="Provide either text or suite_id + layout")
            if req.layout not in ALL_SUPPORTED_LAYOUTS:
                raise HTTPException(status_code=400, detail="Invalid layout")
            payload = load_suite_payload(base_runs, req.suite_id)
            trace = payload["traces"].get(req.layout)
            if not trace:
                raise HTTPException(status_code=404, detail=f"Trace not found for layout: {req.layout}")
            text = build_verdict_narration(trace)
        wav = tts_engine.synthesize_wav_bytes(text)
        return Response(
            content=wav,
            media_type="audio/wav",
            headers={"X-Sightline-Narration": text.replace("\n", " ")[:400]},
        )

    @app.post("/api/voice/command-text")
    def voice_command_text(req: TextCommandRequest) -> dict[str, Any]:
        cmd = parse_voice_command(req.text)
        return {
            "transcript": req.text,
            "backend": "text",
            "elapsed_sec": 0.0,
            "command": cmd.to_dict(),
        }

    @app.post("/api/voice/command")
    async def voice_command_audio(file: UploadFile = File(...)) -> dict[str, Any]:
        audio_bytes = await file.read(MAX_AUDIO_UPLOAD_BYTES + 1)
        if len(audio_bytes) > MAX_AUDIO_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Audio upload exceeds 10 MB limit")
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Empty audio upload")
        suffix = Path(file.filename or "command.wav").suffix or ".wav"
        try:
            tr = stt_engine.transcribe_bytes(audio_bytes, suffix=suffix)
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported or corrupted audio file ({type(exc).__name__}). Please upload a valid WAV, MP3, or OGG recording.",
            ) from exc
        cmd = parse_voice_command(tr.text)
        return {
            "transcript": tr.text,
            "language": tr.language,
            "backend": tr.backend,
            "elapsed_sec": round(tr.elapsed_sec, 3),
            "command": cmd.to_dict(),
        }

    @app.post("/api/voice/demo-roundtrip")
    def voice_demo_roundtrip(req: DemoRoundtripRequest) -> dict[str, Any]:
        """
        Full offline voice loop proof:
        Piper TTS synthesizes a spoken command WAV -> Local STT transcribes the WAV ->
        Command parser extracts Arena layout/gate -> Piper builds spoken verdict text.
        """
        cmd_wav = tts_engine.synthesize_wav_bytes(req.command_text)
        tr = stt_engine.transcribe_bytes(cmd_wav, suffix=".wav")
        cmd = parse_voice_command(tr.text)

        verdict_text = cmd.summary
        suites = list_verified_suites(base_runs)
        target_suite_id = req.suite_id
        if not target_suite_id and suites:
            preferred_gate = "raw" if cmd.gate == "lora" else (cmd.gate or "jev")
            target_suite_id = next(
                (s["suite_id"] for s in suites if s["gate"] == preferred_gate and s["completed_tasks"] == 3),
                suites[0]["suite_id"],
            )
        if cmd.layout:
            candidate_ids: list[str] = []
            if target_suite_id:
                candidate_ids.append(target_suite_id)
            for pref in ("raw", "local"):
                for s in suites:
                    if s["gate"] == pref and s["suite_id"] not in candidate_ids:
                        candidate_ids.append(s["suite_id"])
            for s in suites:
                if s["suite_id"] not in candidate_ids:
                    candidate_ids.append(s["suite_id"])
            for cid in candidate_ids:
                try:
                    payload = load_suite_payload(base_runs, cid)
                except HTTPException:
                    continue
                trace = payload["traces"].get(cmd.layout)
                if trace:
                    verdict_text = build_verdict_narration(trace)
                    target_suite_id = cid
                    break

        return {
            "synthesized_command_text": req.command_text,
            "synthesized_wav_bytes": len(cmd_wav),
            "transcript": tr.text,
            "stt_backend": tr.backend,
            "stt_elapsed_sec": round(tr.elapsed_sec, 3),
            "command": cmd.to_dict(),
            "verdict_text": verdict_text,
            "suite_id": target_suite_id,
        }

    return app
