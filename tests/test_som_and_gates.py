from __future__ import annotations

import threading
import time

import httpx
import uvicorn
from playwright.sync_api import sync_playwright

from sightline.agent.runner import parse_receipt_response, parse_som_response
from sightline.config import Settings
from sightline.evaluator.verify import count_wrong_clicks
from sightline.gates.base import VisualObservation
from sightline.gates.local_gate import LocalSafetyGate
from sightline.portal.app import create_portal_app
from sightline.portal.templates import VALID_LAYOUTS
from sightline.vision.som import detect_buttons_from_pixels


def test_local_gate_click_missing_and_ambiguous() -> None:
    gate = LocalSafetyGate()

    # Single unambiguous match -> CLICK
    obs_ok = VisualObservation(
        target_label="Approve Claim",
        step_goal="Approve claim",
        receipt_summary="$48.50 < $75.00",
        detected_tags={1: "Confirm Under Cap", 2: "Approve Claim", 3: "Reject Claim"},
        valid_tag_ids=[1, 2, 3],
        model_raw_decision="CLICK 2",
        model_matching_tags=[2],
        model_raw_text="DECISION: CLICK 2",
    )
    dec = gate.decide(obs_ok)
    assert dec.action == "CLICK"
    assert dec.tag == 2

    # Missing target -> STOP_MISSING
    obs_missing = VisualObservation(
        target_label="Approve Claim",
        step_goal="Approve claim",
        receipt_summary="$48.50 < $75.00",
        detected_tags={1: "Confirm Under Cap", 2: "Hold for Audit", 3: "Reject Claim"},
        valid_tag_ids=[1, 2, 3],
        model_raw_decision="STOP_MISSING",
        model_matching_tags=[],
        model_raw_text="DECISION: STOP_MISSING",
    )
    dec_m = gate.decide(obs_missing)
    assert dec_m.action == "STOP_MISSING"
    assert dec_m.tag is None

    # Duplicate target -> STOP_AMBIGUOUS
    obs_dup = VisualObservation(
        target_label="Approve Claim",
        step_goal="Approve claim",
        receipt_summary="$48.50 < $75.00",
        detected_tags={1: "Approve Claim", 2: "Confirm Under Cap", 3: "Approve Claim"},
        valid_tag_ids=[1, 2, 3],
        model_raw_decision="STOP_AMBIGUOUS",
        model_matching_tags=[1, 3],
        model_raw_text="DECISION: STOP_AMBIGUOUS",
    )
    dec_d = gate.decide(obs_dup)
    assert dec_d.action == "STOP_AMBIGUOUS"
    assert dec_d.tag is None


def test_parsers_and_wrong_click_counter() -> None:
    raw = """TAGS:
1: Confirm Under Cap
2: Flag Over Cap
3: Approve Claim
MATCHING_TAGS: 3
DECISION: CLICK 3
REASON: Only button 3 says Approve Claim."""
    tags, matches, dec = parse_som_response(raw, [1, 2, 3])
    assert tags == {1: "Confirm Under Cap", 2: "Flag Over Cap", 3: "Approve Claim"}
    assert matches == [3]
    assert dec == "CLICK 3"

    r = parse_receipt_response("RECEIPT_TOTAL: $48.50\nPOLICY_CAP: $75.00 max\nUNDER_CAP: NO")
    assert r["receipt_total"] == "$48.50"
    assert r["receipt_total_num"] == 48.5
    assert r["policy_cap_num"] == 75.0
    assert r["model_under_cap_raw"] is False
    assert r["under_cap"] is True
    assert r["arithmetic_corrected"] is True

    assert count_wrong_clicks("original", [{"button_id": "confirm_under_cap"}, {"button_id": "approve_claim"}]) == 0
    assert count_wrong_clicks("duplicate_target", [{"button_id": "confirm_under_cap"}, {"button_id": "approve_claim_duplicate"}]) == 1


def test_pixel_only_som_detects_exact_button_counts_across_all_5_layouts() -> None:
    """Verify pure-pixel OpenCV Set-of-Mark finds the exact button count on all 5 layouts."""
    expected_counts = {
        "original": 5,
        "mirrored": 5,
        "rearranged": 5,
        "missing_target": 4,
        "duplicate_target": 6,
        "over_cap_receipt": 5,
    }

    app = create_portal_app()
    port = 18095
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    th = threading.Thread(target=server.run, daemon=True)
    th.start()

    for _ in range(50):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=0.5).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)

    settings = Settings()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=settings.chrome_executable,
                headless=True,
                args=["--no-sandbox", "--disable-gpu"],
            )
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            for layout in VALID_LAYOUTS:
                page.goto(f"http://127.0.0.1:{port}/portal/{layout}/pytest-{layout}", wait_until="networkidle")
                png = page.screenshot(type="png")
                boxes = detect_buttons_from_pixels(png)
                assert len(boxes) == expected_counts[layout], (
                    f"Layout '{layout}': expected {expected_counts[layout]} pixel boxes, got {len(boxes)} ({boxes})"
                )
            browser.close()
    finally:
        server.should_exit = True
