from __future__ import annotations

import io
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


@dataclass(frozen=True)
class DetectedBox:
    tag: int
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.w // 2, self.y + self.h // 2)

    def to_dict(self) -> dict[str, int]:
        cx, cy = self.center
        return {
            "tag": self.tag,
            "x": self.x,
            "y": self.y,
            "w": self.w,
            "h": self.h,
            "cx": cx,
            "cy": cy,
        }


def _iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ax2, ay2 = ax1 + aw, ay1 + ah
    bx2, by2 = bx1 + bw, by1 + bh
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    union = aw * ah + bw * bh - inter
    return inter / max(union, 1)


def detect_buttons_from_pixels(
    png_bytes: bytes,
    min_width: int = 110,
    max_width: int = 380,
    min_height: int = 34,
    max_height: int = 72,
) -> list[DetectedBox]:
    """
    Detect clickable button bounding boxes strictly from raw screenshot pixels.

    Zero DOM, zero JS, zero accessibility tree, zero hardcoded coordinates.
    """
    arr = np.frombuffer(png_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        raise ValueError("Failed to decode PNG screenshot")

    img_h, img_w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)

    # Mask 1: filled medium-to-dark UI controls (covers colored and neutral buttons)
    dark_mask = (gray < 175).astype(np.uint8) * 255
    # Mask 2: saturated UI controls (covers bright colored buttons)
    sat_mask = ((hsv[:, :, 1] > 45) & (hsv[:, :, 2] < 235)).astype(np.uint8) * 255

    combined = cv2.bitwise_or(dark_mask, sat_mask)
    # Close small gaps caused by light button text strokes inside the button rectangle
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    closed = cv2.morphologyEx(combined, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    raw_rects: list[tuple[int, int, int, int]] = []

    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        if not (min_width <= w <= max_width and min_height <= h <= max_height):
            continue
        # Reject full-width bars or edge artifacts
        if w > img_w * 0.5 or h > img_h * 0.2:
            continue

        area = cv2.contourArea(cnt)
        rectangularity = area / max(w * h, 1)
        if rectangularity < 0.78:
            continue

        # Ensure the candidate contains internal label contrast (text pixels inside)
        roi_gray = gray[y + 4 : y + h - 4, x + 6 : x + w - 6]
        if roi_gray.size == 0:
            continue
        if float(np.std(roi_gray)) < 18.0:
            continue

        raw_rects.append((x, y, w, h))

    # Non-maximum suppression to deduplicate overlapping contours
    raw_rects.sort(key=lambda r: r[2] * r[3], reverse=True)
    kept: list[tuple[int, int, int, int]] = []
    for r in raw_rects:
        if all(_iou(r, k) < 0.5 for k in kept):
            kept.append(r)

    # Deterministic reading order: group by horizontal rows (35px bucket), then left-to-right
    kept.sort(key=lambda r: (r[1] // 35, r[0]))

    return [
        DetectedBox(tag=i + 1, x=x, y=y, w=w, h=h)
        for i, (x, y, w, h) in enumerate(kept)
    ]


def _load_badge_font(size: int = 16) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def annotate_som(png_bytes: bytes, boxes: list[DetectedBox]) -> bytes:
    """
    Overlay numbered Set-of-Mark outlines and non-occluding tag badges onto a screenshot.

    Uses clean digit-only badges (no brackets) placed just above each button's top-left corner
    so button text stays readable and closing brackets are never misread as digits.
    """
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    draw = ImageDraw.Draw(img)
    font = _load_badge_font(18)

    for box in boxes:
        draw.rectangle(
            [box.x - 2, box.y - 2, box.x + box.w + 2, box.y + box.h + 2],
            outline=(250, 204, 21),
            width=3,
        )
        label = str(box.tag)
        bbox = draw.textbbox((0, 0), label, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        pad_x, pad_y = 7, 3
        bw = max(24, tw + pad_x * 2)
        bh = max(22, th + pad_y * 2)

        bx = max(2, box.x - 2)
        by = max(2, box.y - bh - 2)
        draw.rectangle([bx, by, bx + bw, by + bh], fill=(250, 204, 21), outline=(15, 23, 42), width=2)
        tx = bx + (bw - tw) // 2 - bbox[0]
        ty = by + (bh - th) // 2 - bbox[1]
        draw.text((tx, ty), label, fill=(15, 23, 42), font=font)

    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()
