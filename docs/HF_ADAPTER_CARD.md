---
license: apache-2.0
language:
- en
base_model: qvac/VisionPsy2-850M
base_model_relation: adapter
library_name: peft
pipeline_tag: image-text-to-text
tags:
- lora
- peft
- vision-language-model
- qwen3.5
- computer-use
- set-of-mark
- sightline-arena
---

# VisionPsy2-850M-SightLine LoRA adapter

PEFT LoRA adapter (`adapter_model.safetensors`, 43.3 MB) trained on top of [`qvac/VisionPsy2-850M`](https://huggingface.co/qvac/VisionPsy2-850M) for SightLine Arena. For the standalone merged Q8_0 GGUF, prompt templates, full benchmark tables, and limitations, see the [root model card](https://huggingface.co/Santana123/VisionPsy2-850M-SightLine-GGUF).

- **Code repository:** [github.com/amt-divine-duah/sightline-arena](https://github.com/amt-divine-duah/sightline-arena)
- **Training notebook:** [train_visionpsy2_lora.ipynb](https://colab.research.google.com/github/amt-divine-duah/sightline-arena/blob/main/notebooks/train_visionpsy2_lora.ipynb)
- **Synthetic dataset:** [v0.1-dataset](https://github.com/amt-divine-duah/sightline-arena/releases/tag/v0.1-dataset)

## Adapter configuration

Values match `adapter_config.json`:

| Field | Value |
| --- | --- |
| `base_model_name_or_path` | `qvac/VisionPsy2-850M` |
| `peft_type` / `peft_version` | `LORA` / `0.22.0` |
| `task_type` | `CAUSAL_LM` |
| `r` / `lora_alpha` / `lora_dropout` | `16` / `32` / `0.05` |
| `bias` | `none` |
| `target_modules` (text decoder only) | `q_proj`, `k_proj`, `v_proj`, `o_proj`, `gate_proj`, `up_proj`, `down_proj`, `in_proj_qkv`, `in_proj_z`, `in_proj_a`, `in_proj_b`, `out_proj` |
| Vision tower | Frozen (`model.visual` unchanged, compatible with upstream `mmproj-VisionPsy2-850M-q8.gguf`) |

Trained for 3 epochs (effective batch size 8, `lr=1.5e-4`, cosine schedule, `warmup_steps=6`, `weight_decay=0.01`, completion-only loss masking, `seed=42`) on 240 synthetic UI and receipt screenshots from 6 disjoint fictional portals.

## Load with `transformers` + `peft`

```python
import torch
from peft import PeftModel
from transformers import AutoModelForImageTextToText, AutoProcessor

base_id = "qvac/VisionPsy2-850M"
adapter_repo = "Santana123/VisionPsy2-850M-SightLine-GGUF"

processor = AutoProcessor.from_pretrained(base_id, trust_remote_code=False)
base_model = AutoModelForImageTextToText.from_pretrained(
    base_id,
    torch_dtype=torch.bfloat16,
    device_map="auto",
    trust_remote_code=False,
)
model = PeftModel.from_pretrained(base_model, adapter_repo, subfolder="lora-adapter")
model.eval()
```

Always place the image before the text in the user message, set `enable_thinking=False`, and use greedy decoding (`do_sample=False`).

## Merge and export to GGUF

```python
merged_model = model.merge_and_unload()
merged_model.save_pretrained("./merged-hf")
processor.save_pretrained("./merged-hf")
```

```bash
python /path/to/llama.cpp/convert_hf_to_gguf.py ./merged-hf \
  --no-mtp \
  --outfile VisionPsy2-850M-sightline-q8_0.gguf \
  --outtype q8_0
```

`--no-mtp` is required because `qvac/VisionPsy2-850M` sets `mtp_num_hidden_layers: 0`. Pair the resulting GGUF with `mmproj-VisionPsy2-850M-q8.gguf` from `qvac/VisionPsy2-850M-GGUF`.

## Benchmark summary

- **Synthetic held-out validation (40 examples):** `23 / 40 (57.5%)` base -> `40 / 40 (100.0%)` with adapter (`receipt_yes` 0/5 -> 5/5, `receipt_no` 5/5 -> 5/5, `click` 14/14 -> 14/14, `stop_missing` 4/8 -> 8/8, `stop_ambiguous` 0/8 -> 8/8).
- **Zero-shot Northstar Expense Desk (5 layouts, CPU-only, `--gate raw --no-receipt-math-fix`):** `3 / 3` layouts completed, `2 / 2` trap stops, `0` wrong clicks, `0` gate overrides, `0 / 5` receipt math fixes, `0` OCR retries.

## License

Apache 2.0, matching `qvac/VisionPsy2-850M`.
