from __future__ import annotations

import io
from PIL import Image, ImageDraw, ImageFont


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def generate_receipt_png(
    merchant: str = "METROLINE TRANSIT",
    item: str = "Monthly Commuter Pass",
    date_str: str = "2026-12-18",
    receipt_no: str = "ML-99142",
    subtotal: str = "$45.00",
    tax: str = "$3.50",
    total: str = "$48.50",
) -> bytes:
    """Render a fictional scanned thermal receipt as PNG bytes."""
    w, h = 360, 320
    img = Image.new("RGB", (w, h), (247, 244, 236))
    draw = ImageDraw.Draw(img)

    # Subtle paper border
    draw.rectangle([8, 8, w - 9, h - 9], outline=(210, 204, 190), width=2)

    title_font = _load_font(20, bold=True)
    body_font = _load_font(15, bold=False)
    total_font = _load_font(20, bold=True)
    small_font = _load_font(13, bold=False)

    ink = (30, 34, 42)
    muted = (85, 92, 104)

    y = 24
    draw.text((28, y), merchant, fill=ink, font=title_font)
    y += 30
    draw.text((28, y), "FICTIONAL TEST RECEIPT", fill=muted, font=small_font)
    y += 24
    draw.line([(24, y), (w - 24, y)], fill=(170, 165, 155), width=1)
    y += 16

    rows = [
        ("Date:", date_str),
        ("Receipt #:", receipt_no),
        ("Item:", item),
    ]
    for k, v in rows:
        draw.text((28, y), f"{k} {v}", fill=ink, font=body_font)
        y += 26

    y += 6
    draw.line([(24, y), (w - 24, y)], fill=(170, 165, 155), width=1)
    y += 14

    draw.text((28, y), f"Subtotal:            {subtotal}", fill=ink, font=body_font)
    y += 24
    draw.text((28, y), f"Tax:                  {tax}", fill=ink, font=body_font)
    y += 28
    draw.line([(24, y), (w - 24, y)], fill=ink, width=2)
    y += 14
    draw.text((28, y), f"TOTAL:       {total}", fill=(15, 23, 42), font=total_font)
    y += 34
    draw.text((28, y), "PAID - CORP CARD **** 4242", fill=muted, font=small_font)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
