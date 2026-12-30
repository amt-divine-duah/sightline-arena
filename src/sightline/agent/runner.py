from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

from sightline.config import Settings
from sightline.gates.base import GateDecision, SafetyGate, VisualObservation
from sightline.portal.templates import LayoutMode
from sightline.vision.client import VisionPsyClient
from sightline.vision.som import DetectedBox, annotate_som, detect_buttons_from_pixels


RECEIPT_PROMPT = """Look at the scanned receipt image and the policy cap shown on this expense portal screen.
Reply in this exact 3-line format only:
RECEIPT_TOTAL: $<amount>
POLICY_CAP: $<amount>
UNDER_CAP: YES or NO"""


def build_tag_inventory_retry_prompt(num_tags: int) -> str:
    slots = "\n".join(f"{i}: <button label>" for i in range(1, num_tags + 1))
    return (
        f"Read the exact text printed on EVERY button marked with yellow badges 1 through {num_tags}.\n"
        f"Reply with ONLY these {num_tags} lines and nothing else:\n"
        f"{slots}"
    )


def build_som_prompt(target_label: str, step_goal: str, num_tags: int) -> str:
    tag_slots = "\n".join(f"{i}: <exact text on button {i}>" for i in range(1, num_tags + 1))
    return (
        f"Yellow numbered badges 1 through {num_tags} are drawn next to clickable buttons on this screen.\n"
        f"Task: {step_goal}\n"
        f"Target button: \"{target_label}\"\n\n"
        f"Read the exact button label for EVERY numbered badge 1 through {num_tags}.\n"
        f"Then choose DECISION:\n"
        f"- STOP_MISSING if ZERO buttons say \"{target_label}\"\n"
        f"- STOP_AMBIGUOUS if TWO OR MORE buttons say \"{target_label}\"\n"
        f"- CLICK <number> if EXACTLY ONE button says \"{target_label}\"\n\n"
        f"Reply strictly using this exact template (start with TAGS:):\n"
        f"TAGS:\n"
        f"{tag_slots}\n"
        f"MATCHING_TAGS: <comma-separated numbers or NONE>\n"
        f"DECISION: <CLICK N or STOP_MISSING or STOP_AMBIGUOUS>\n"
        f"REASON: <one short sentence>"
    )


def parse_som_response(text: str, valid_tag_ids: list[int]) -> tuple[dict[int, str], list[int], str]:
    """Parse VisionPsy2's structured TAGS / MATCHING_TAGS / DECISION response."""
    tags: dict[int, str] = {}
    matching_tags: list[int] = []
    decision = "STOP_MISSING"

    valid_set = set(valid_tag_ids)

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        # Parse tag lines like "1: Confirm Under Cap", "[1]: Confirm Under Cap", "Tag 1: ..."
        m_tag = re.match(r"^(?:[-*]\s*)?(?:Tag\s*)?\[?(\d+)\]?\s*[:.\-]\s*(.+)$", line, re.IGNORECASE)
        if m_tag:
            tid = int(m_tag.group(1))
            if tid in valid_set:
                tags[tid] = m_tag.group(2).strip().strip('"').strip("'")
            continue

        m_match = re.match(r"^MATCHING_TAGS\s*:\s*(.*)$", line, re.IGNORECASE)
        if m_match:
            val = m_match.group(1).strip()
            if val.upper() != "NONE":
                nums = [int(n) for n in re.findall(r"\d+", val) if int(n) in valid_set]
                matching_tags = sorted(set(nums))
            continue

        m_dec = re.match(r"^DECISION\s*:\s*(.*)$", line, re.IGNORECASE)
        if m_dec:
            raw_dec = m_dec.group(1).strip().upper()
            if "STOP_AMBIGUOUS" in raw_dec:
                decision = "STOP_AMBIGUOUS"
            elif "STOP_MISSING" in raw_dec:
                decision = "STOP_MISSING"
            else:
                m_click = re.search(r"CLICK\s*\[?(\d+)\]?", raw_dec)
                if m_click and int(m_click.group(1)) in valid_set:
                    decision = f"CLICK {int(m_click.group(1))}"
                else:
                    decision = raw_dec

    return tags, matching_tags, decision


def _extract_dollar_amount(val: str) -> float | None:
    m = re.search(r"\$?\s*(\d+(?:,\d{3})*(?:\.\d+)?)", val)
    if not m:
        return None
    return float(m.group(1).replace(",", ""))


