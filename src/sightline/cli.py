from __future__ import annotations

import argparse
import json
import os
import threading
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import httpx
import uvicorn

from sightline.agent.runner import PureVisionAgent
from sightline.arena.app import create_arena_app, list_verified_suites, load_suite_payload
from sightline.config import DEFAULT_RUNS_DIR, PROJECT_ROOT, Settings
from sightline.evaluator.verify import (
    ALL_LAYOUTS,
    ALL_SUPPORTED_LAYOUTS,
    evaluate_run,
    render_comparison_markdown,
    verify_suite,
)
from sightline.gates.base import SafetyGate
from sightline.gates.jev_gate import JevSafetyGate
from sightline.gates.local_gate import LocalSafetyGate
from sightline.gates.raw_gate import RawVisionGate
from sightline.portal.app import create_portal_app
from sightline.portal.templates import LayoutMode
from sightline.training.synth_dataset import generate_synthetic_dataset
from sightline.vision.client import LlamaServerManager, VisionPsyClient
from sightline.voice.commands import parse_voice_command
from sightline.voice.stt import LocalSTT
from sightline.voice.tts import PiperTTS, build_verdict_narration


def _start_portal_in_thread(host: str, port: int) -> tuple[uvicorn.Server, threading.Thread]:
    app = create_portal_app()
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    url = f"http://{host}:{port}/health"
    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            r = httpx.get(url, timeout=1.0)
            if r.status_code == 200:
                return server, thread
        except Exception:
            time.sleep(0.2)
    raise RuntimeError(f"Portal server failed to start on {url}")


def _build_gate(gate_name: str, settings: Settings) -> SafetyGate:
    if gate_name == "raw":
        return RawVisionGate()
    if gate_name == "local":
        return LocalSafetyGate()
    if gate_name == "jev":
        api_key = os.environ.get("OPENROUTER_API_KEY") or settings.openrouter_api_key
        if not api_key:
            raise SystemExit("Error: --gate jev requires OPENROUTER_API_KEY in environment.")
        return JevSafetyGate(api_key=api_key, model=settings.jev_model)
    raise SystemExit(f"Unsupported gate: {gate_name}")


def cmd_serve(args: argparse.Namespace) -> None:
    settings = Settings()
    app = create_portal_app()
    uvicorn.run(app, host=args.host or settings.portal_host, port=args.port or settings.portal_port)


