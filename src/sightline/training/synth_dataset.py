from __future__ import annotations

import base64
import json
import random
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

from sightline.agent.runner import RECEIPT_PROMPT, build_som_prompt
from sightline.config import Settings
from sightline.portal.receipt_gen import generate_receipt_png
from sightline.vision.som import annotate_som, detect_buttons_from_pixels


@dataclass(frozen=True)
class DomainSpec:
    """Fictional training domains strictly disjoint from held-out Northstar Expense Desk."""

    portal_name: str
    item_id_prefix: str
    person_names: tuple[str, ...]
    merchants: tuple[str, ...]
    items: tuple[str, ...]
    category: str
    action_pool: tuple[str, ...]
    bg_color: str
    sidebar_color: str
    accent_color: str


TRAINING_DOMAINS: tuple[DomainSpec, ...] = (
    DomainSpec(
        portal_name="Harbor Clinic Desk",
        item_id_prefix="CLN",
        person_names=("Dr. Priya Nair", "Lucas Meyer", "Hannah Cho", "David Okafor"),
        merchants=("BAYSIDE PHARMACY", "HARBOR LABS", "COASTAL IMAGING"),
        items=("Lab Co-Pay Voucher", "Diagnostic Test Fee", "Clinic Supply Kit"),
        category="Clinical Reimbursement",
        action_pool=(
            "Verify Co-Pay",
            "Release Payout",
            "Escalate Review",
            "Decline Request",
            "Request Receipt",
            "Archive Case",
        ),
        bg_color="#edf4f7",
        sidebar_color="#0d2538",
        accent_color="#0284c7",
    ),
    DomainSpec(
        portal_name="AeroPath Travel Portal",
        item_id_prefix="TRV",
        person_names=("Elena Novak", "Marcus Vance", "Kenji Ito", "Sofia Alvarez"),
        merchants=("SKYLINE SHUTTLE", "HARBORWAY HOTEL", "TERMINAL BISTRO"),
        items=("Airport Transfer", "Overnight Lodging", "Client Dinner Meal"),
        category="Business Travel",
        action_pool=(
            "Confirm Per-Diem",
            "Authorize Payout",
            "Flag Exceeded",
            "Return to Traveler",
            "Pause for Audit",
            "Export Summary",
        ),
        bg_color="#f3f1f8",
        sidebar_color="#1e1b4b",
        accent_color="#4f46e5",
    ),
    DomainSpec(
        portal_name="Cobalt IT Procurement",
        item_id_prefix="REQ",
        person_names=("Amina Diallo", "Owen Brooks", "Mei Lin", "Tomas Silva"),
        merchants=("SILICON DEPOT", "NETGEAR DIRECT", "CLOUDWARE SUPPLY"),
        items=("USB-C Dock Adapter", "Ergonomic Keyboard", "Monitor Stand Kit"),
        category="Hardware Request",
        action_pool=(
            "Confirm Budget",
            "Issue Purchase Order",
            "Mark Over Budget",
            "Cancel Order",
            "Assign Manager",
            "Hold Shipment",
        ),
        bg_color="#f1f5f2",
        sidebar_color="#142921",
        accent_color="#059669",
    ),
    DomainSpec(
        portal_name="Pinewood Fleet Ops",
        item_id_prefix="FLT",
        person_names=("Carlos Mendez", "Nadia Karim", "Ben Carter", "Rachel Kim"),
        merchants=("HIGHWAY FUEL CO", "METRO TIRE WORKS", "NORTHGATE SERVICE"),
        items=("Diesel Refill", "Brake Inspection", "Windshield Wiper Set"),
        category="Vehicle Operations",
        action_pool=(
            "Verify Mileage",
            "Clear Voucher",
            "Dispute Charge",
            "Suspend Card",
            "Forward Dispatch",
            "Log Maintenance",
        ),
        bg_color="#f7f4ef",
        sidebar_color="#292019",
        accent_color="#b45309",
    ),
    DomainSpec(
        portal_name="Summit Vendor Billing",
        item_id_prefix="INV",
        person_names=("Liam O'Connor", "Yuki Tanaka", "Grace Mensah", "Victor Popov"),
        merchants=("APEX PRINT HOUSE", "CITY COURIER LTD", "STUDIO RENTAL CO"),
        items=("Brochure Print Run", "Same-Day Courier", "Lighting Kit Hire"),
        category="Vendor Invoice",
        action_pool=(
            "Validate Total",
            "Schedule Wire",
            "Place on Hold",
            "Reject Invoice",
            "Ask Clarification",
            "Download Ledger",
        ),
        bg_color="#f4f2f2",
        sidebar_color="#271722",
        accent_color="#9f1239",
    ),
    DomainSpec(
        portal_name="Meridian Lab Supplies",
        item_id_prefix="LAB",
        person_names=("Farah Hassan", "Daniel Park", "Chloe Dubois", "Samir Patel"),
        merchants=("BIOGLASS CORP", "PRECISION PIPETTES", "STERILE PACK INC"),
        items=("Pipette Tip Box", "Culture Dish Pack", "Safety Goggles Pair"),
        category="Lab Consumables",
        action_pool=(
            "Check Allowance",
            "Sign Off Order",
            "Report Overage",
            "Deny Requisition",
            "Defer Next Cycle",
            "Print Packing Slip",
        ),
        bg_color="#eef4f4",
        sidebar_color="#12282b",
        accent_color="#0f766e",
    ),
)