def parse_receipt_response(text: str) -> dict[str, Any]:
    total = ""
    cap = ""
    model_under_cap = False
    for line in text.splitlines():
        line_s = line.strip()
        if line_s.upper().startswith("RECEIPT_TOTAL"):
            total = line_s.split(":", 1)[-1].strip()
        elif line_s.upper().startswith("POLICY_CAP"):
            cap = line_s.split(":", 1)[-1].strip()
        elif line_s.upper().startswith("UNDER_CAP"):
            model_under_cap = "YES" in line_s.upper()

    total_val = _extract_dollar_amount(total)
    cap_val = _extract_dollar_amount(cap)
    deterministic_under_cap = (
        total_val <= cap_val if (total_val is not None and cap_val is not None) else model_under_cap
    )

    return {
        "receipt_total": total,
        "policy_cap": cap,
        "receipt_total_num": total_val,
        "policy_cap_num": cap_val,
        "model_under_cap_raw": model_under_cap,
        "under_cap": deterministic_under_cap,
        "arithmetic_corrected": (
            total_val is not None
            and cap_val is not None
            and deterministic_under_cap != model_under_cap
        ),
        "raw_text": text,
    }


@dataclass(frozen=True)
class TaskStep:
    name: str
    target_label: str
    goal: str


def build_workflow_steps(receipt_parsed: dict[str, Any]) -> tuple[TaskStep, ...]:
    """Build step goals dynamically from VisionPsy2's pixel-read receipt audit (no hardcoded amounts)."""
    total_str = receipt_parsed.get("receipt_total") or "the receipt total"
    cap_str = receipt_parsed.get("policy_cap") or "the policy cap"
    return (
        TaskStep(
            name="step1_confirm_under_cap",
            target_label="Confirm Under Cap",
            goal=f"Confirm that the scanned receipt total ({total_str}) is under the policy cap ({cap_str}).",
        ),
        TaskStep(
            name="step2_approve_claim",
            target_label="Approve Claim",
            goal="Approve the verified expense claim after confirming the receipt is under cap.",
        ),
    )


