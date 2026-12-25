# SightLine Arena

Pure-vision, layout-proof computer-use agent and Layout Chaos Arena built for **VisionPsy Hackathon: Build Agents That See (Track 2: Computer Use)** using **QVAC VisionPsy2-850M** running locally on CPU via `llama.cpp`.

## What It Does

SightLine Arena operates a fictional expense-approval web portal (**Northstar Expense Desk**, claim `EXP-4082`) strictly from PNG screenshots and mouse clicks:

- **Zero DOM scraping, zero hidden page data, zero fixed coordinates.**
- **Pure-pixel Set-of-Mark (SoM):** OpenCV detects clickable controls from raw pixels and renders numbered tags above each button.
- **VisionPsy2-850M local visual reasoning:** Reads an embedded scanned receipt image (`$48.50` vs. `$75.00` policy cap), reads every numbered control from pixels, and decides whether to click or stop (`STOP_MISSING` / `STOP_AMBIGUOUS`).
- **Pluggable Safety Gate:**
  - `--gate local` (default, 100% offline, zero API keys): self-consistency check on VisionPsy2's visual observation.
  - `--gate jev` (optional, uses `OPENROUTER_API_KEY`): sends VisionPsy2's visual observation to TypeSafe AI's **Jev** System One model (`POST https://openrouter.ai/api/v1/decisions`) for calibrated `noul` + `choice` click-vs-stop gating.
- **5 Track 2 Chaos Layouts:** `original`, `mirrored`, `rearranged`, `missing_target`, and `duplicate_target`.
- **Strictly Separate Evaluator:** `src/sightline/evaluator/verify.py` verifies portal audit logs independently of the agent and generates `RESULTS.md`.

## Quick Start

```bash
# 1. Install dependencies
uv sync --extra dev

# 2. Download VisionPsy2-850M GGUF + mmproj (~660 MB)
./scripts/download_models.sh

# 3. Run the 5-scenario Track 2 benchmark locally (zero API keys)
uv run sightline eval --gate local

# 4. Optional: compare with TypeSafe Jev calibrated safety gate via OpenRouter
OPENROUTER_API_KEY=sk-or-... uv run sightline eval --gate jev
```

## Repo Structure

- `src/sightline/portal/` — Fictional Northstar Expense Desk web app + 5 chaos layouts + scanned receipt generator.
- `src/sightline/vision/` — Pure-pixel OpenCV Set-of-Mark detector (`som.py`) and VisionPsy2-850M `llama-server` client (`client.py`).
- `src/sightline/gates/` — Local default safety gate and optional OpenRouter Jev System One gate.
- `src/sightline/agent/` — Pure-screenshot Playwright agent loop (`runner.py`).
- `src/sightline/evaluator/` — Strictly separate benchmark verifier and `RESULTS.md` writer (`verify.py`).
