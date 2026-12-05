"""Orchestrates all checks and produces an explainable verdict."""
from dataclasses import dataclass, field, asdict
from datetime import date
from typing import List, Optional

import cv2
import numpy as np

from . import config, forensics as F, seal as S


@dataclass
class Finding:
    check: str
    status: str          # pass | warn | fail | info
    points: int          # risk points added (0 for pass/info)
    detail: str


@dataclass
class Report:
    verdict: str = "Genuine"
    risk_score: int = 0
    findings: List[Finding] = field(default_factory=list)
    seal_data: Optional[dict] = None
    card_image: Optional[np.ndarray] = None       # rectified card (BGR)
    annotated: Optional[np.ndarray] = None        # card with suspicious regions marked
    ela_heatmap: Optional[np.ndarray] = None

    @property
    def reasons(self):
        return [f"{f.check}: {f.detail}" for f in self.findings if f.status in ("warn", "fail")]

    def to_dict(self):
        return {"verdict": self.verdict, "risk_score": self.risk_score,
                "seal": self.seal_data, "findings": [asdict(f) for f in self.findings],
                "reasons": self.reasons}


def _load(image):
    """Accepts a path, raw bytes, or a BGR ndarray -> (bgr, raw_for_exif)."""
    if isinstance(image, np.ndarray):
        return image, None
    if isinstance(image, (bytes, bytearray)):
        raw = bytes(image)
        return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR), raw
    img = cv2.imread(str(image))
    if img is None:
        raise ValueError(f"Could not read image: {image}")
    return img, str(image)


