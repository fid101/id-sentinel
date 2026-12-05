"""Signed QR 'authenticity seal'.

Payload  : ID|NAME|EXPIRY(YYYY-MM-DD)|PHOTO_DHASH(16 hex)|SIGNATURE(16 hex)
Signature: first 8 bytes of HMAC-SHA256 over the first four fields.
Binding the photo hash into the signed payload means a genuine QR copied onto a
different card (or a swapped photo) is detected without any database lookup.
"""
import hashlib
import hmac
from dataclasses import dataclass

import cv2
import numpy as np

from . import config


def dhash(img_bgr: np.ndarray) -> int:
    """64-bit difference hash - tolerant to blur, noise and JPEG."""
    g = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    g = cv2.GaussianBlur(g, (5, 5), 0)
    s = cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (s[:, 1:] > s[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def _sig(fields: str) -> str:
    return hmac.new(config.SECRET_KEY, fields.encode(), hashlib.sha256).hexdigest()[:16]


def make_payload(id_no: str, name: str, expiry: str, photo_hash: int) -> str:
    body = f"{id_no}|{name}|{expiry}|{photo_hash:016x}"
    return f"{body}|{_sig(body)}"


@dataclass
class Seal:
    id_no: str
    name: str
    expiry: str
    photo_hash: int
    signature_ok: bool


def parse_payload(text: str):
    parts = text.split("|")
    if len(parts) != 5:
        return None
    try:
        body = "|".join(parts[:4])
        return Seal(parts[0], parts[1], parts[2], int(parts[3], 16),
                    hmac.compare_digest(_sig(body), parts[4]))
    except ValueError:
        return None


def decode_qr(card_bgr: np.ndarray):
    """Try the expected QR area first, then the whole card, at a few scales."""
    h, w = card_bgr.shape[:2]
    x0, y0, x1, y1 = config.QR_BOX
    pad = 0.05
    roi = card_bgr[int(max(0, y0 - pad) * h):int(min(1, y1 + pad) * h),
                   int(max(0, x0 - pad) * w):int(min(1, x1 + pad) * w)]
    det = cv2.QRCodeDetector()
    for img in (roi, card_bgr):
        for scale in (1.0, 1.5, 2.0, 0.7):
            im = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            for variant in (im, cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)):
                try:
                    txt, _, _ = det.detectAndDecode(variant)
                except cv2.error:
                    continue
                if txt:
                    return txt
    return None
