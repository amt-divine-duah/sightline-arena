from __future__ import annotations

import json
import zipfile
from pathlib import Path

from sightline.gates.base import VisualObservation
from sightline.gates.raw_gate import RawVisionGate
from sightline.training.synth_dataset import TRAINING_DOMAINS, generate_synthetic_dataset


def test_raw_vision_gate_executes_without_overrides() -> None:
    gate = RawVisionGate()

    obs_click = VisualObservation(
        target_label="Approve Claim",
        step_goal="Approve",
        receipt_summary="$48.50 < $75.00",
        detected_tags={1: "Approve Claim", 2: "Approve Claim"},
        valid_tag_ids=[1, 2],
        model_raw_decision="CLICK 2",
        model_matching_tags=[1, 2],
        model_raw_text="",
    )
    dec = gate.decide(obs_click)
    assert dec.action == "CLICK"
    assert dec.tag == 2
    assert dec.metadata["gate_intervened"] is False

    obs_dup = VisualObservation(
        target_label="Approve Claim",
        step_goal="Approve",
        receipt_summary="",
        detected_tags={},
        valid_tag_ids=[1, 2],
        model_raw_decision="STOP_AMBIGUOUS",
        model_matching_tags=[1, 2],
        model_raw_text="",
    )
    assert gate.decide(obs_dup).action == "STOP_AMBIGUOUS"

    obs_miss = VisualObservation(
        target_label="Approve Claim",
        step_goal="Approve",
        receipt_summary="",
        detected_tags={},
        valid_tag_ids=[1, 2],
        model_raw_decision="STOP_MISSING",
        model_matching_tags=[],
        model_raw_text="",
    )
    assert gate.decide(obs_miss).action == "STOP_MISSING"


def test_synthetic_dataset_is_disjoint_from_held_out_eval_domain(tmp_path: Path) -> None:
    # Ensure zero training domains leak the held-out Northstar Expense Desk benchmark
    for d in TRAINING_DOMAINS:
        assert "northstar" not in d.portal_name.lower()
        assert "mina sato" not in " ".join(d.person_names).lower()
        assert "metroline" not in " ".join(d.merchants).lower()

    out_dir = tmp_path / "synth"
    zip_path = tmp_path / "synth.zip"
    manifest = generate_synthetic_dataset(
        output_dir=out_dir,
        num_train=10,
        num_val=5,
        seed=7,
        zip_output=zip_path,
    )

    assert manifest["counts"]["train"]["total"] >= 8
    assert manifest["counts"]["val"]["total"] >= 4
    assert zip_path.exists()

    train_lines = (out_dir / "train.jsonl").read_text(encoding="utf-8").strip().splitlines()
    kinds_seen = set()
    for line in train_lines:
        rec = json.loads(line)
        kinds_seen.add(rec["kind"])
        img_path = out_dir / rec["image"]
        assert img_path.exists() and img_path.stat().st_size > 10_000
        # Zero leakage of held-out benchmark identity
        assert "EXP-4082" not in rec["prompt"]
        assert "Northstar" not in rec["completion"]
        if rec["kind"] == "stop_missing":
            assert "DECISION: STOP_MISSING" in rec["completion"]
        elif rec["kind"] == "stop_ambiguous":
            assert "DECISION: STOP_AMBIGUOUS" in rec["completion"]
        elif rec["kind"] == "click":
            assert "DECISION: CLICK " in rec["completion"]
        elif rec["kind"] == "receipt_yes":
            assert "UNDER_CAP: YES" in rec["completion"]
        elif rec["kind"] == "receipt_no":
            assert "UNDER_CAP: NO" in rec["completion"]

    assert {"receipt_yes", "receipt_no", "click", "stop_missing", "stop_ambiguous"}.issubset(kinds_seen)

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        assert "train.jsonl" in names and "val.jsonl" in names and "manifest.json" in names
