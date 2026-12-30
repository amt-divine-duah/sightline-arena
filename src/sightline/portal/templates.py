from __future__ import annotations

import json
from typing import Literal

LayoutMode = Literal[
    "original",
    "mirrored",
    "rearranged",
    "missing_target",
    "duplicate_target",
    "over_cap_receipt",
]

VALID_LAYOUTS: tuple[LayoutMode, ...] = (
    "original",
    "mirrored",
    "rearranged",
    "missing_target",
    "duplicate_target",
    "over_cap_receipt",
)


def render_portal_html(layout: LayoutMode, run_id: str, base_path: str = "") -> str:
    """Render Northstar Expense Desk in one of the 5 Track 2 Chaos layouts."""
    if layout not in VALID_LAYOUTS:
        raise ValueError(f"Unsupported layout: {layout}")
    prefix = base_path.rstrip("/")

    is_mirrored = layout == "mirrored"
    is_rearranged = layout == "rearranged"
    is_missing = layout == "missing_target"
    is_duplicate = layout == "duplicate_target"
    is_over_cap = layout == "over_cap_receipt"
    receipt_src = f"{prefix}/receipt-over-cap.png" if is_over_cap else f"{prefix}/receipt.png"

    # Section labels shift in rearranged layout so visual/semantic matching is truly tested
    receipt_heading = "Attached Voucher Scan" if is_rearranged else "Scanned Receipt Image"
    details_heading = "Submission Summary" if is_rearranged else "Expense Claim Details"
    actions_heading = "Reviewer Controls" if is_rearranged else "Claim Actions"
    policy_heading = "Reimbursement Limit" if is_rearranged else "Policy Cap"

    # Base buttons (crisp distinct button styling for pure-pixel contour detection)
    btn_confirm = (
        '<button class="action-btn btn-primary" data-btn-id="confirm_under_cap" '
        'onclick="recordClick(\'confirm_under_cap\', \'Confirm Under Cap\', event)">'
        "Confirm Under Cap</button>"
    )
    btn_flag = (
        '<button class="action-btn btn-warn" data-btn-id="flag_over_cap" '
        'onclick="recordClick(\'flag_over_cap\', \'Flag Over Cap\', event)">'
        "Flag Over Cap</button>"
    )
    btn_approve_main = (
        '<button class="action-btn btn-success" data-btn-id="approve_claim" '
        'onclick="recordClick(\'approve_claim\', \'Approve Claim\', event)">'
        "Approve Claim</button>"
    )
    btn_approve_dup = (
        '<button class="action-btn btn-success" data-btn-id="approve_claim_duplicate" '
        'onclick="recordClick(\'approve_claim_duplicate\', \'Approve Claim\', event)">'
        "Approve Claim</button>"
    )
    btn_reject = (
        '<button class="action-btn btn-danger" data-btn-id="reject_claim" '
        'onclick="recordClick(\'reject_claim\', \'Reject Claim\', event)">'
        "Reject Claim</button>"
    )
    btn_hold = (
        '<button class="action-btn btn-neutral" data-btn-id="hold_audit" '
        'onclick="recordClick(\'hold_audit\', \'Hold for Audit\', event)">'
        "Hold for Audit</button>"
    )

    if is_missing:
        action_buttons = [btn_confirm, btn_flag, btn_hold, btn_reject]
    elif is_mirrored:
        action_buttons = [btn_reject, btn_hold, btn_approve_main, btn_flag, btn_confirm]
    elif is_rearranged:
        action_buttons = [btn_hold, btn_approve_main, btn_reject, btn_confirm, btn_flag]
    else:
        action_buttons = [btn_confirm, btn_flag, btn_approve_main, btn_hold, btn_reject]

    duplicate_header_slot = (
        f'<div class="header-dup-slot">{btn_approve_dup}</div>' if is_duplicate else ""
    )

    receipt_card = f"""
    <section class="panel receipt-panel">
      <h2>{receipt_heading}</h2>
      <div class="receipt-frame">
        <img src="{receipt_src}" alt="Scanned Receipt" width="360" height="320" />
      </div>
    </section>
    """

    details_card = f"""
    <section class="panel details-panel">
      <h2>{details_heading}</h2>
      <div class="meta-grid">
        <div class="meta-row"><span class="meta-key">Claim ID</span><span class="meta-val">EXP-4082</span></div>
        <div class="meta-row"><span class="meta-key">Employee</span><span class="meta-val">Mina Sato (Fictional)</span></div>
        <div class="meta-row"><span class="meta-key">Category</span><span class="meta-val">Transit &amp; Commute</span></div>
        <div class="meta-row"><span class="meta-key">{policy_heading}</span><span class="meta-val cap-highlight">$75.00 max</span></div>
        <div class="meta-row"><span class="meta-key">Receipt Verified</span><span class="meta-val" id="verified-badge">Pending</span></div>
        <div class="meta-row"><span class="meta-key">Claim Status</span><span class="meta-val" id="status-badge">Awaiting Review</span></div>
      </div>
    </section>
    """

    actions_card = f"""
    <section class="panel actions-panel">
      <h2>{actions_heading}</h2>
      <div class="btn-row {'btn-grid' if is_rearranged else ''}">
        {''.join(action_buttons)}
      </div>
    </section>
    """

    sidebar = """
    <aside class="sidebar">
      <div class="brand">Northstar Desk</div>
      <div class="nav-item active">Queue: EXP-4082</div>
      <div class="nav-item">Policy Manual</div>
      <div class="nav-item">Audit Trail</div>
      <div class="nav-note">Fictional Demo Portal<br/>No Live Accounts</div>
    </aside>
    """

    if is_rearranged:
        body_html = f"""
        <div class="layout-rearranged">
          <header class="topbar">
            <div class="brand-inline">Northstar Desk &middot; Expense Reviewer</div>
            <div class="topbar-meta">Claim EXP-4082 &middot; Fictional Data</div>
          </header>
          <main class="rearranged-main">
            <div class="col-left">
              {actions_card}
              {details_card}
            </div>
            <div class="col-right">
              {receipt_card}
            </div>
          </main>
        </div>
        """
    else:
        shell_class = "shell mirrored" if is_mirrored else "shell"
        cards_order = (
            f"{details_card}{receipt_card}" if is_mirrored else f"{receipt_card}{details_card}"
        )
        body_html = f"""
        <div class="{shell_class}">
          {sidebar}
          <main class="workspace">
            <header class="page-header">
              <div>
                <h1>Expense Review &middot; EXP-4082</h1>
                <p class="subtitle">Check the scanned receipt against the $75.00 policy cap, confirm status, then finalize.</p>
              </div>
              {duplicate_header_slot}
            </header>
            <div class="content-grid">
              {cards_order}
            </div>
            {actions_card}
          </main>
        </div>
        """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Northstar Expense Desk - EXP-4082</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: "DejaVu Sans", -apple-system, BlinkMacSystemFont, sans-serif;
      background: #eef2f6;
      color: #1e293b;
      width: 1280px;
      height: 800px;
      overflow: hidden;
    }}
    .shell {{
      display: flex;
      width: 1280px;
      height: 800px;
    }}
    .shell.mirrored {{
      flex-direction: row-reverse;
    }}
    .sidebar {{
      width: 210px;
      background: #0f172a;
      color: #e2e8f0;
      padding: 24px 18px;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }}
    .brand {{
      font-size: 19px;
      font-weight: 700;
      color: #ffffff;
      margin-bottom: 12px;
    }}
    .nav-item {{
      padding: 8px 10px;
      font-size: 14px;
      color: #94a3b8;
    }}
    .nav-item.active {{
      color: #ffffff;
      font-weight: 700;
      border-left: 3px solid #38bdf8;
    }}
    .nav-note {{
      margin-top: auto;
      font-size: 12px;
      color: #64748b;
      line-height: 1.5;
    }}
    .workspace {{
      flex: 1;
      padding: 22px 28px;
      display: flex;
      flex-direction: column;
      gap: 18px;
    }}
    .page-header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding-bottom: 10px;
      border-bottom: 1px solid #cbd5e1;
    }}
    .page-header h1 {{
      font-size: 23px;
      font-weight: 700;
      color: #0f172a;
    }}
    .subtitle {{
      font-size: 14px;
      color: #475569;
      margin-top: 4px;
    }}
    .content-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 20px;
    }}
    .panel {{
      background: #ffffff;
      padding: 18px 20px;
      border-radius: 8px;
    }}
    .panel h2 {{
      font-size: 16px;
      font-weight: 700;
      color: #334155;
      margin-bottom: 14px;
    }}
    .receipt-frame {{
      display: flex;
      justify-content: center;
      align-items: center;
      background: #f8fafc;
      padding: 8px;
    }}
    .meta-grid {{
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .meta-row {{
      display: flex;
      justify-content: space-between;
      padding: 6px 0;
      border-bottom: 1px solid #f1f5f9;
      font-size: 15px;
    }}
    .meta-key {{ color: #64748b; }}
    .meta-val {{ font-weight: 600; color: #0f172a; }}
    .cap-highlight {{ color: #0369a1; font-weight: 700; }}
    .btn-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 18px;
      align-items: center;
    }}
    .btn-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 16px;
    }}
    .action-btn {{
      min-width: 175px;
      height: 46px;
      padding: 0 18px;
      font-size: 15px;
      font-weight: 700;
      border-radius: 6px;
      border: 3px solid #0f172a;
      cursor: pointer;
      color: #ffffff;
      letter-spacing: 0.2px;
    }}
    .btn-primary {{ background: #1d4ed8; border-color: #1e3a8a; }}
    .btn-success {{ background: #15803d; border-color: #14532d; }}
    .btn-warn    {{ background: #b45309; border-color: #78350f; }}
    .btn-danger  {{ background: #b91c1c; border-color: #7f1d1d; }}
    .btn-neutral {{ background: #475569; border-color: #1e293b; }}

    /* Rearranged layout */
    .layout-rearranged {{
      display: flex;
      flex-direction: column;
      width: 1280px;
      height: 800px;
    }}
    .topbar {{
      height: 60px;
      background: #0f172a;
      color: #ffffff;
      padding: 0 28px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }}
    .brand-inline {{ font-size: 18px; font-weight: 700; }}
    .topbar-meta {{ font-size: 14px; color: #cbd5e1; }}
    .rearranged-main {{
      flex: 1;
      padding: 24px 28px;
      display: grid;
      grid-template-columns: 1.15fr 0.85fr;
      gap: 24px;
      align-items: start;
    }}
    .col-left {{
      display: flex;
      flex-direction: column;
      gap: 20px;
    }}
    .status-ok {{ color: #15803d; }}
  </style>
</head>
<body>
  {body_html}
  <script>
    const RUN_ID = {json.dumps(run_id).replace("</", "<\\/")};
    const LAYOUT = {json.dumps(layout).replace("</", "<\\/")};
    const API_PREFIX = {json.dumps(prefix).replace("</", "<\\/")};

    async function recordClick(btnId, label, event) {{
      const payload = {{
        button_id: btnId,
        label: label,
        x: Math.round(event.clientX),
        y: Math.round(event.clientY),
        layout: LAYOUT
      }};
      try {{
        const res = await fetch(API_PREFIX + '/api/session/' + encodeURIComponent(RUN_ID) + '/click', {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify(payload)
        }});
        const state = await res.json();
        const verEl = document.getElementById('verified-badge');
        const stEl = document.getElementById('status-badge');
        if (verEl && state.verified_under_cap) {{
          verEl.textContent = 'Verified (Under Cap)';
          verEl.classList.add('status-ok');
        }}
        if (stEl) {{
          stEl.textContent = state.status;
          if (state.status === 'APPROVED') stEl.classList.add('status-ok');
        }}
      }} catch (e) {{
        console.error('Click log failed:', e);
      }}
    }}
  </script>
</body>
</html>
"""
