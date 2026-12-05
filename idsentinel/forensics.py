"""Image-forensics building blocks (all CPU, no training data needed)."""
import io
import re

import cv2
import numpy as np
from PIL import Image

from . import config


# ---------------------------------------------------------------- card finding
def rectify_card(img: np.ndarray):
    """Find the card outline and warp it to a flat, fixed-size rectangle.
    Returns (card_bgr, found_outline, M) where M maps original pixels -> card pixels."""
    h, w = img.shape[:2]
    scale = 800 / max(h, w)
    small = cv2.resize(img, None, fx=scale, fy=scale) if scale < 1 else img.copy()
    s = small.shape[1] / w
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (7, 7), 0)
    masks = []
    # strategy 1: colour distance from the background (median of the image border)
    lab = cv2.cvtColor(cv2.GaussianBlur(small, (9, 9), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    border = np.concatenate([lab[:8].reshape(-1, 3), lab[-8:].reshape(-1, 3),
                             lab[:, :8].reshape(-1, 3), lab[:, -8:].reshape(-1, 3)])
    dist = np.linalg.norm(lab - np.median(border, axis=0), axis=2)
    dist8 = np.clip(dist * 4, 0, 255).astype(np.uint8)
    _, dm = cv2.threshold(dist8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    masks.append(cv2.morphologyEx(dm, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8)))
    edges = cv2.Canny(gray, 30, 100)
    masks.append(cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)))
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    masks.append(otsu)
    masks.append(255 - otsu)
    best = None
    for m in masks:
        cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:3]:
            c = cv2.convexHull(c)
            area = cv2.contourArea(c)
            if area < 0.2 * small.shape[0] * small.shape[1] or area > 0.97 * small.shape[0] * small.shape[1]:
                continue
            (cx, cy), (rw, rh), ang = cv2.minAreaRect(c)
            ratio = max(rw, rh) / max(1.0, min(rw, rh))
            fill = area / max(1.0, rw * rh)
            if 1.3 < ratio < 1.9 and fill > 0.85:
                best = cv2.boxPoints(((cx, cy), (rw, rh), ang))
                break
        if best is not None:
            break
    if best is None:
        M0 = np.array([[config.CARD_W / w, 0, 0], [0, config.CARD_H / h, 0], [0, 0, 1]], np.float64)
        return cv2.resize(img, (config.CARD_W, config.CARD_H)), False, M0
    pts = (best / s).astype(np.float32)
    # order: tl, tr, br, bl
    idx = np.argsort(pts[:, 1])
    top, bot = pts[idx[:2]], pts[idx[2:]]
    top, bot = top[np.argsort(top[:, 0])], bot[np.argsort(bot[:, 0])]
    quad = np.array([top[0], top[1], bot[1], bot[0]], np.float32)
    # make sure the long side is horizontal
    if np.linalg.norm(quad[0] - quad[1]) < np.linalg.norm(quad[0] - quad[3]):
        quad = np.roll(quad, -1, axis=0)
    dst = np.array([[0, 0], [config.CARD_W, 0], [config.CARD_W, config.CARD_H],
                    [0, config.CARD_H]], np.float32)
    M = cv2.getPerspectiveTransform(quad, dst)
    return cv2.warpPerspective(img, M, (config.CARD_W, config.CARD_H)), True, M


def crop_frac(img, box):
    h, w = img.shape[:2]
    x0, y0, x1, y1 = box
    return img[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]


