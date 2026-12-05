"""Generate demo cards: genuine ones and several kinds of forgeries.

    python tools/make_samples.py          # writes ./samples/*.jpg

Every card is rendered, then 'photographed' (rotation, noise, blur, JPEG) so the
detector is exercised on camera-like images rather than perfect digital art.
Forgeries are edited AFTER the capture, exactly like a real forger would.
"""
import os
import sys
from pathlib import Path

import cv2
import numpy as np
import qrcode
from PIL import Image, ImageDraw, ImageFont
from skimage import data

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from idsentinel import config, seal  # noqa: E402

W, H = config.CARD_W, config.CARD_H
OUT = Path(__file__).resolve().parents[1] / "samples"


def font(size, bold=False):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf" % ("-Bold" if bold else ""),
              "C:/Windows/Fonts/arial%s.ttf" % ("bd" if bold else ""),
              "/Library/Fonts/Arial%s.ttf" % (" Bold" if bold else "")):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def portrait(mirror=False, tweak=False):
    img = data.astronaut()[:, :, ::-1]  # RGB -> BGR (public-domain NASA photo)
    crop = img[5:305, 140:360]
    if mirror:
        crop = crop[:, ::-1]
    if tweak:
        crop = cv2.convertScaleAbs(crop, alpha=0.8, beta=-25)
    x0, y0, x1, y1 = config.PHOTO_BOX
    return cv2.resize(crop, (int((x1 - x0) * W), int((y1 - y0) * H)), interpolation=cv2.INTER_AREA)


def render_card(name, id_no, dept, expiry, photo, with_qr=True, key=None):
    card = Image.new("RGB", (W, H), (245, 247, 250))
    d = ImageDraw.Draw(card)
    d.rectangle([0, 0, W, 105], fill=(22, 50, 105))
    d.text((34, 26), config.INSTITUTION, font=font(40, True), fill="white")
    d.text((34, 72), "STUDENT IDENTITY CARD", font=font(20), fill=(190, 205, 235))
    d.rectangle([0, H - 14, W, H], fill=(22, 50, 105))
    x0, y0 = int(config.PHOTO_BOX[0] * W), int(config.PHOTO_BOX[1] * H)
    card.paste(Image.fromarray(photo[:, :, ::-1]), (x0, y0))
    for i, (lab, val) in enumerate([("NAME", name), ("ID NO", id_no),
                                    ("DEPARTMENT", dept), ("VALID TILL", expiry)]):
        y = 135 + i * 88
        d.text((318, y), lab, font=font(17), fill=(110, 120, 140))
        d.text((318, y + 22), val, font=font(30, True), fill=(20, 25, 40))
    pcrop = cv2.cvtColor(np.array(card)[:, :, ::-1], cv2.COLOR_BGR2RGB)  # keep as is
    card_bgr = np.array(card)[:, :, ::-1].copy()
    if with_qr:
        ph = seal.dhash(seal_crop(card_bgr))
        old = config.SECRET_KEY
        if key:
            config.SECRET_KEY = key
        payload = seal.make_payload(id_no, name, expiry, ph)
        config.SECRET_KEY = old
        qr = qrcode.QRCode(box_size=6, border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(payload)
        qr.make(fit=True)
        q = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        bx0, by0, bx1, by1 = config.QR_BOX
        q = q.resize((int((bx1 - bx0) * W), int((by1 - by0) * H)), Image.NEAREST)
        card.paste(q, (int(bx0 * W), int(by0 * H)))
    return np.array(card)[:, :, ::-1].copy()


def seal_crop(card_bgr):
    return card_bgr[int(config.PHOTO_BOX[1] * H):int(config.PHOTO_BOX[3] * H),
                    int(config.PHOTO_BOX[0] * W):int(config.PHOTO_BOX[2] * W)]


def capture(card, angle=3.0, seed=0, blur=0.7, noise=2.2):
    """Put the card on a table and 'photograph' it. Returns (canvas, M card->canvas)."""
    rng = np.random.default_rng(seed)
    CW, CH = 1100, 760
    bg = np.full((CH, CW, 3), (70, 85, 95), np.uint8)
    tex = cv2.GaussianBlur(rng.normal(0, 40, (CH, CW, 1)).astype(np.float32), (0, 0), 25)
    bg = np.clip(bg.astype(np.float32) + tex[..., None], 0, 255).astype(np.uint8)
    src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    c = np.float32([CW / 2, CH / 2])
    a = np.deg2rad(angle)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]], np.float32)
    dst = ((src - [W / 2, H / 2]) * 1.05) @ R.T + c + rng.uniform(-3, 3, (4, 2)).astype(np.float32)
    M = cv2.getPerspectiveTransform(src, dst.astype(np.float32))
    warped = cv2.warpPerspective(card, M, (CW, CH))
    mask = cv2.warpPerspective(np.full(card.shape[:2], 255, np.uint8), M, (CW, CH))
    canvas = np.where(mask[..., None] > 0, warped, bg)
    shade = np.linspace(0.93, 1.05, CW, dtype=np.float32)[None, :, None]
    canvas = np.clip(canvas.astype(np.float32) * shade, 0, 255)
    canvas = cv2.GaussianBlur(canvas, (0, 0), blur)
    canvas = np.clip(canvas + rng.normal(0, noise, canvas.shape), 0, 255).astype(np.uint8)
    return canvas, M