def analyze(image, require_seal: Optional[bool] = None) -> Report:
    require_seal = config.REQUIRE_SEAL if require_seal is None else require_seal
    img, exif_src = _load(image)
    if img is None:
        raise ValueError("Unreadable image")
    rep = Report()
    add = lambda c, s, p, d: rep.findings.append(Finding(c, s, p if s in ("warn", "fail") else 0, d))

    # 1. Locate card -------------------------------------------------------
    card, found, M = F.rectify_card(img)
    rep.card_image = card
    add("Card detection", "pass" if found else "info",  0,
        "Card outline found and straightened." if found else
        "No clear card outline; analysing the whole image as the card.")

    # 2. Capture quality ---------------------------------------------------
    src_w = max(img.shape[:2])
    sharp = F.sharpness(card)
    if src_w < config.MIN_CARD_WIDTH_PX:
        add("Image quality", "warn", 10, f"Low resolution ({src_w}px); too small to verify security features.")
    elif sharp < config.MIN_SHARPNESS:
        add("Image quality", "warn", 15, f"Image is blurry (sharpness {sharp:.0f}); detail checks unreliable - rescan.")
    else:
        add("Image quality", "pass", 0, f"Resolution {src_w}px, sharpness {sharp:.0f}.")

    # 3. Metadata ----------------------------------------------------------
    software, has_exif = (F.exif_info(exif_src) if exif_src else (None, False))
    if software and any(k in software.lower() for k in config.EDITOR_SOFTWARE):
        add("Metadata", "fail", 30, f"File was saved by an image editor ('{software}').")
    elif not has_exif:
        add("Metadata", "info", 0, "No camera metadata (screenshot / re-saved / stripped).")
    else:
        add("Metadata", "pass", 0, "No editing software recorded in metadata.")

    # 4. Signed seal (QR) --------------------------------------------------
    seal_ok = False
    seal = None
    qr_text = S.decode_qr(card)
    if qr_text is None:
        if require_seal:
            add("Authenticity seal", "warn", 30, "No signed QR seal found - card cannot be proven genuine.")
        else:
            add("Authenticity seal", "info", 0, "No QR seal found (seal not required in this mode).")
    else:
        seal = S.parse_payload(qr_text)
        if seal is None:
            add("Authenticity seal", "fail", 55, "QR code present but not in the institution's format - likely a fake/replaced QR.")
        elif not seal.signature_ok:
            add("Authenticity seal", "fail", 80, "QR signature is INVALID - the QR was not issued by this institution.")
        else:
            seal_ok = True
            rep.seal_data = {"id": seal.id_no, "name": seal.name, "expiry": seal.expiry}
            add("Authenticity seal", "pass", 0, f"Valid signature for {seal.name} ({seal.id_no}).")
            try:
                exp = date.fromisoformat(seal.expiry)
                if exp < date.today():
                    add("Validity", "fail", 40, f"Card expired on {seal.expiry}.")
                else:
                    add("Validity", "pass", 0, f"Valid until {seal.expiry}.")
            except ValueError:
                add("Validity", "warn", 15, "Sealed expiry date is unreadable.")

            # photo bound to seal
            photo = F.crop_frac(card, config.PHOTO_BOX)
            dist = S.hamming(S.dhash(photo), seal.photo_hash)
            if dist > config.PHOTO_HASH_MAX_DIST:
                add("Photo binding", "fail", 60,
                    f"Photo does not match the sealed photo fingerprint (distance {dist}/64) - photo swapped or QR copied from another card.")
            else:
                add("Photo binding", "pass", 0, f"Photo matches sealed fingerprint (distance {dist}/64).")

    # 5. OCR cross-check (optional) ---------------------------------------
    text = F.ocr_text(card)
    if text is None:
        add("Printed text (OCR)", "info", 0, "OCR unavailable (install Tesseract to enable).")
    else:
        ids = F.find_ids(text)
        if seal_ok:
            if seal.id_no in ids:
                add("Printed text (OCR)", "pass", 0, "Printed ID number matches the sealed ID.")
            elif ids:
                add("Printed text (OCR)", "fail", 60, f"Printed ID '{ids[0]}' differs from sealed ID '{seal.id_no}' - text was edited.")
            else:
                add("Printed text (OCR)", "info", 0, "Could not read the ID number via OCR.")
        elif ids:
            add("Printed text (OCR)", "info", 0, f"Read ID number {ids[0]}.")
        else:
            add("Printed text (OCR)", "info", 0, "No ID number in expected format was read.")

    # 6. Face present ------------------------------------------------------
    nfaces = F.face_found(F.crop_frac(card, config.PHOTO_BOX))
    if nfaces == 0:
        add("Photo content", "warn", 20, "No clear human face detected in the photo area.")
    elif nfaces > 1:
        add("Photo content", "warn", 10, "More than one face detected in the photo area.")
    else:
        add("Photo content", "pass", 0, "One clear face detected in the photo area.")

    # 7. Tamper forensics --------------------------------------------------
    biggest, hot_total, ela_mask, heat = F.ela_analysis(img, M, ignore_boxes=[config.QR_BOX])
    rep.ela_heatmap = heat
    if biggest >= 3 or hot_total >= 6:
        add("Tamper analysis (ELA)", "fail", 35, f"{int(hot_total)} blocks (largest cluster {biggest}) have a different compression history from the rest of the card - pasted/edited area.")
    elif biggest >= 1 and hot_total >= 2:
        add("Tamper analysis (ELA)", "warn", 10, "Small inconsistent compression spots found.")
    else:
        add("Tamper analysis (ELA)", "pass", 0, "Compression is uniform across the card.")

    nbad, noise_mask = F.noise_inconsistency(img, M)
    if nbad >= 4:
        add("Noise consistency", "fail", 30, f"{nbad} flat areas have a different sensor-noise level - likely painted over / pasted.")
    elif nbad >= 2:
        add("Noise consistency", "warn", 10, f"{nbad} flat areas have unusual noise.")
    else:
        add("Noise consistency", "pass", 0, "Sensor noise is consistent across the card.")

    # 8. Verdict -----------------------------------------------------------
    rep.risk_score = int(min(100, sum(f.points for f in rep.findings)))
    if rep.risk_score >= config.FAKE_AT:
        rep.verdict = "Fake"
    elif rep.risk_score >= config.SUSPICIOUS_AT:
        rep.verdict = "Suspicious"
    else:
        rep.verdict = "Genuine"
    if require_seal and not seal_ok and rep.verdict == "Genuine":
        rep.verdict = "Suspicious"

    # annotated overlay ----------------------------------------------------
    ann = card.copy()
    overlay = ann.copy()
    overlay[ela_mask] = (0, 0, 255)
    overlay[noise_mask] = (0, 140, 255)
    ann = cv2.addWeighted(overlay, 0.45, ann, 0.55, 0)
    rep.annotated = ann
    return rep
