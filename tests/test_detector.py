"""Run with:  pytest -q      (samples are regenerated if missing)"""
import subprocess
import sys
from pathlib import Path

import cv2
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from idsentinel import analyze, forensics  # noqa: E402

S = ROOT / "samples"


@pytest.fixture(scope="session", autouse=True)
def _samples():
    if not (S / "genuine_01.jpg").exists():
        subprocess.check_call([sys.executable, str(ROOT / "tools" / "make_samples.py")])


@pytest.mark.parametrize("name,expected", [
    ("genuine_01.jpg", "Genuine"),
    ("genuine_02.jpg", "Genuine"),
    ("fake_photo_swap.jpg", "Fake"),
    ("fake_text_edit.jpg", "Fake"),
    ("fake_forged_qr.jpg", "Fake"),
    ("fake_no_seal_photoshop.jpg", "Fake"),
    ("suspicious_expired.jpg", "Suspicious"),
    ("suspicious_blurry_lowres.jpg", "Suspicious"),
])
def test_samples(name, expected):
    assert analyze(S / name).verdict == expected


def test_flat_scan_without_background_still_genuine(tmp_path):
    """A scanner image where the card fills the whole frame."""
    img = cv2.imread(str(S / "genuine_01.jpg"))
    card, found, _ = forensics.rectify_card(img)
    assert found
    p = tmp_path / "flat.jpg"
    cv2.imwrite(str(p), card, [cv2.IMWRITE_JPEG_QUALITY, 90])
    assert analyze(p).verdict == "Genuine"


def test_rotated_card_still_genuine(tmp_path):
    img = cv2.imread(str(S / "genuine_02.jpg"))
    h, w = img.shape[:2]
    R = cv2.getRotationMatrix2D((w / 2, h / 2), 7, 1.0)
    rot = cv2.warpAffine(img, R, (w, h), borderValue=(70, 85, 95))
    p = tmp_path / "rot.jpg"
    cv2.imwrite(str(p), rot, [cv2.IMWRITE_JPEG_QUALITY, 90])
    assert analyze(p).verdict == "Genuine"


def test_forensics_only_mode_on_sealless_card():
    rep = analyze(S / "fake_no_seal_photoshop.jpg", require_seal=False)
    assert rep.verdict != "Genuine"          # Photoshop tag still raises risk


def test_report_is_explainable():
    rep = analyze(S / "fake_photo_swap.jpg")
    assert rep.reasons and "Photo binding" in " ".join(rep.reasons)