def save_jpg(img, name, quality=90, software=None):
    path = OUT / name
    im = Image.fromarray(img[:, :, ::-1])
    ex = Image.Exif()
    ex[271], ex[272] = "DemoCam", "DC-100"
    if software:
        ex[305] = software
    im.save(path, quality=quality, exif=ex)
    # round-trip so tampering later starts from the real JPEG
    return cv2.imread(str(path))


def paste_on_capture(canvas, M, layer_card, region_box):
    """Paste a card-space patch into the captured photo (post-capture edit)."""
    x0, y0, x1, y1 = [int(v) for v in (region_box[0] * W, region_box[1] * H, region_box[2] * W, region_box[3] * H)]
    layer = np.zeros_like(canvas)
    m = np.zeros(canvas.shape[:2], np.uint8)
    CWH = (canvas.shape[1], canvas.shape[0])
    L = cv2.warpPerspective(layer_card, M, CWH)
    mm = np.zeros((H, W), np.uint8)
    mm[y0:y1, x0:x1] = 255
    m = cv2.warpPerspective(mm, M, CWH)
    out = canvas.copy()
    out[m > 0] = L[m > 0]
    return out


def main():
    OUT.mkdir(exist_ok=True)
    future, past = "2028-06-30", "2024-05-31"

    # ---- genuine ------------------------------------------------------------
    g1 = render_card("ANITA MATHEW", "DU2023CS042", "Computer Science", future, portrait())
    g2 = render_card("RAHUL NAIR", "DU2022EC117", "Electronics", future, portrait(tweak=False))
    c1, M1 = capture(g1, angle=2.5, seed=1)
    save_jpg(c1, "genuine_01.jpg")
    c2, M2 = capture(g2, angle=-3.5, seed=2)
    save_jpg(c2, "genuine_02.jpg")

    # ---- fake 1: photo swapped after capture (QR copied intact) ---------------
    base = cv2.imread(str(OUT / "genuine_01.jpg"))
    swap = g1.copy()
    x0, y0 = int(config.PHOTO_BOX[0] * W), int(config.PHOTO_BOX[1] * H)
    p = portrait(mirror=True, tweak=True)
    swap[y0:y0 + p.shape[0], x0:x0 + p.shape[1]] = p
    edited = paste_on_capture(base, M1, swap, config.PHOTO_BOX)
    save_jpg(edited, "fake_photo_swap.jpg", quality=95)

    # ---- fake 2: printed ID number edited after capture ------------------------
    d = g1.copy()
    cv2.rectangle(d, (316, 243), (600, 284), (245, 247, 250), -1)
    pil = Image.fromarray(d[:, :, ::-1])
    ImageDraw.Draw(pil).text((318, 245), "DU2023CS777", font=font(30, True), fill=(20, 25, 40))
    d = np.array(pil)[:, :, ::-1].copy()
    edited = paste_on_capture(base, M1, d, (0.36, 0.44, 0.70, 0.54))
    save_jpg(edited, "fake_text_edit.jpg", quality=95)

    # ---- fake 3: forged QR signed with the wrong key ---------------------------
    f = render_card("VIKRAM SINGH", "DU2023ME201", "Mechanical", future, portrait(), key=b"attacker-key")
    cf, _ = capture(f, angle=1.5, seed=3)
    save_jpg(cf, "fake_forged_qr.jpg")

    # ---- fake 4: home-made card, no seal, saved from Photoshop ----------------
    n = render_card("JOHN DOE", "DU2023CS999", "Computer Science", future, portrait(), with_qr=False)
    cn, _ = capture(n, angle=-1.0, seed=4)
    save_jpg(cn, "fake_no_seal_photoshop.jpg", software="Adobe Photoshop 25.0")

    # ---- suspicious 1: genuine seal but expired --------------------------------
    e = render_card("MEERA JOSEPH", "DU2019BT008", "Biotechnology", past, portrait())
    ce, _ = capture(e, angle=2.0, seed=5)
    save_jpg(ce, "suspicious_expired.jpg")

    # ---- suspicious 2: genuine card, shaky / blurry photo -----------------------
    cb, _ = capture(g2, angle=4.0, seed=6, blur=4.5, noise=1.0)
    small = cv2.resize(cb, None, fx=0.45, fy=0.45, interpolation=cv2.INTER_AREA)
    save_jpg(small, "suspicious_blurry_lowres.jpg", quality=70)

    print("Samples written to", OUT)


if __name__ == "__main__":
    main()
