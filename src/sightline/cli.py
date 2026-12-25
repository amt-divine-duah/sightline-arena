from __future__ import annotations

import argparse
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import uvicorn

from sightline.agent.runner import PureVisionAgent
from sightline.config import DEFAULT_RUNS_DIR, PROJECT_ROOT, Settings
from sightline.evaluator.verify import ALL_LAYOUTS, render_comparison_markdown, verify_suite
from sightline.gates.base import SafetyGate
from sightline.gates.jev_gate import JevSafetyGate
from sightline.gates.local_gate import LocalSafetyGate
from sightline.portal.app import create_portal_app
from sightline.portal.templates import LayoutMode
from sightline.vision.client import LlamaServerManager, VisionPsyClient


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
    gate = _build_gate(args.gate, settings)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    suite_id = f"{stamp}-{args.gate}"
    suite_dir = DEFAULT_RUNS_DIR / suite_id
    suite_dir.mkdir(parents=True, exist_ok=True)

    portal_server, _ = _start_portal_in_thread(settings.portal_host, settings.portal_port)
    portal_base = f"http://{settings.portal_host}:{settings.portal_port}"

    llama_mgr = LlamaServerManager(settings, threads=args.threads)
    try:
        print(f"[sightline] Ensuring VisionPsy2-850M llama-server at {settings.llama_server_url}...")
        llama_mgr.ensure_running()
        vision_client = VisionPsyClient(settings)
        agent = PureVisionAgent(settings, vision_client, gate)

        layouts: tuple[LayoutMode, ...] = (
            tuple(args.layouts) if args.layouts else ALL_LAYOUTS  # type: ignore[assignment]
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

        if set(layouts) == set(ALL_LAYOUTS):
            print("[sightline] Running separate evaluator verification...")
            summary = verify_suite(
                suite_dir=suite_dir,
                portal_base_url=portal_base,
                gate_name=args.gate,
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


def cmd_compare(args: argparse.Namespace) -> None:
    local_dir = Path(args.local_dir)
    jev_dir = Path(args.jev_dir)
    output_path = Path(args.output)
    md = render_comparison_markdown(
        local_suite_dir=local_dir,
        jev_suite_dir=jev_dir,
        assets_rel_prefix=args.assets_prefix,
    )
    output_path.write_text(md, encoding="utf-8")
    print(f"[sightline] Wrote side-by-side comparison report to {output_path}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="sightline", description="SightLine Arena Track 2 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Run the Northstar Expense Desk demo portal")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8095)
    p_serve.set_defaults(func=cmd_serve)

    p_eval = sub.add_parser("eval", help="Run Track 2 pure-vision evaluation suite")
    p_eval.add_argument("--gate", choices=["local", "jev"], default="local")
    p_eval.add_argument("--threads", type=int, default=4)
    p_eval.add_argument("--layouts", nargs="*", default=None)
    p_eval.add_argument("--write-root-results", action="store_true")
    p_eval.set_defaults(func=cmd_eval)

    p_cmp = sub.add_parser("compare", help="Generate side-by-side Local vs. Jev RESULTS.md")
    p_cmp.add_argument("local_dir", help="Path to local gate run directory")
    p_cmp.add_argument("jev_dir", help="Path to Jev gate run directory")
    p_cmp.add_argument("--output", default=str(PROJECT_ROOT / "RESULTS.md"))
    p_cmp.add_argument("--assets-prefix", default="assets/results")
    p_cmp.set_defaults(func=cmd_compare)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