def cmd_eval(args: argparse.Namespace) -> None:
    settings = Settings()
    if args.model:
        settings = replace(settings, lm_model_path=Path(args.model))
    if args.lora:
        settings = replace(settings, lora_path=Path(args.lora))
    gate = _build_gate(args.gate, settings)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    tag_suffix = f"-{args.tag}" if args.tag else ""
    suite_id = f"{stamp}-{args.gate}{tag_suffix}"
    suite_dir = DEFAULT_RUNS_DIR / suite_id
    suite_dir.mkdir(parents=True, exist_ok=True)

    portal_server, _ = _start_portal_in_thread(settings.portal_host, settings.portal_port)
    portal_base = f"http://{settings.portal_host}:{settings.portal_port}"

    llama_mgr = LlamaServerManager(settings, threads=args.threads)
    try:
        print(
            f"[sightline] Ensuring VisionPsy2 llama-server at {settings.llama_server_url} "
            f"(model={settings.lm_model_path.name}, lora={settings.lora_path.name if settings.lora_path else 'none'})..."
        )
        llama_mgr.ensure_running()
        vision_client = VisionPsyClient(settings)
        agent = PureVisionAgent(
            settings,
            vision_client,
            gate,
            use_receipt_math_fix=not args.no_receipt_math_fix,
        )

        layouts: tuple[LayoutMode, ...] = (
            tuple(args.layouts) if args.layouts else ALL_LAYOUTS  # type: ignore[assignment]
        )
        invalid_layouts = [ly for ly in layouts if ly not in ALL_SUPPORTED_LAYOUTS]
        if invalid_layouts:
            raise SystemExit(
                f"Unsupported layout(s): {invalid_layouts}. Valid: {list(ALL_SUPPORTED_LAYOUTS)}"
            )

        for layout in layouts:
            run_id = f"{suite_id}-{layout}"
            print(f"[sightline] Running layout={layout} gate={args.gate}...")
            tr = agent.run_layout(
                portal_base_url=portal_base,
                layout=layout,
                run_id=run_id,
                output_dir=suite_dir / layout,
            )
            print(
                f"  -> status={tr['final_status']} elapsed={tr['elapsed_sec']}s "
                f"steps={len(tr['steps'])}"
            )
            with httpx.Client(timeout=10.0) as client:
                st_resp = client.get(f"{portal_base}/api/session/{run_id}/state")
                st_resp.raise_for_status()
                portal_state = st_resp.json()
            ev = evaluate_run(layout, tr, portal_state)
            (suite_dir / layout / "eval.json").write_text(
                json.dumps(ev, indent=2), encoding="utf-8"
            )
            print(
                f"  -> eval passed={ev['passed']} expected='{ev['expected']}' "
                f"portal_status={ev['portal_status']} wrong_clicks={ev['wrong_clicks']}"
            )

        if set(layouts) == set(ALL_LAYOUTS):
            print("[sightline] Running separate evaluator verification...")
            model_desc = settings.lm_model_path.name
            if settings.lora_path:
                model_desc += f" + lora:{settings.lora_path.name}"
            summary = verify_suite(
                suite_dir=suite_dir,
                portal_base_url=portal_base,
                gate_name=args.gate,
                model_name=model_desc,
            )
            if args.write_root_results:
                (PROJECT_ROOT / "RESULTS.md").write_text(
                    (suite_dir / "RESULTS.md").read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
            print("\n=== SightLine Track 2 Summary ===")
            print(json.dumps(summary, indent=2))
            print(f"\nSaved full artifacts & RESULTS.md to: {suite_dir}")
    finally:
        llama_mgr.stop()
        portal_server.should_exit = True


def cmd_gen_dataset(args: argparse.Namespace) -> None:
    out_dir = Path(args.out_dir)
    zip_path = Path(args.zip_out) if args.zip_out else None
    print(
        f"[sightline] Generating synthetic LoRA dataset: "
        f"train={args.num_train}, val={args.num_val}, seed={args.seed}..."
    )
    manifest = generate_synthetic_dataset(
        output_dir=out_dir,
        num_train=args.num_train,
        num_val=args.num_val,
        seed=args.seed,
        zip_output=zip_path,
    )
    print(json.dumps(manifest, indent=2))


def cmd_compare(args: argparse.Namespace) -> None:
    local_dir = Path(args.local_dir)
    jev_dir = Path(args.jev_dir)
    lora_dir = Path(args.lora_dir) if args.lora_dir else None
    output_path = Path(args.output)
    md = render_comparison_markdown(
        local_suite_dir=local_dir,
        jev_suite_dir=jev_dir,
        assets_rel_prefix=args.assets_prefix,
        lora_suite_dir=lora_dir,
    )
    output_path.write_text(md, encoding="utf-8")
    print(f"[sightline] Wrote side-by-side comparison report to {output_path}")


def cmd_arena(args: argparse.Namespace) -> None:
    settings = Settings()
    app = create_arena_app(runs_dir=Path(args.runs_dir), settings=settings)
    host = args.host or settings.arena_host
    port = args.port or settings.arena_port
    print(f"[sightline] Starting Live Chaos Arena at http://{host}:{port}")
    uvicorn.run(app, host=host, port=port)


def cmd_voice_demo(args: argparse.Namespace) -> None:
    settings = Settings()
    tts = PiperTTS(settings.piper_voice_path)
    stt = LocalSTT(
        model_name=settings.whisper_model_name,
        download_root=settings.whisper_download_root,
        transcribepsy_bin=settings.transcribepsy_bin,
        transcribepsy_model=settings.transcribepsy_model,
    )
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cmd_wav_path = out_dir / "spoken_command.wav"
    tts.synthesize_to_file(args.command_text, cmd_wav_path)
    tr = stt.transcribe_file(cmd_wav_path)
    cmd = parse_voice_command(tr.text)

    verdict_text = cmd.summary
    suites = list_verified_suites(DEFAULT_RUNS_DIR)
    if suites and cmd.layout:
        preferred = "raw" if cmd.gate == "lora" else (cmd.gate or "jev")
        sid = next(
            (s["suite_id"] for s in suites if s["gate"] == preferred and s["completed_tasks"] == 3),
            suites[0]["suite_id"],
        )
        candidate_ids = [sid] + [s["suite_id"] for s in suites if s["suite_id"] != sid]
        for cid in candidate_ids:
            payload = load_suite_payload(DEFAULT_RUNS_DIR, cid)
            trace = payload["traces"].get(cmd.layout)
            if trace:
                verdict_text = build_verdict_narration(trace)
                break

    verdict_wav_path = out_dir / "spoken_verdict.wav"
    tts.synthesize_to_file(verdict_text, verdict_wav_path)
    print(
        json.dumps(
            {
                "input_command_text": args.command_text,
                "command_wav": str(cmd_wav_path),
                "transcript": tr.to_dict(),
                "parsed_command": cmd.to_dict(),
                "verdict_text": verdict_text,
                "verdict_wav": str(verdict_wav_path),
            },
            indent=2,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="sightline", description="SightLine Arena Track 2 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Run the Northstar Expense Desk demo portal")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8095)
    p_serve.set_defaults(func=cmd_serve)

    p_eval = sub.add_parser("eval", help="Run Track 2 pure-vision evaluation suite")
    p_eval.add_argument("--gate", choices=["raw", "local", "jev"], default="local")
    p_eval.add_argument("--model", default=None, help="Override path to VisionPsy2 GGUF model")
    p_eval.add_argument("--lora", default=None, help="Optional path to LoRA GGUF adapter")
    p_eval.add_argument("--tag", default=None, help="Optional label suffix for run directory")
    p_eval.add_argument(
        "--no-receipt-math-fix",
        action="store_true",
        help="Use VisionPsy2's raw UNDER_CAP YES/NO output without deterministic float comparison",
    )
    p_eval.add_argument("--threads", type=int, default=4)
    p_eval.add_argument("--layouts", nargs="*", default=None)
    p_eval.add_argument("--write-root-results", action="store_true")
    p_eval.set_defaults(func=cmd_eval)

    p_gen = sub.add_parser(
        "gen-dataset",
        help="Generate held-out-clean synthetic UI & receipt dataset for Colab LoRA fine-tuning",
    )
    p_gen.add_argument("--num-train", type=int, default=240)
    p_gen.add_argument("--num-val", type=int, default=40)
    p_gen.add_argument("--seed", type=int, default=42)
    p_gen.add_argument("--out-dir", default=str(PROJECT_ROOT / "data" / "synth_lora"))
    p_gen.add_argument("--zip-out", default=str(PROJECT_ROOT / "data" / "sightline_synth_dataset.zip"))
    p_gen.set_defaults(func=cmd_gen_dataset)

    p_cmp = sub.add_parser("compare", help="Generate side-by-side Local vs. Jev (and optional LoRA) RESULTS.md")
    p_cmp.add_argument("local_dir", help="Path to local gate run directory")
    p_cmp.add_argument("jev_dir", help="Path to Jev gate run directory")
    p_cmp.add_argument("--lora-dir", default=None, help="Optional path to raw LoRA run directory")
    p_cmp.add_argument("--output", default=str(PROJECT_ROOT / "RESULTS.md"))
    p_cmp.add_argument("--assets-prefix", default="assets/results")
    p_cmp.set_defaults(func=cmd_compare)

    p_arena = sub.add_parser("arena", help="Launch Live Chaos Arena web UI with voice loop")
    p_arena.add_argument("--host", default="127.0.0.1")
    p_arena.add_argument("--port", type=int, default=8096)
    p_arena.add_argument("--runs-dir", default=str(DEFAULT_RUNS_DIR))
    p_arena.set_defaults(func=cmd_arena)

    p_vdemo = sub.add_parser("voice-demo", help="Run offline Piper TTS -> local STT -> verdict TTS round-trip")
    p_vdemo.add_argument(
        "--command-text",
        default="Show duplicate target with Jev gate and explain verdict",
    )
    p_vdemo.add_argument("--out-dir", default=str(DEFAULT_RUNS_DIR / "voice-demo"))
    p_vdemo.set_defaults(func=cmd_voice_demo)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
