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


def _rects_intersect(
    a: tuple[int, int, int, int], b: tuple[int, int, int, int]
) -> bool:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    return not (ax2 <= bx1 or bx2 <= ax1 or ay2 <= by1 or by2 <= ay1)


def _filter_button_contours(
    contours: list[np.ndarray],
    gray: np.ndarray,
    img_w: int,
    img_h: int,
    min_width: int,
    max_width: int,
    min_height: int,
    max_height: int,
    min_rectangularity: float,
    min_contrast_std: float,
) -> list[tuple[int, int, int, int]]:
    rects: list[tuple[int, int, int, int]] = []
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        if not (min_width <= w <= max_width and min_height <= h <= max_height):
            continue
        if w > img_w * 0.5 or h > img_h * 0.2:
            continue

        area = cv2.contourArea(cnt)
        rectangularity = area / max(w * h, 1)
        if rectangularity < min_rectangularity:
            continue

        # Verify interior has text/label contrast (not an empty solid bar)
        roi_gray = gray[y + 4 : y + h - 4, x + 6 : x + w - 6]
        if roi_gray.size == 0:
            continue
        if float(np.std(roi_gray)) < min_contrast_std:
            continue

        rects.append((x, y, w, h))
    return rects


def _has_crisp_border(gray: np.ndarray, x: int, y: int, w: int, h: int) -> bool:
    """Check whether all 4 edges of a light/outlined button have strong border pixels."""
    pad = 2
    top = gray[y : y + pad, x + 4 : x + w - 4]
    bottom = gray[y + h - pad : y + h, x + 4 : x + w - 4]
    left = gray[y + 4 : y + h - 4, x : x + pad]
    right = gray[y + 4 : y + h - 4, x + w - pad : x + w]
    if any(side.size == 0 for side in (top, bottom, left, right)):
        return False
    return all(float(np.min(side)) < 140.0 and float(np.mean(side)) < 170.0 for side in (top, bottom, left, right))


def detect_buttons_from_pixels(
    png_bytes: bytes,
    min_width: int = 95,
    max_width: int = 380,
    min_height: int = 32,
    max_height: int = 72,
) -> list[DetectedBox]:
    """
    Detect clickable button bounding boxes strictly from raw screenshot pixels.

    Handles both filled buttons (colored/dark) and crisp bordered light buttons.
    Zero DOM, zero JS, zero accessibility tree, zero hardcoded coordinates.
    """
    arr = np.frombuffer(png_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        raise ValueError("Failed to decode PNG screenshot")

    img_h, img_w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)

    # Pass 1: filled medium-to-dark or saturated UI controls
    dark_mask = (gray < 175).astype(np.uint8) * 255
    sat_mask = ((hsv[:, :, 1] > 45) & (hsv[:, :, 2] < 235)).astype(np.uint8) * 255
    combined = cv2.bitwise_or(dark_mask, sat_mask)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    closed = cv2.morphologyEx(combined, cv2.MORPH_CLOSE, kernel)

    contours_filled, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    raw_rects = _filter_button_contours(
        contours_filled,
        gray,
        img_w,
        img_h,
        min_width,
        max_width,
        min_height,
        max_height,
        min_rectangularity=0.78,
        min_contrast_std=18.0,
    )

    # Pass 2: crisp outlined light-background buttons (e.g. white fill + dark border)
    edges = cv2.Canny(gray, 80, 180)
    edge_closed = cv2.morphologyEx(
        edges, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    )
    contours_outlined, _ = cv2.findContours(
        edge_closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    for cnt in contours_outlined:
        x, y, w, h = cv2.boundingRect(cnt)
        if not (min_width <= w <= max_width and min_height <= h <= max_height):
            continue
        if w > img_w * 0.5 or h > img_h * 0.2:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.03 * peri, True)
        if not (4 <= len(approx) <= 8):
            continue
        area = cv2.contourArea(cnt)
        if area / max(w * h, 1) < 0.85:
            continue
        if not _has_crisp_border(gray, x, y, w, h):
            continue
        roi_gray = gray[y + 4 : y + h - 4, x + 6 : x + w - 6]
        if roi_gray.size == 0 or float(np.std(roi_gray)) < 18.0:
            continue
        # Ensure interior is predominantly light (distinguishing from Pass 1 fills)
        if float(np.median(roi_gray)) >= 195.0:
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


def choose_badge_position(
    box: DetectedBox,
    bw: int,
    bh: int,
    img_w: int,
    img_h: int,
    all_boxes: list[DetectedBox],
    placed_badges: list[tuple[int, int, int, int]],
) -> tuple[int, int]:
    """
    Choose a badge (bx, by) coordinate that stays inside bounds and avoids overlapping
    any detected button or previously placed badge.
    """
    box_rects = [(b.x, b.y, b.x + b.w, b.y + b.h) for b in all_boxes]
    candidates = [
        (box.x - 2, box.y - bh - 3),                          # above top-left
        (box.x + box.w - bw + 2, box.y - bh - 3),             # above top-right
        (box.x - bw - 4, box.y + (box.h - bh) // 2),          # left outside
        (box.x + box.w + 4, box.y + (box.h - bh) // 2),       # right outside
        (box.x - 2, box.y + box.h + 3),                       # below bottom-left
        (box.x + box.w - bw + 2, box.y + box.h + 3),          # below bottom-right
    ]

    for cx, cy in candidates:
        rect = (cx, cy, cx + bw, cy + bh)
        if cx < 2 or cy < 2 or cx + bw > img_w - 2 or cy + bh > img_h - 2:
            continue
        if any(_rects_intersect(rect, br) for br in box_rects):
            continue
        if any(_rects_intersect(rect, pb) for pb in placed_badges):
            continue
        return cx, cy

    # Fallback: clamped above/inside top-left corner if all exterior slots are blocked
    fx = min(max(2, box.x - 2), max(2, img_w - bw - 2))
    fy = min(max(2, box.y - bh - 2), max(2, img_h - bh - 2))
    return fx, fy


def annotate_som(png_bytes: bytes, boxes: list[DetectedBox]) -> bytes:
    """
    Overlay numbered Set-of-Mark outlines and collision-aware digit-only tag badges.

    Uses digit-only badges (no brackets) placed outside buttons without overlapping
    neighboring controls so button labels stay fully readable.
    """
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    img_w, img_h = img.size
    draw = ImageDraw.Draw(img)
    font = _load_badge_font(18)

    placed_badges: list[tuple[int, int, int, int]] = []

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

        bx, by = choose_badge_position(box, bw, bh, img_w, img_h, boxes, placed_badges)
        placed_badges.append((bx, by, bx + bw, by + bh))

        draw.rectangle([bx, by, bx + bw, by + bh], fill=(250, 204, 21), outline=(15, 23, 42), width=2)
        tx = bx + (bw - tw) // 2 - bbox[0]
        ty = by + (bh - th) // 2 - bbox[1]
        draw.text((tx, ty), label, fill=(15, 23, 42), font=font)

    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()