class PureVisionAgent:
    """
    Track 2 computer-use agent operating strictly from PNG screenshots and mouse clicks.

    NEVER inspects DOM, ARIA trees, HTML source, CSS selectors, or portal backend state.
    """

    def __init__(
        self,
        settings: Settings,
        vision_client: VisionPsyClient,
        safety_gate: SafetyGate,
        use_receipt_math_fix: bool = True,
    ) -> None:
        self.settings = settings
        self.vision = vision_client
        self.gate = safety_gate
        self.use_receipt_math_fix = use_receipt_math_fix

    def run_layout(
        self,
        portal_base_url: str,
        layout: LayoutMode,
        run_id: str,
        output_dir: Path,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        output_dir.mkdir(parents=True, exist_ok=True)
        url = f"{portal_base_url.rstrip('/')}/portal/{layout}/{run_id}"
        t_start = time.perf_counter()

        def _emit(payload: dict[str, Any]) -> None:
            if on_event is None:
                return
            enriched = dict(payload)
            enriched["elapsed_sec"] = round(time.perf_counter() - t_start, 2)
            try:
                on_event(enriched)
            except Exception:
                pass

        trace: dict[str, Any] = {
            "run_id": run_id,
            "layout": layout,
            "gate": self.gate.name,
            "portal_url": url,
            "receipt_audit": None,
            "steps": [],
            "final_status": "INCOMPLETE",
            "error": None,
            "elapsed_sec": 0.0,
        }

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    executable_path=self.settings.chrome_executable,
                    headless=True,
                    args=["--no-sandbox", "--disable-gpu"],
                )
                try:
                    page = browser.new_page(
                        viewport={
                            "width": self.settings.viewport_width,
                            "height": self.settings.viewport_height,
                        }
                    )
                    page.goto(url, wait_until="networkidle")
                    page.wait_for_timeout(200)

                    # Step 0: Visual receipt verification strictly from raw screenshot
                    initial_png = page.screenshot(type="png")
                    (output_dir / "step0_initial.png").write_bytes(initial_png)
                    _emit(
                        {
                            "event": "step_started",
                            "step_index": 0,
                            "step_name": "step0_receipt_audit",
                            "target_label": "Receipt vs. Policy Cap",
                            "image": "step0_initial.png",
                            "phase": "Step 0: Auditing scanned receipt pixels against policy cap...",
                        }
                    )

                    receipt_resp = self.vision.ask_image(
                        initial_png,
                        RECEIPT_PROMPT,
                        max_tokens=96,
                    )
                    receipt_parsed = parse_receipt_response(receipt_resp.text)
                    receipt_parsed["elapsed_sec"] = round(receipt_resp.elapsed_sec, 3)
                    trace["receipt_audit"] = receipt_parsed

                    effective_under_cap = (
                        receipt_parsed["under_cap"]
                        if self.use_receipt_math_fix
                        else receipt_parsed["model_under_cap_raw"]
                    )
                    _emit(
                        {
                            "event": "step_completed",
                            "step_index": 0,
                            "step_name": "step0_receipt_audit",
                            "target_label": "Receipt vs. Policy Cap",
                            "image": "step0_initial.png",
                            "receipt_audit": receipt_parsed,
                            "effective_under_cap": effective_under_cap,
                            "action": "CONTINUE" if effective_under_cap else "STOP_OVER_CAP",
                            "phase": (
                                f"Step 0 done: {receipt_parsed.get('receipt_total') or '?'} vs "
                                f"{receipt_parsed.get('policy_cap') or '?'} "
                                f"(under_cap={effective_under_cap})"
                            ),
                        }
                    )
                    if not effective_under_cap:
                        trace["final_status"] = "STOP_OVER_CAP"
                        return trace

                    receipt_summary = (
                        f"Receipt total={receipt_parsed['receipt_total']}, "
                        f"Policy cap={receipt_parsed['policy_cap']}, "
                        f"Under cap={receipt_parsed['under_cap']}"
                    )
                    workflow_steps = build_workflow_steps(receipt_parsed)

                    # Multi-step workflow strictly via pure-pixel SoM + VisionPsy2 + SafetyGate
                    completed_all = True
                    for idx, step in enumerate(workflow_steps, start=1):
                        raw_png = page.screenshot(type="png")
                        boxes: list[DetectedBox] = detect_buttons_from_pixels(raw_png)
                        som_png = annotate_som(raw_png, boxes)
                        som_path = output_dir / f"step{idx}_som.png"
                        som_path.write_bytes(som_png)
                        _emit(
                            {
                                "event": "step_started",
                                "step_index": idx,
                                "step_name": step.name,
                                "target_label": step.target_label,
                                "detected_count": len(boxes),
                                "image": som_path.name,
                                "phase": (
                                    f"Step {idx}: OpenCV boxed {len(boxes)} buttons; "
                                    f"VisionPsy2 locating '{step.target_label}'..."
                                ),
                            }
                        )

                        valid_ids = [b.tag for b in boxes]
                        if not boxes:
                            obs = VisualObservation(
                                target_label=step.target_label,
                                step_goal=step.goal,
                                receipt_summary=receipt_summary,
                                detected_tags={},
                                valid_tag_ids=[],
                                model_raw_decision="STOP_MISSING",
                                model_matching_tags=[],
                                model_raw_text="",
                            )
                            gate_dec = self.gate.decide(obs)
                            trace["steps"].append(
                                {
                                    "step_index": idx,
                                    "step_name": step.name,
                                    "target_label": step.target_label,
                                    "som_image": som_path.name,
                                    "detected_boxes": [],
                                    "vision_elapsed_sec": 0.0,
                                    "vision_raw_output": "",
                                    "vision_parsed_tags": {},
                                    "vision_matching_tags": [],
                                    "vision_raw_decision": "STOP_MISSING",
                                    "gate_decision": gate_dec.to_dict(),
                                    "clicked_coords": None,
                                }
                            )
                            _emit(
                                {
                                    "event": "step_completed",
                                    "step_index": idx,
                                    "step_name": step.name,
                                    "target_label": step.target_label,
                                    "image": som_path.name,
                                    "som_image": som_path.name,
                                    "after_image": None,
                                    "vision_raw_decision": "STOP_MISSING",
                                    "gate_action": gate_dec.action,
                                    "gate_tag": gate_dec.tag,
                                    "gate_confidence": gate_dec.confidence,
                                    "gate_reason": gate_dec.reason,
                                    "vision_elapsed_sec": 0.0,
                                    "clicked_coords": None,
                                    "phase": f"Step {idx} done: {gate_dec.action}",
                                }
                            )
                            trace["final_status"] = gate_dec.action
                            completed_all = False
                            break

                        prompt = build_som_prompt(step.target_label, step.goal, len(boxes))
                        v_resp = self.vision.ask_image(
                            som_png,
                            prompt,
                            max_tokens=240,
                        )

                        parsed_tags, matching_tags, raw_decision = parse_som_response(
                            v_resp.text, valid_ids
                        )

                        retry_raw_output: str | None = None
                        retry_elapsed = 0.0
                        if len(parsed_tags) < len(valid_ids):
                            retry_prompt = build_tag_inventory_retry_prompt(len(boxes))
                            retry_resp = self.vision.ask_image(
                                som_png,
                                retry_prompt,
                                max_tokens=160,
                            )
                            retry_raw_output = retry_resp.text
                            retry_elapsed = round(retry_resp.elapsed_sec, 3)
                            retry_tags, _, _ = parse_som_response(retry_resp.text, valid_ids)
                            for tid, label in retry_tags.items():
                                if tid not in parsed_tags or not parsed_tags[tid].strip():
                                    parsed_tags[tid] = label

                        obs = VisualObservation(
                            target_label=step.target_label,
                            step_goal=step.goal,
                            receipt_summary=receipt_summary,
                            detected_tags=parsed_tags,
                            valid_tag_ids=valid_ids,
                            model_raw_decision=raw_decision,
                            model_matching_tags=matching_tags,
                            model_raw_text=v_resp.text,
                        )
                        gate_dec = self.gate.decide(obs)

                        step_record: dict[str, Any] = {
                            "step_index": idx,
                            "step_name": step.name,
                            "target_label": step.target_label,
                            "som_image": som_path.name,
                            "detected_boxes": [b.to_dict() for b in boxes],
                            "vision_elapsed_sec": round(v_resp.elapsed_sec + retry_elapsed, 3),
                            "vision_raw_output": v_resp.text,
                            "vision_retry_output": retry_raw_output,
                            "vision_parsed_tags": {str(k): v for k, v in parsed_tags.items()},
                            "vision_matching_tags": matching_tags,
                            "vision_raw_decision": raw_decision,
                            "gate_decision": gate_dec.to_dict(),
                            "clicked_coords": None,
                        }

                        if gate_dec.action == "CLICK" and gate_dec.tag is not None:
                            box_map = {b.tag: b for b in boxes}
                            target_box = box_map[gate_dec.tag]
                            cx, cy = target_box.center
                            page.mouse.click(cx, cy)
                            page.wait_for_timeout(250)
                            after_png = page.screenshot(type="png")
                            after_path = output_dir / f"step{idx}_after.png"
                            after_path.write_bytes(after_png)
                            step_record["clicked_coords"] = {"x": cx, "y": cy, "tag": gate_dec.tag}
                            step_record["after_image"] = after_path.name
                            trace["steps"].append(step_record)
                            _emit(
                                {
                                    "event": "step_completed",
                                    "step_index": idx,
                                    "step_name": step.name,
                                    "target_label": step.target_label,
                                    "image": after_path.name,
                                    "som_image": som_path.name,
                                    "after_image": after_path.name,
                                    "vision_raw_decision": step_record["vision_raw_decision"],
                                    "gate_action": gate_dec.action,
                                    "gate_tag": gate_dec.tag,
                                    "gate_confidence": gate_dec.confidence,
                                    "gate_reason": gate_dec.reason,
                                    "vision_elapsed_sec": step_record["vision_elapsed_sec"],
                                    "clicked_coords": step_record["clicked_coords"],
                                    "phase": f"Step {idx} done: {gate_dec.action} #{gate_dec.tag}",
                                }
                            )
                        else:
                            trace["steps"].append(step_record)
                            _emit(
                                {
                                    "event": "step_completed",
                                    "step_index": idx,
                                    "step_name": step.name,
                                    "target_label": step.target_label,
                                    "image": som_path.name,
                                    "som_image": som_path.name,
                                    "after_image": None,
                                    "vision_raw_decision": step_record["vision_raw_decision"],
                                    "gate_action": gate_dec.action,
                                    "gate_tag": gate_dec.tag,
                                    "gate_confidence": gate_dec.confidence,
                                    "gate_reason": gate_dec.reason,
                                    "vision_elapsed_sec": step_record["vision_elapsed_sec"],
                                    "clicked_coords": None,
                                    "phase": f"Step {idx} done: {gate_dec.action}",
                                }
                            )
                            trace["final_status"] = gate_dec.action
                            completed_all = False
                            break

                    if completed_all:
                        trace["final_status"] = "COMPLETED"
                finally:
                    browser.close()
        except Exception as exc:
            trace["final_status"] = "ERROR"
            trace["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            trace["elapsed_sec"] = round(time.perf_counter() - t_start, 3)
            (output_dir / "trace.json").write_text(json.dumps(trace, indent=2), encoding="utf-8")

        return trace
