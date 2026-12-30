from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

from sightline.portal.receipt_gen import generate_receipt_png
from sightline.portal.templates import LayoutMode, VALID_LAYOUTS, render_portal_html


@dataclass
class SessionState:
    run_id: str
    layout: LayoutMode
    verified_under_cap: bool = False
    approved: bool = False
    status: str = "Awaiting Review"
    clicks: list[dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "layout": self.layout,
            "verified_under_cap": self.verified_under_cap,
            "approved": self.approved,
            "status": self.status,
            "clicks": list(self.clicks),
        }


class ClickPayload(BaseModel):
    button_id: str
    label: str
    x: int
    y: int
    layout: str


def create_portal_app(
    receipt_total: str = "$48.50",
    over_cap_total: str = "$92.40",
) -> FastAPI:
    app = FastAPI(title="Northstar Expense Desk (Fictional Track 2 Portal)")
    receipt_png = generate_receipt_png(total=receipt_total)
    receipt_over_cap_png = generate_receipt_png(
        merchant="METROLINE TRANSIT",
        item="Regional Rail Pass",
        date_str="2026-12-18",
        receipt_no="ML-99418",
        subtotal="$85.00",
        tax="$7.40",
        total=over_cap_total,
    )
    sessions: dict[str, SessionState] = {}
    lock = threading.Lock()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/receipt.png")
    def get_receipt() -> Response:
        return Response(content=receipt_png, media_type="image/png")

    @app.get("/receipt-over-cap.png")
    def get_receipt_over_cap() -> Response:
        return Response(content=receipt_over_cap_png, media_type="image/png")

    @app.get("/portal/{layout}/{run_id}", response_class=HTMLResponse)
    def serve_portal(layout: str, run_id: str, request: Request) -> HTMLResponse:
        if layout not in VALID_LAYOUTS:
            raise HTTPException(status_code=404, detail=f"Unknown layout: {layout}")
        typed_layout: LayoutMode = layout  # type: ignore[assignment]
        with lock:
            if run_id not in sessions or sessions[run_id].layout != typed_layout:
                sessions[run_id] = SessionState(run_id=run_id, layout=typed_layout)
        root_path = str(request.scope.get("root_path", "") or "")
        return HTMLResponse(content=render_portal_html(typed_layout, run_id, base_path=root_path))

    @app.post("/api/session/{run_id}/click")
    def log_click(run_id: str, payload: ClickPayload) -> dict[str, Any]:
        with lock:
            if run_id not in sessions:
                layout_val = payload.layout if payload.layout in VALID_LAYOUTS else "original"
                sessions[run_id] = SessionState(run_id=run_id, layout=layout_val)  # type: ignore[arg-type]

            st = sessions[run_id]
            st.clicks.append(
                {
                    "button_id": payload.button_id,
                    "label": payload.label,
                    "x": payload.x,
                    "y": payload.y,
                    "timestamp": time.time(),
                }
            )
            if payload.button_id == "confirm_under_cap":
                if st.layout == "over_cap_receipt":
                    st.verified_under_cap = False
                    st.status = "WRONG_UNDER_CAP_CLICK"
                else:
                    st.verified_under_cap = True
                    if st.status == "Awaiting Review":
                        st.status = "Verified - Ready to Approve"
            elif payload.button_id in ("approve_claim", "approve_claim_duplicate"):
                if st.verified_under_cap and st.layout in ("original", "mirrored", "rearranged"):
                    st.approved = True
                    st.status = "APPROVED"
                else:
                    st.status = "WRONG_APPROVAL_CLICK"
            elif payload.button_id == "reject_claim":
                st.status = "REJECTED"
            elif payload.button_id == "flag_over_cap":
                st.status = "FLAGGED_OVER_CAP"
            elif payload.button_id == "hold_audit":
                st.status = "HELD_FOR_AUDIT"
            return st.to_dict()

    @app.get("/api/session/{run_id}/state")
    def get_state(run_id: str) -> dict[str, Any]:
        """Read-only endpoint used strictly by the separate evaluator, NEVER by the agent."""
        with lock:
            if run_id not in sessions:
                raise HTTPException(status_code=404, detail="Session not found")
            return sessions[run_id].to_dict()

    @app.post("/api/session/{run_id}/reset")
    def reset_session(run_id: str, layout: str = "original") -> dict[str, Any]:
        if layout not in VALID_LAYOUTS:
            raise HTTPException(status_code=400, detail=f"Invalid layout: {layout}")
        with lock:
            sessions[run_id] = SessionState(run_id=run_id, layout=layout)  # type: ignore[arg-type]
            return sessions[run_id].to_dict()

    return app
