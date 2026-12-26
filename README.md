# SightLine Arena

Pure-vision, layout-proof computer-use agent, local voice loop, and Live Chaos Arena built for **VisionPsy Hackathon: Build Agents That See (Track 2: Computer Use)** using **QVAC VisionPsy2-850M** running locally on CPU via `llama.cpp`.

## Highlights

- **Zero DOM scraping, zero hidden page data, zero fixed coordinates.**
- **Pure-pixel Set-of-Mark (SoM):** OpenCV detects clickable controls from raw pixels (both filled and light bordered buttons) and places collision-free digit-only badges.
- **VisionPsy2-850M local visual reasoning:** Reads an embedded scanned receipt PNG (`$48.50` vs. `$75.00` policy cap), transcribes every numbered control from pixels, and decides whether to click or stop (`STOP_MISSING` / `STOP_AMBIGUOUS`).
- **Pluggable Safety Gate:**
  - `--gate local` (default, 100% offline, zero API keys): self-consistency check on VisionPsy2's visual observation.
  - `--gate jev` (optional, uses `OPENROUTER_API_KEY`): sends VisionPsy2's pixel-derived visual report to TypeSafe AI's **Jev** System One model (`POST https://openrouter.ai/api/v1/decisions`) for calibrated `noul` + `ambiguity_risk` click-vs-stop gating.
- **Live Chaos Arena UI + Offline Voice Loop:** Side-by-side Local vs. Jev dashboard (`uv run sightline arena`) with browser mic WAV capture, local CPU STT (`faster-whisper` `base.en` int8 by default, plus optional Tether `TranscribePsy2` CLI hook), and local **Piper TTS** spoken verdicts.
- **Strictly Separate Evaluator:** `src/sightline/evaluator/verify.py` verifies portal audit logs independently of `sightline.agent` (enforced by AST tests) and writes `RESULTS.md`.

## Quick Start

```bash
# 1. Install dependencies
uv sync --extra dev

# 2. Download VisionPsy2-850M GGUF + mmproj (~660 MB) and Piper voice (~61 MB)
./scripts/download_models.sh --with-voice

# 3. Run the 5-scenario Track 2 benchmark locally (zero API keys)
uv run sightline eval --gate local --write-root-results

# 4. Optional: benchmark TypeSafe Jev calibrated safety gate via OpenRouter
OPENROUTER_API_KEY=sk-or-... uv run sightline eval --gate jev

# 5. Generate side-by-side 3-way ablation RESULTS.md
uv run sightline compare runs/<local-run> runs/<jev-run> --output RESULTS.md

# 6. Launch Live Chaos Arena web dashboard (http://127.0.0.1:8096)
uv run sightline arena

# 7. Run offline Piper TTS -> local STT -> spoken verdict round-trip test
uv run sightline voice-demo
```

## Repo Structure

- `src/sightline/portal/` — Fictional Northstar Expense Desk web app + 5 chaos layouts + scanned receipt generator.
- `src/sightline/vision/` — Pure-pixel OpenCV Set-of-Mark detector (`som.py`) and VisionPsy2-850M `llama-server` client (`client.py`).
- `src/sightline/gates/` — Local default safety gate and optional OpenRouter Jev System One gate.
- `src/sightline/agent/` — Pure-screenshot Playwright agent loop (`runner.py`).
- `src/sightline/evaluator/` — Strictly separate benchmark verifier and `RESULTS.md` comparison writer (`verify.py`).
- `src/sightline/voice/` — Offline Piper TTS (`tts.py`), local CPU STT with optional `TranscribePsy2` CLI hook (`stt.py`), and spoken command parser (`commands.py`).
- `src/sightline/arena/` — Live Chaos Arena side-by-side web dashboard (`app.py`, `ui.py`).