# ------------------------------------------------------------------ quality
def sharpness(card):
    return float(cv2.Laplacian(cv2.cvtColor(card, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


# ---------------------------------------------------------------------- EXIF
def exif_info(path_or_bytes):
    """Returns (software_tag or None, has_exif: bool)."""
    try:
        src = io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, bytes) else path_or_bytes
        im = Image.open(src)
        ex = im.getexif()
        software = ex.get(305)  # 0x0131 Software
        for k in ("Software", "software"):
            if not software and k in im.info:
                software = im.info[k]
        return (str(software) if software else None), bool(len(ex))
    except Exception:
        return None, False


# ----------------------------------------------------------------------- ELA
def ela_map(card, quality=90):
    """Error Level Analysis: re-save as JPEG and measure the difference.
    Regions pasted / edited after the original compression light up."""
    ok, buf = cv2.imencode(".jpg", card, [cv2.IMWRITE_JPEG_QUALITY, quality])
    re_ = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    diff = cv2.absdiff(card, re_).astype(np.float32).mean(axis=2)
    return cv2.GaussianBlur(diff, (0, 0), 2)


def _to_card(m, M):
    return cv2.warpPerspective(m, M, (config.CARD_W, config.CARD_H), flags=cv2.INTER_AREA)


def ela_analysis(orig, M, ignore_boxes=()):
    """ELA computed on the ORIGINAL pixels (warping would destroy the JPEG block
    grid), mapped to card space and normalised by local edge strength - because
    sharp text/edges always have a higher error level than flat paper.
    A block is 'hot' when its error-per-edge ratio is far above the card's norm,
    i.e. it went through a different compression history than its surroundings.
    Returns (biggest_cluster_blocks, hot_blocks, hot_mask, heatmap_bgr)."""
    ela = _to_card(ela_map(orig), M)
    g = cv2.cvtColor(orig, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gs = cv2.GaussianBlur(g, (0, 0), 1.5)
    grad = cv2.GaussianBlur(cv2.magnitude(cv2.Sobel(gs, cv2.CV_32F, 1, 0),
                                          cv2.Sobel(gs, cv2.CV_32F, 0, 1)), (0, 0), 2)
    grad = _to_card(grad, M)
    bs = 24
    h, w = ela.shape
    gh, gw = h // bs, w // bs
    blk = lambda a: a[:gh * bs, :gw * bs].reshape(gh, bs, gw, bs).mean(axis=(1, 3))
    E, G = blk(ela), blk(grad)
    ratio = E / (G + 8.0)
    use = np.zeros((gh, gw), bool)
    use[2:-2, 2:-2] = True                      # ignore card border / background
    use &= G > 3.0                              # need some structure to judge
    for (x0, y0, x1, y1) in ignore_boxes:       # QR modules are naturally 'hot'
        use[int(y0 * gh):int(np.ceil(y1 * gh)), int(x0 * gw):int(np.ceil(x1 * gw))] = False
    hot = np.zeros((gh, gw), bool)
    if use.sum() > 10:
        thr = max(0.025, 6.0 * float(np.median(ratio[use])))
        hot = use & (ratio > thr)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(hot.astype(np.uint8), connectivity=8)
    biggest = int(stats[1:, cv2.CC_STAT_AREA].max()) if n > 1 else 0
    mask = cv2.resize(hot.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST).astype(bool)
    vis = np.clip(ela / max(1e-3, np.percentile(ela, 99.5)) * 255, 0, 255).astype(np.uint8)
    heat = cv2.applyColorMap(vis, cv2.COLORMAP_INFERNO)
    return biggest, float(hot.sum()), mask, heat


# --------------------------------------------------------------------- noise
def noise_inconsistency(orig, M):
    """Flat blocks of one camera/scanner share the same sensor-noise level.
    Blocks with a very different level were probably pasted or painted over."""
    g = cv2.cvtColor(orig, cv2.COLOR_BGR2GRAY).astype(np.float32)
    hp = _to_card(np.abs(g - cv2.GaussianBlur(g, (0, 0), 1.5)), M)
    gs = cv2.GaussianBlur(g, (0, 0), 1.0)
    grad = _to_card(cv2.magnitude(cv2.Sobel(gs, cv2.CV_32F, 1, 0), cv2.Sobel(gs, cv2.CV_32F, 0, 1)), M)
    g = hp
    bs = 24
    h, w = g.shape
    pts, sig = [], []
    for y in range(0, h - bs, bs):
        for x in range(0, w - bs, bs):
            if grad[y:y + bs, x:x + bs].mean() < 6.0:  # flat only
                pts.append((x, y))
                sig.append(1.4826 * np.median(hp[y:y + bs, x:x + bs]))
    if len(sig) < 20:
        return 0, np.zeros((h, w), bool)
    sig = np.array(sig)
    med = np.median(sig)
    mad = np.median(np.abs(sig - med)) + 0.15
    bad = np.abs(sig - med) / (1.4826 * mad) > 5
    mask = np.zeros((h, w), bool)
    for (x, y), b in zip(pts, bad):
        if b:
            mask[y:y + bs, x:x + bs] = True
    return int(bad.sum()), mask


# ---------------------------------------------------------------------- face
_FACE = None


def face_found(photo):
    global _FACE
    if _FACE is None:
        _FACE = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    g = cv2.cvtColor(photo, cv2.COLOR_BGR2GRAY)
    g = cv2.resize(g, None, fx=300 / g.shape[1], fy=300 / g.shape[1])
    faces = _FACE.detectMultiScale(g, 1.1, 4, minSize=(50, 50))
    return len(faces)


# ----------------------------------------------------------------------- OCR
def ocr_text(card):
    """Returns text or None when Tesseract is not installed."""
    try:
        import pytesseract
        g = cv2.cvtColor(card, cv2.COLOR_BGR2GRAY)
        g = cv2.resize(g, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        return pytesseract.image_to_string(g, config="--psm 6")
    except Exception:
        return None


def find_ids(text):
    return re.findall(config.ID_REGEX, (text or "").replace(" ", "").upper())
