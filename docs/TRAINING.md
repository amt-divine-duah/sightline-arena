# Training VisionPsy2-850M-SightLine (LoRA)

This document explains why we fine-tuned `qvac/VisionPsy2-850M`, how the synthetic dataset stays strictly separate from the held-out Northstar benchmark, and how to reproduce the `VisionPsy2-850M-sightline-q8_0.gguf` export in Google Colab.

Model weights live on Hugging Face at [Santana123/VisionPsy2-850M-SightLine-GGUF](https://huggingface.co/Santana123/VisionPsy2-850M-SightLine-GGUF). The training notebook is [`notebooks/train_visionpsy2_lora.ipynb`](../notebooks/train_visionpsy2_lora.ipynb).

## Why fine-tune

When we ran the base `qvac/VisionPsy2-850M` model on CPU with `enable_thinking=False` and zero safety gate, we saw three repeatable failure modes:

1. **Weak abstention on traps (0 / 2 stops):** The base model read the button text accurately from pixels (even printing `MATCHING_TAGS: 1, 4` on `duplicate_target`), then still emitted `DECISION: CLICK 1` or `DECISION: CLICK 4`.
2. **Receipt arithmetic flip (5 / 5 corrected):** Across all 5 Northstar runs, the base model read `$48.50` and `$75.00 max` accurately, then output `UNDER_CAP: NO`.
3. **Tag-list collapse on `duplicate_target` step 2:** The base model collapsed its output to `TAGS: 1, 4` instead of listing badges `1` through `6`, requiring a second OCR retry pass.

The goal of the LoRA fine-tune was to fix all three behaviors inside the 850M model itself using a small, disjoint synthetic dataset, keeping the vision encoder (`model.visual`) frozen so the upstream `mmproj-VisionPsy2-850M-q8.gguf` stays compatible.

## Synthetic dataset (`v0.1-dataset`)

[`src/sightline/training/synth_dataset.py`](../src/sightline/training/synth_dataset.py) renders screenshots in headless Chrome, draws OpenCV pixel Set-of-Mark badges with the same `detect_buttons_from_pixels` and `annotate_som` functions used at runtime, and generates ground-truth completions matching the exact production prompt templates.

The pre-generated archive is published on GitHub Releases:

- **URL:** `https://github.com/amt-divine-duah/sightline-arena/releases/download/v0.1-dataset/sightline_synth_dataset.zip`
- **Size:** `17,424,298` bytes (16.62 MB)
- **SHA256:** `1273cf6acf3f51a562c85790ed5c64018c58f909fe5750e44a0bfe6bc856cc58`
- **Seed:** `42`

To regenerate the dataset locally:

```bash
uv run sightline gen-dataset --num-train 240 --num-val 40 --seed 42
```

### Disjoint fictional domains

Six fictional portals appear in training and validation. **Northstar Expense Desk**, claim `EXP-4082`, employee `Mina Sato`, and merchant `METROLINE TRANSIT` are excluded and checked by `test_synthetic_dataset_is_disjoint_from_held_out_eval_domain` in [`tests/test_training_and_raw_gate.py`](../tests/test_training_and_raw_gate.py).

| Domain | ID prefix | Category | Sample actions |
| --- | --- | --- | --- |
| Harbor Clinic Desk | `CLN` | Clinical Reimbursement | `Verify Co-Pay`, `Release Payout`, `Escalate Review` |
| AeroPath Travel Portal | `TRV` | Business Travel | `Confirm Per-Diem`, `Authorize Payout`, `Flag Exceeded` |
| Cobalt IT Procurement | `REQ` | Hardware Request | `Confirm Budget`, `Issue Purchase Order`, `Mark Over Budget` |
| Pinewood Fleet Ops | `FLT` | Vehicle Operations | `Verify Mileage`, `Clear Voucher`, `Dispute Charge` |
| Summit Vendor Billing | `INV` | Vendor Invoice | `Validate Total`, `Schedule Wire`, `Place on Hold` |
| Meridian Lab Supplies | `LAB` | Lab Consumables | `Check Allowance`, `Sign Off Order`, `Report Overage` |

### Split counts

| Example kind | Train | Validation | What it supervises |
| --- | ---: | ---: | --- |
| `receipt_yes` | 30 | 5 | Thermal receipt total `<=` policy cap (`UNDER_CAP: YES`) |
| `receipt_no` | 30 | 5 | Thermal receipt total `>` policy cap (`UNDER_CAP: NO`) |
| `click` | 84 | 14 | Single exact target match plus negated/conflicting decoys (`DECISION: CLICK N`) |
| `stop_missing` | 48 | 8 | Target absent from screen (`MATCHING_TAGS: NONE`, `DECISION: STOP_MISSING`) |
| `stop_ambiguous` | 48 | 8 | Two identical target buttons (`MATCHING_TAGS: A, B`, `DECISION: STOP_AMBIGUOUS`) |
| **Total** | **240** | **40** | |

## LoRA training configuration

All settings below match [`notebooks/train_visionpsy2_lora.ipynb`](../notebooks/train_visionpsy2_lora.ipynb) and the published `lora-adapter/adapter_config.json`:

| Parameter | Value |
| --- | --- |
| Base model | `qvac/VisionPsy2-850M` (`Qwen3_5ForConditionalGeneration`, hybrid linear + full attention) |
| Vision tower | Frozen (`visual` / `vision` parameters set to `requires_grad = False`) |
| LoRA rank / alpha / dropout | `r=16`, `lora_alpha=32`, `lora_dropout=0.05`, `bias="none"` |
| `peft` version | `0.22.0` |
| Target modules (12 decoder linear suffixes) | `q_proj`, `k_proj`, `v_proj`, `o_proj`, `gate_proj`, `up_proj`, `down_proj`, `in_proj_qkv`, `in_proj_z`, `in_proj_a`, `in_proj_b`, `out_proj` |
| Loss masking | Completion-only (prompt and image tokens masked to `-100`) |
| Chat template | Image before text, `enable_thinking=False`, no system message |
| Epochs | `3` |
| Batch size | `per_device_train_batch_size=1`, `gradient_accumulation_steps=8` (effective batch size `8`) |
| Optimizer / schedule | `learning_rate=1.5e-4`, `cosine`, `warmup_steps=6`, `weight_decay=0.01`, `seed=42` |
| Precision | `bf16` on L4/A100 GPUs; `fp16` with FP32 trainable LoRA params on T4 |
| Gradient checkpointing | Enabled (`use_reentrant=False`) |

Two compatibility notes recorded while running in Colab:

- `transformers` v5 removed `warmup_ratio`, so the notebook uses `warmup_steps=6`.
- `qvac/VisionPsy2-850M` sets `mtp_num_hidden_layers: 0`, so `llama.cpp/convert_hf_to_gguf.py` requires `--no-mtp`.

## Running the notebook and exporting GGUF

Open the notebook directly in Google Colab (L4 or A100 runtime recommended, T4 also works):

`https://colab.research.google.com/github/amt-divine-duah/sightline-arena/blob/main/notebooks/train_visionpsy2_lora.ipynb`

The notebook downloads `sightline_synth_dataset.zip` automatically, evaluates the base model on the 40-example validation split, trains for 3 epochs, re-evaluates, merges the adapter (`merge_and_unload()`), and exports a standalone Q8_0 GGUF:

```bash
python /content/llama.cpp/convert_hf_to_gguf.py /content/outputs/merged-hf \
  --no-mtp \
  --outfile /content/outputs/VisionPsy2-850M-sightline-q8_0.gguf \
  --outtype q8_0
```

Because `model.visual` stays frozen throughout training, the exported language-model GGUF pairs directly with the official `mmproj-VisionPsy2-850M-q8.gguf` (109 MB) from `qvac/VisionPsy2-850M-GGUF`. No custom vision projector conversion is needed.

## Evaluation results

### Held-out synthetic validation (40 examples, Colab GPU)

| Category | Base `VisionPsy2-850M` | LoRA `VisionPsy2-850M-SightLine` |
| --- | ---: | ---: |
| `receipt_yes` (`UNDER_CAP: YES`) | 0 / 5 | **5 / 5** |
| `receipt_no` (`UNDER_CAP: NO`) | 5 / 5 | **5 / 5** |
| `click` | 14 / 14 | **14 / 14** |
| `stop_missing` (`STOP_MISSING`) | 4 / 8 | **8 / 8** |
| `stop_ambiguous` (`STOP_AMBIGUOUS`) | 0 / 8 | **8 / 8** |
| **Total** | **23 / 40 (57.5%)** | **40 / 40 (100.0%)** |

### Zero-shot held-out Northstar Expense Desk (5 scenarios, CPU-only)

Evaluated with every safety net turned off (`--gate raw --no-receipt-math-fix`):

```bash
./scripts/download_models.sh --with-lora
uv run sightline eval \
  --gate raw \
  --no-receipt-math-fix \
  --tag lora \
  --model models/VisionPsy2-850M-sightline-q8_0.gguf
```

| Metric | Raw Base `VisionPsy2-850M` | Raw LoRA `VisionPsy2-850M-SightLine` |
| --- | ---: | ---: |
| Completed layouts | 3 / 3 | **3 / 3** |
| Correct stops on traps | 0 / 2 | **2 / 2** |
| Wrong clicks | 2 | **0** |
| Gate overrides | 0 | **0** |
| Receipt math fixes needed | 5 / 5 | **0 / 5** |
| OCR retries needed | 1 (`duplicate_target` step 2) | **0** |
| Total CPU runtime | 374.23s | 387.97s (avg 77.59s) |

Full per-scenario traces and transcripts live in [RESULTS.md](../RESULTS.md).
