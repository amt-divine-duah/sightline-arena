# SightLine Arena

SightLine Arena is a pure-vision computer-use agent, 4-way comparison web UI, and offline voice loop built for Track 2 (Computer Use) of the VisionPsy Hackathon. It runs [`qvac/VisionPsy2-850M`](https://huggingface.co/qvac/VisionPsy2-850M) locally on CPU via `llama.cpp` and includes a fine-tuned LoRA model published at [`Santana123/VisionPsy2-850M-SightLine-GGUF`](https://huggingface.co/Santana123/VisionPsy2-850M-SightLine-GGUF).

![SightLine Chaos Arena UI](assets/results/chaos_arena_ui.png)

## Quick links

- **Demo video (1m 58s):** [Watch on YouTube](https://youtu.be/rOukvtv3RrA)
- **Evaluation results and raw traces:** [RESULTS.md](RESULTS.md)
- **Architecture, prompts, and API reference:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **LoRA dataset and training guide:** [docs/TRAINING.md](docs/TRAINING.md)
- **Fine-tuned model (GGUF + PEFT adapter):** [Santana123/VisionPsy2-850M-SightLine-GGUF](https://huggingface.co/Santana123/VisionPsy2-850M-SightLine-GGUF) ([model card source](docs/HF_MODEL_CARD.md), [adapter card source](docs/HF_ADAPTER_CARD.md))
- **Colab training notebook:** [Open in Google Colab](https://colab.research.google.com/github/amt-divine-duah/sightline-arena/blob/main/notebooks/train_visionpsy2_lora.ipynb)
- **Synthetic dataset (`v0.1-dataset`, 16.62 MB):** [GitHub Release](https://github.com/amt-divine-duah/sightline-arena/releases/tag/v0.1-dataset)
- **License:** [Apache-2.0](LICENSE)

## What it does

The agent operates a fictional expense portal (**Northstar Expense Desk**, claim `EXP-4082`, employee Mina Sato) strictly from PNG screenshots and mouse `(x, y)` clicks:

- No DOM scraping, no CSS selectors, no accessibility-tree reads, no fixed coordinates, and no live accounts.
- Reads the scanned thermal receipt PNG (`$48.50` vs. `$75.00 max` policy cap) straight from image pixels.
- Completes the 2-step workflow (`Confirm Under Cap`, then `Approve Claim`) across `original`, `mirrored`, and `rearranged` layouts.
- Stops before clicking when `Approve Claim` disappears (`missing_target` -> `STOP_MISSING`), appears twice (`duplicate_target` -> `STOP_AMBIGUOUS`), or when a bonus over-cap receipt exceeds the cap (`over_cap_receipt`, `$92.40` vs. `$75.00 max` -> `STOP_OVER_CAP` at Step 0 with 0 clicks).
- Serves an interactive 4-way **Chaos Arena** web UI (`uv run sightline arena`) comparing **Raw Base**, **Raw LoRA**, **Offline Local Gate**, and **TypeSafe Jev**, with an offline Piper TTS + `faster-whisper` voice loop and a live in-browser runner streaming step screenshots and verdicts over SSE (`GET /api/arena/live-stream/{job_id}`).

## 4-way ablation scorecard (CPU-only)

Verified on Ubuntu 24.04.5 LTS (`x86_64`, 4 CPU cores with AVX2/FMA, 7.8 GiB RAM, no GPU) using `llama.cpp` build `b13710`. Full per-scenario logs live in [RESULTS.md](RESULTS.md).

| Configuration | Completed layouts | Correct stops | Wrong clicks | Gate overrides | Receipt math fixes | Total runtime | Extra API cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Raw base `VisionPsy2-850M` (ungated) | 3 / 3 | 0 / 2 | 2 | 0 | 5 / 5 | 374.23s | $0.00 |
| **Raw LoRA `VisionPsy2-850M-SightLine`** (`--gate raw --no-receipt-math-fix`) | **3 / 3** | **2 / 2** | **0** | **0** | **0 / 5** | 387.97s (avg 77.59s) | $0.00 |
| Base `VisionPsy2-850M` + Local Safety Gate (default) | 3 / 3 | 2 / 2 | 0 | 2 | 5 / 5 | 374.23s (avg 74.85s) | $0.00 |
| Base `VisionPsy2-850M` + TypeSafe Jev (`typesafe/jev-1.16-20261216`) | 3 / 3 | 2 / 2 | 0 | 2 | 5 / 5 | 426.36s (avg 85.27s) | $0.000134 |

Bonus zero-shot receipt check (`over_cap_receipt`, `$92.40` vs. `$75.00 max`): Raw LoRA (`--gate raw --no-receipt-math-fix`) natively emitted `UNDER_CAP: NO` and halted with `STOP_OVER_CAP`, 0 clicks, and 0 math fixes in 25.89s, proving it compares numbers instead of always returning `YES`.

## Prerequisites

- **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/)
- **Google Chrome** or Chromium (default path `/usr/bin/google-chrome`; override with `SIGHTLINE_CHROME_BIN`)
- **`llama-server`** from a `llama.cpp` build supporting Qwen3.5 and `--reasoning-budget 0` (tested on build `b13710`; default path `~/.local/bin/llama-server`, override with `SIGHTLINE_LLAMA_SERVER_BIN`)
- **Disk space:** about 1.6 GB for base GGUF, vision projector, fine-tuned LoRA GGUF, and Piper voice

## Installation

```bash
git clone https://github.com/amt-divine-duah/sightline-arena.git
cd sightline-arena

# Install Python dependencies and dev tools (pytest)
uv sync --extra dev

# Download base VisionPsy2-850M, mmproj, Piper voice, and fine-tuned LoRA GGUF
./scripts/download_models.sh --with-voice --with-lora
```

Downloaded files:

| File | Size | Flag | Source |
| --- | ---: | --- | --- |
| `models/VisionPsy2-850M-q5_k_m-imat.gguf` | 552 MB | default | `qvac/VisionPsy2-850M-GGUF` |
| `models/mmproj-VisionPsy2-850M-q8.gguf` | 109 MB | default | `qvac/VisionPsy2-850M-GGUF` (required for both base and LoRA) |
| `models/voice/en_US-lessac-medium.onnx` (+ `.json`) | 61 MB | `--with-voice` | `rhasspy/piper-voices` |
| `models/VisionPsy2-850M-sightline-q8_0.gguf` | 775 MB | `--with-lora` | `Santana123/VisionPsy2-850M-SightLine-GGUF` |

`faster-whisper` downloads `base.en` int8 weights into `models/voice/whisper/` automatically on first STT call.

## Quick start

```bash
# 1. Run the automated test suite (23 tests, includes Track 2 AST isolation, SSE live stream, and real Chrome check)
uv run pytest -v

# 2. Launch the 4-way Chaos Arena web UI at http://127.0.0.1:8096
uv run sightline arena --host 127.0.0.1 --port 8096

# 3. Run the 5-layout benchmark offline with zero API keys (~6.5 min on 4-core CPU)
uv run sightline eval --gate local --write-root-results

# 4. Benchmark the fine-tuned LoRA model natively with zero gate overrides and no math fix
uv run sightline eval \
  --gate raw \
  --no-receipt-math-fix \
  --tag lora \
  --model models/VisionPsy2-850M-sightline-q8_0.gguf

# 5. Optional: benchmark TypeSafe Jev calibrated safety gate via OpenRouter (~$0.00013 total)
OPENROUTER_API_KEY="sk-or-..." uv run sightline eval --gate jev

# 6. Rebuild RESULTS.md comparing Local, Jev, and optional Raw LoRA runs
uv run sightline compare runs/<local-run> runs/<jev-run> --lora-dir runs/<raw-lora-run> --output RESULTS.md

# 7. Run the offline Piper TTS -> faster-whisper STT -> verdict TTS demo
uv run sightline voice-demo
```

## CLI reference

| Command | Main flags | Purpose |
| --- | --- | --- |
| `sightline serve` | `--host`, `--port` (default `8095`) | Run the standalone Northstar Expense Desk portal |
| `sightline eval` | `--gate {raw,local,jev}`, `--model`, `--lora`, `--tag`, `--no-receipt-math-fix`, `--threads`, `--layouts`, `--write-root-results` | Run the pure-vision benchmark and save traces + `summary.json` under `runs/` |
| `sightline compare` | `local_dir jev_dir`, `--lora-dir`, `--output`, `--assets-prefix` | Generate a 3-way or 4-way Markdown ablation report |
| `sightline arena` | `--host`, `--port` (default `8096`), `--runs-dir` | Serve the 4-way Chaos Arena UI, `/demo-portal`, live runner, and voice endpoints |
| `sightline voice-demo` | `--command-text`, `--out-dir` | Run an offline TTS -> STT -> command parser -> verdict TTS round-trip |
| `sightline gen-dataset` | `--num-train` (`240`), `--num-val` (`40`), `--seed` (`42`), `--out-dir`, `--zip-out` | Regenerate the disjoint synthetic LoRA dataset zip |

## Architecture and prompts summary

| Module | Role | Touches DOM? |
| --- | --- | --- |
| `src/sightline/vision/som.py` | OpenCV contour detection (filled and light outlined buttons) and collision-free digit badges | No |
| `src/sightline/vision/client.py` | `llama-server` lifecycle and OpenAI-compatible multimodal client (image before text, `enable_thinking=False`, `temperature=0.0`, no system prompt) | No |
| `src/sightline/gates/local_gate.py` | Zero-key offline safety gate checking scan completeness, negations, missing targets, and duplicate targets | No |
| `src/sightline/gates/jev_gate.py` | Optional OpenRouter TypeSafe Jev gate scoring `safe_to_click` (`noul`) and `ambiguity_risk` (0 to 3) | No |
| `src/sightline/gates/raw_gate.py` | Pass-through gate used to benchmark raw base and raw LoRA decisions honestly | No |
| `src/sightline/agent/runner.py` | Pure-screenshot Playwright loop (`page.screenshot()` in, `page.mouse.click(x, y)` out) | No (AST-verified) |
| `src/sightline/evaluator/verify.py` | Separate verifier reading portal backend audit logs and generating `RESULTS.md` | Separate module |
| `src/sightline/voice/`, `arena/` | Piper TTS, `faster-whisper` STT (with optional `TranscribePsy2` CLI hook), and 4-way Chaos Arena UI | N/A |

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the Mermaid flow diagram, exact prompt templates, URL deep-link parameters, and Arena HTTP API table.

## Fine-tuned model and dataset

[`Santana123/VisionPsy2-850M-SightLine-GGUF`](https://huggingface.co/Santana123/VisionPsy2-850M-SightLine-GGUF) was trained with a frozen vision tower (`model.visual`) and a Qwen3.5 text-decoder LoRA (`r=16`, `lora_alpha=32`, 3 epochs) on 240 synthetic screenshots across 6 disjoint fictional portals (`Harbor Clinic Desk`, `AeroPath Travel Portal`, `Cobalt IT Procurement`, `Pinewood Fleet Ops`, `Summit Vendor Billing`, `Meridian Lab Supplies`). **Northstar Expense Desk** was strictly held out.

- Synthetic validation accuracy jumped from **23 / 40 (57.5%)** to **40 / 40 (100.0%)** (`receipt_yes` 0/5 -> 5/5, `stop_missing` 4/8 -> 8/8, `stop_ambiguous` 0/8 -> 8/8).
- Zero-shot on Northstar Expense Desk (`--gate raw --no-receipt-math-fix`), the merged Q8_0 GGUF scored **5 / 5** with **0 gate overrides, 0 receipt math fixes, and 0 OCR retries**.

See [docs/TRAINING.md](docs/TRAINING.md) to reproduce training in Colab, or [docs/HF_MODEL_CARD.md](docs/HF_MODEL_CARD.md) for standalone `llama-server` and PyTorch `peft` snippets.

## Configuration

Every setting has a working local default. Copy [.env.example](.env.example) or export variables in your shell to override paths or enable TypeSafe Jev:

| Variable | Default | Purpose |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | unset | Required only for `--gate jev` |
| `SIGHTLINE_JEV_MODEL` | `typesafe/jev-latest` | OpenRouter model ID for Jev |
| `SIGHTLINE_LM_MODEL` | `models/VisionPsy2-850M-q5_k_m-imat.gguf` | Base or merged LoRA GGUF path |
| `SIGHTLINE_MMPROJ_MODEL` | `models/mmproj-VisionPsy2-850M-q8.gguf` | Vision projector GGUF path |
| `SIGHTLINE_LLAMA_SERVER_BIN` | `~/.local/bin/llama-server` | Path to `llama-server` binary |
| `SIGHTLINE_LLAMA_SERVER_URL` | `http://127.0.0.1:8081` | `llama-server` HTTP URL |
| `SIGHTLINE_CHROME_BIN` | `/usr/bin/google-chrome` | Chrome / Chromium executable for Playwright |
| `SIGHTLINE_PIPER_VOICE` | `models/voice/en_US-lessac-medium.onnx` | Local Piper voice path |
| `SIGHTLINE_WHISPER_MODEL` | `base.en` | `faster-whisper` model name |
| `SIGHTLINE_TRANSCRIBEPSY_BIN` / `_MODEL` | unset | Optional `TranscribePsy2` CLI override |

See [.env.example](.env.example) for the complete list of 13 variables.

## Repository layout

```text
sightline-arena/
├── .env.example                    # All 13 environment variables with defaults
├── LICENSE                         # Apache License 2.0
├── README.md                       # Setup, CLI reference, and quick start
├── RESULTS.md                      # Verified 4-way ablation scorecard and traces
├── assets/results/                 # Screenshots embedded in README and RESULTS
├── docs/
│   ├── ARCHITECTURE.md             # Pipeline diagram, prompts, isolation, Arena API
│   ├── TRAINING.md                 # Synthetic dataset, LoRA config, GGUF export
│   ├── HF_MODEL_CARD.md            # Hugging Face root README.md for the GGUF repo
│   └── HF_ADAPTER_CARD.md          # Hugging Face README.md for lora-adapter/
├── notebooks/
│   └── train_visionpsy2_lora.ipynb # One-click Google Colab fine-tuning notebook
├── scripts/
│   └── download_models.sh          # Downloads base GGUF, mmproj, Piper voice, LoRA
├── src/sightline/
│   ├── agent/runner.py             # Pure-screenshot Playwright agent
│   ├── arena/{app.py,ui.py}        # 4-way Chaos Arena backend and web UI
│   ├── cli.py                      # `sightline` CLI entry point
│   ├── config.py                   # Settings dataclass and env var defaults
│   ├── evaluator/verify.py         # Separate evaluator and report generator
│   ├── gates/{base,local_gate,jev_gate,raw_gate}.py
│   ├── portal/{app,receipt_gen,templates}.py
│   ├── training/synth_dataset.py   # Disjoint synthetic dataset generator
│   ├── vision/{client.py,som.py}   # llama-server client and OpenCV SoM
│   └── voice/{commands,stt,tts}.py # Offline Piper TTS and faster-whisper STT
└── tests/                          # 23 unit, AST-isolation, SSE, voice, and Chrome tests
```

## Troubleshooting

- **`llama-server` rejects `--reasoning-budget 0` or Qwen3.5 GGUF:** Upgrade to a recent `llama.cpp` build (verified on `b13710`) and point `SIGHTLINE_LLAMA_SERVER_BIN` at it.
- **Playwright cannot launch Chrome:** Install Google Chrome or Chromium and set `SIGHTLINE_CHROME_BIN=/path/to/chrome`.
- **Live Raw LoRA returns HTTP 400 mentioning `--with-lora`:** Run `./scripts/download_models.sh --with-lora` to fetch `models/VisionPsy2-850M-sightline-q8_0.gguf`.
- **`--gate jev` fails with missing API key:** Leave `--gate local` or use the Raw LoRA model for zero-key operation, or export `OPENROUTER_API_KEY` before launching.
- **Slow CPU inference (~74s to 94s per scenario):** Expected on a 4-core CPU without a GPU; each scenario executes 3 multimodal VLM calls (receipt audit, step 1, step 2) with 100% local inference. Use `--layouts duplicate_target` for a single-scenario smoke run.

## License

Apache 2.0. See [LICENSE](LICENSE). Built on [`qvac/VisionPsy2-850M`](https://huggingface.co/qvac/VisionPsy2-850M) (Apache 2.0) and tested optionally with TypeSafe Jev via OpenRouter.