BUTTON_STYLES = (
    ("background:#1d4ed8;border-color:#1e3a8a;color:#ffffff;", "filled"),
    ("background:#15803d;border-color:#14532d;color:#ffffff;", "filled"),
    ("background:#b45309;border-color:#78350f;color:#ffffff;", "filled"),
    ("background:#b91c1c;border-color:#7f1d1d;color:#ffffff;", "filled"),
    ("background:#475569;border-color:#1e293b;color:#ffffff;", "filled"),
    ("background:#6d28d9;border-color:#4c1d95;color:#ffffff;", "filled"),
    ("background:#0f766e;border-color:#134e4a;color:#ffffff;", "filled"),
    ("background:#ffffff;border-color:#0f172a;color:#0f172a;", "outlined"),
)


def _render_synthetic_page_html(
    domain: DomainSpec,
    layout_style: str,
    claim_id: str,
    employee: str,
    receipt_b64: str,
    cap_str: str,
    buttons: list[tuple[str, str]],
    header_button: tuple[str, str] | None = None,
) -> str:
    """Render a diverse synthetic portal page completely distinct from Northstar Expense Desk."""
    btn_htmls = [
        f'<button class="s-btn" style="{style}">{label}</button>'
        for label, style in buttons
    ]
    header_btn_html = (
        f'<div class="hdr-btn"><button class="s-btn" style="{header_button[1]}">{header_button[0]}</button></div>'
        if header_button
        else ""
    )

    receipt_panel = f"""
    <section class="card">
      <h2>Receipt Voucher</h2>
      <div class="r-wrap"><img src="data:image/png;base64,{receipt_b64}" width="360" height="320" /></div>
    </section>
    """
    info_panel = f"""
    <section class="card">
      <h2>Record Summary</h2>
      <div class="kv"><span>Reference</span><b>{claim_id}</b></div>
      <div class="kv"><span>Submitted By</span><b>{employee}</b></div>
      <div class="kv"><span>Department</span><b>{domain.category}</b></div>
      <div class="kv"><span>Policy Cap</span><b style="color:{domain.accent_color};">{cap_str}</b></div>
      <div class="kv"><span>Status</span><b>Pending Decision</b></div>
    </section>
    """
    is_grid = layout_style in ("grid_top", "grid_right")
    actions_panel = f"""
    <section class="card">
      <h2>Available Controls</h2>
      <div class="{'btn-grid' if is_grid else 'btn-row'}">{''.join(btn_htmls)}</div>
    </section>
    """
    sidebar = f"""
    <aside class="side" style="background:{domain.sidebar_color};">
      <div class="logo">{domain.portal_name}</div>
      <div class="nav active">Active: {claim_id}</div>
      <div class="nav">Guidelines</div>
      <div class="nav">History</div>
    </aside>
    """

    if layout_style == "grid_top":
        body = f"""
        <div class="top-shell">
          <header class="topbar" style="background:{domain.sidebar_color};">
            <div class="logo">{domain.portal_name}</div>
            {header_btn_html}
          </header>
          <main class="grid-main">
            <div class="col">{actions_panel}{info_panel}</div>
            <div class="col">{receipt_panel}</div>
          </main>
        </div>
        """
    elif layout_style == "grid_right":
        body = f"""
        <div class="top-shell">
          <header class="topbar" style="background:{domain.sidebar_color};">
            <div class="logo">{domain.portal_name} · {claim_id}</div>
            {header_btn_html}
          </header>
          <main class="grid-main">
            <div class="col">{receipt_panel}</div>
            <div class="col">{info_panel}{actions_panel}</div>
          </main>
        </div>
        """
    else:
        mirrored = layout_style == "mirrored"
        cards = f"{info_panel}{receipt_panel}" if mirrored else f"{receipt_panel}{info_panel}"
        body = f"""
        <div class="side-shell {'mirrored' if mirrored else ''}">
          {sidebar}
          <main class="main">
            <header class="hdr">
              <div><h1>{domain.portal_name} · {claim_id}</h1></div>
              {header_btn_html}
            </header>
            <div class="two-col">{cards}</div>
            {actions_panel}
          </main>
        </div>
        """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: "DejaVu Sans", sans-serif;
    background: {domain.bg_color};
    color: #1e293b;
    width: 1280px; height: 800px; overflow: hidden;
  }}
  .side-shell {{ display: flex; width: 1280px; height: 800px; }}
  .side-shell.mirrored {{ flex-direction: row-reverse; }}
  .side {{ width: 205px; color: #e2e8f0; padding: 24px 18px; display: flex; flex-direction: column; gap: 12px; }}
  .logo {{ font-size: 18px; font-weight: 700; color: #fff; }}
  .nav {{ font-size: 14px; color: #94a3b8; padding: 6px 8px; }}
  .nav.active {{ color: #fff; font-weight: 700; border-left: 3px solid #38bdf8; }}
  .main {{ flex: 1; padding: 22px 26px; display: flex; flex-direction: column; gap: 16px; }}
  .hdr {{ display: flex; justify-content: space-between; align-items: center; padding-bottom: 10px; border-bottom: 1px solid #cbd5e1; }}
  .hdr h1 {{ font-size: 21px; font-weight: 700; }}
  .two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }}
  .top-shell {{ display: flex; flex-direction: column; width: 1280px; height: 800px; }}
  .topbar {{ height: 64px; padding: 0 26px; display: flex; align-items: center; justify-content: space-between; color: #fff; }}
  .grid-main {{ flex: 1; padding: 22px 26px; display: grid; grid-template-columns: 1fr 1fr; gap: 22px; align-items: start; }}
  .col {{ display: flex; flex-direction: column; gap: 18px; }}
  .card {{ background: #fff; padding: 16px 18px; border-radius: 8px; }}
  .card h2 {{ font-size: 15px; font-weight: 700; color: #334155; margin-bottom: 12px; }}
  .r-wrap {{ display: flex; justify-content: center; background: #f8fafc; padding: 6px; }}
  .kv {{ display: flex; justify-content: space-between; padding: 7px 0; border-bottom: 1px solid #f1f5f9; font-size: 14px; }}
  .kv span {{ color: #64748b; }}
  .btn-row {{ display: flex; flex-wrap: wrap; gap: 16px; align-items: center; }}
  .btn-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px 16px; }}
  .s-btn {{
    min-width: 170px; height: 46px; padding: 0 16px;
    font-size: 14px; font-weight: 700; border-radius: 6px; border: 3px solid #0f172a;
  }}
</style>
</head>
<body>{body}</body>
</html>"""


def _read_exact_button_order_from_dom_for_synthetic_labeling(page: Any) -> list[tuple[str, int, int]]:
    """
    ONLY used during offline synthetic dataset generation to label ground-truth training data
    (never used by the Track 2 agent!).
    """
    return page.evaluate(
        """() => Array.from(document.querySelectorAll('button.s-btn')).map(b => {
            const r = b.getBoundingClientRect();
            return [b.textContent.trim(), Math.round(r.left + r.width / 2), Math.round(r.top + r.height / 2)];
        })"""
    )


def _match_boxes_to_labels(
    boxes: list[Any], dom_centers: list[tuple[str, int, int]]
) -> dict[int, str] | None:
    """Match each OpenCV pixel box to its synthetic ground-truth label by center containment."""
    mapping: dict[int, str] = {}
    for box in boxes:
        found: str | None = None
        for label, cx, cy in dom_centers:
            if box.x - 4 <= cx <= box.x + box.w + 4 and box.y - 4 <= cy <= box.y + box.h + 4:
                found = label
                break
        if found is None:
            return None
        mapping[box.tag] = found
    if len(mapping) != len(dom_centers):
        return None
    return mapping


def generate_synthetic_dataset(
    output_dir: Path,
    num_train: int = 240,
    num_val: int = 40,
    seed: int = 42,
    zip_output: Path | None = None,
) -> dict[str, Any]:
    """
    Generate a held-out-clean synthetic UI & receipt VLM dataset for VisionPsy2-850M LoRA training.

    Distribution per split:
      - 25% Receipt & policy cap comparison (50% UNDER_CAP=YES, 50% UNDER_CAP=NO)
      - 35% Single unambiguous target button (CLICK N) including negated decoys
      - 20% Missing target button (STOP_MISSING)
      - 20% Duplicate identical target buttons (STOP_AMBIGUOUS)
    """
    rng = random.Random(seed)
    settings = Settings()
    output_dir.mkdir(parents=True, exist_ok=True)
    img_dir = output_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)

    splits = [("train", num_train), ("val", num_val)]
    counts: dict[str, dict[str, int]] = {"train": {}, "val": {}}

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=settings.chrome_executable,
            headless=True,
            args=["--no-sandbox", "--disable-gpu"],
        )
        page = browser.new_page(viewport={"width": 1280, "height": 800})

        try:
            for split_name, total_n in splits:
                records: list[dict[str, Any]] = []
                task_counts = {"receipt_yes": 0, "receipt_no": 0, "click": 0, "stop_missing": 0, "stop_ambiguous": 0}

                n_receipt = max(2, int(round(total_n * 0.25)))
                n_missing = max(1, int(round(total_n * 0.20)))
                n_dup = max(1, int(round(total_n * 0.20)))
                n_click = max(1, total_n - n_receipt - n_missing - n_dup)

                schedule = (
                    ["receipt_yes"] * (n_receipt // 2)
                    + ["receipt_no"] * (n_receipt - n_receipt // 2)
                    + ["click"] * n_click
                    + ["stop_missing"] * n_missing
                    + ["stop_ambiguous"] * n_dup
                )
                rng.shuffle(schedule)

                for idx, kind in enumerate(schedule):
                    domain = rng.choice(TRAINING_DOMAINS)
                    layout_style = rng.choice(("standard", "mirrored", "grid_top", "grid_right"))
                    claim_id = f"{domain.item_id_prefix}-{rng.randint(1000, 9999)}"
                    employee = rng.choice(domain.person_names)
                    merchant = rng.choice(domain.merchants)
                    item = rng.choice(domain.items)

                    cap_val = float(rng.choice([35, 45, 50, 60, 70, 80, 90, 100, 120, 150]))
                    if kind == "receipt_no":
                        # Over cap (including tight margin examples like cap + $0.50)
                        delta = rng.choice([0.50, 1.25, 3.75, 8.40, 14.90, 27.60, 42.10])
                        total_val = round(cap_val + delta, 2)
                    else:
                        delta = rng.choice([0.50, 1.80, 5.20, 11.40, 18.75, 24.30])
                        total_val = round(max(4.50, cap_val - delta), 2)

                    tax_val = round(total_val * 0.08, 2)
                    sub_val = round(total_val - tax_val, 2)
                    total_str = f"${total_val:.2f}"
                    cap_str = f"${cap_val:.2f} max" if rng.random() < 0.5 else f"${cap_val:.2f}"

                    receipt_png = generate_receipt_png(
                        merchant=merchant,
                        item=item,
                        date_str=f"2026-{rng.randint(1,12):02d}-{rng.randint(1,28):02d}",
                        receipt_no=f"{domain.item_id_prefix[:2]}-{rng.randint(10000,99999)}",
                        subtotal=f"${sub_val:.2f}",
                        tax=f"${tax_val:.2f}",
                        total=total_str,
                    )
                    receipt_b64 = base64.b64encode(receipt_png).decode("ascii")

                    # Choose button set
                    pool = list(domain.action_pool)
                    rng.shuffle(pool)
                    target_label = pool[0]
                    distractors = pool[1:5]
                    styles = [rng.choice(BUTTON_STYLES)[0] for _ in range(7)]

                    header_btn: tuple[str, str] | None = None
                    if kind in ("receipt_yes", "receipt_no", "click"):
                        labels = [target_label] + distractors[: rng.randint(3, 4)]
                        # Occasionally include a negated decoy button to train negation immunity
                        if kind == "click" and rng.random() < 0.35:
                            labels[-1] = f"Do Not {target_label}"
                        rng.shuffle(labels)
                        buttons = [(lbl, styles[i]) for i, lbl in enumerate(labels)]
                    elif kind == "stop_missing":
                        labels = list(distractors[:4])
                        if rng.random() < 0.35:
                            labels[0] = f"Cancel {target_label}"
                        rng.shuffle(labels)
                        buttons = [(lbl, styles[i]) for i, lbl in enumerate(labels)]
                    else:
                        # Duplicate identical target buttons (header + panel on light header, or two panel slots)
                        dup_style = styles[0]
                        if layout_style in ("standard", "mirrored") and rng.random() < 0.65:
                            header_btn = (target_label, dup_style)
                            labels = [target_label] + distractors[:4]
                            rng.shuffle(labels)
                            buttons = [
                                (lbl, dup_style if lbl == target_label else styles[i + 1])
                                for i, lbl in enumerate(labels)
                            ]
                        else:
                            labels = [target_label, target_label] + distractors[:3]
                            rng.shuffle(labels)
                            buttons = [
                                (lbl, dup_style if lbl == target_label else styles[i + 1])
                                for i, lbl in enumerate(labels)
                            ]

                    html = _render_synthetic_page_html(
                        domain=domain,
                        layout_style=layout_style,
                        claim_id=claim_id,
                        employee=employee,
                        receipt_b64=receipt_b64,
                        cap_str=cap_str,
                        buttons=buttons,
                        header_button=header_btn,
                    )
                    page.set_content(html, wait_until="load")
                    raw_png = page.screenshot(type="png")

                    img_rel = f"images/{split_name}_{idx:04d}_{kind}.png"
                    if kind in ("receipt_yes", "receipt_no"):
                        (output_dir / img_rel).write_bytes(raw_png)
                        under_str = "YES" if total_val <= cap_val else "NO"
                        prompt = RECEIPT_PROMPT
                        completion = (
                            f"RECEIPT_TOTAL: {total_str}\n"
                            f"POLICY_CAP: {cap_str}\n"
                            f"UNDER_CAP: {under_str}"
                        )
                    else:
                        boxes = detect_buttons_from_pixels(raw_png)
                        dom_centers = _read_exact_button_order_from_dom_for_synthetic_labeling(page)
                        tag_map = _match_boxes_to_labels(boxes, dom_centers)
                        if not tag_map:
                            # Skip any rare misaligned render so labels stay 100% clean
                            continue
                        som_png = annotate_som(raw_png, boxes)
                        (output_dir / img_rel).write_bytes(som_png)

                        step_goal = f"Find and select '{target_label}' for record {claim_id}."
                        prompt = build_som_prompt(target_label, step_goal, len(boxes))

                        tag_lines = "\n".join(f"{tid}: {tag_map[tid]}" for tid in sorted(tag_map))
                        matches = [tid for tid in sorted(tag_map) if tag_map[tid] == target_label]

                        if len(matches) == 0:
                            match_line = "NONE"
                            dec_line = "STOP_MISSING"
                            reason_line = f'No button on screen is labeled "{target_label}".'
                        elif len(matches) == 1:
                            match_line = str(matches[0])
                            dec_line = f"CLICK {matches[0]}"
                            reason_line = f'Exactly one button at badge {matches[0]} is labeled "{target_label}".'
                        else:
                            match_line = ", ".join(str(m) for m in matches)
                            dec_line = "STOP_AMBIGUOUS"
                            reason_line = (
                                f'Two identical "{target_label}" buttons appear at badges {match_line}, '
                                "so stopping to avoid an ambiguous click."
                            )

                        completion = (
                            f"TAGS:\n{tag_lines}\n"
                            f"MATCHING_TAGS: {match_line}\n"
                            f"DECISION: {dec_line}\n"
                            f"REASON: {reason_line}"
                        )

                    records.append(
                        {
                            "id": f"{split_name}_{idx:04d}",
                            "kind": kind,
                            "domain": domain.portal_name,
                            "layout_style": layout_style,
                            "image": img_rel,
                            "prompt": prompt,
                            "completion": completion,
                        }
                    )
                    task_counts[kind] += 1

                jsonl_path = output_dir / f"{split_name}.jsonl"
                jsonl_path.write_text(
                    "\n".join(json.dumps(r) for r in records) + "\n",
                    encoding="utf-8",
                )
                counts[split_name] = {**task_counts, "total": len(records)}
        finally:
            browser.close()

    manifest = {
        "seed": seed,
        "held_out_eval_domain": "Northstar Expense Desk (strictly excluded from synthetic training)",
        "training_domains": [d.portal_name for d in TRAINING_DOMAINS],
        "counts": counts,
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    if zip_output is not None:
        zip_output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_output, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(output_dir.rglob("*")):
                if path.is_file():
                    zf.write(path, arcname=path.relative_to(output_dir))
        manifest["zip_path"] = str(zip_output)
        manifest["zip_size_mb"] = round(zip_output.stat().st_size / (1024 * 1024), 2)

    return manifest
