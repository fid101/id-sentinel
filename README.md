# 🛡️ ID-Sentinel — Fake ID Card Detector

> Upload a photo or scan of an ID card → get **Genuine / Suspicious / Fake** in about a second, with plain-English reasons and visual proof of what was tampered.

Built for the **60-minute sprint hackathon** problem *"Fake ID Card Detector"*. Runs on a laptop CPU, needs **no training data, no GPU, no database and no internet**.

---

## 💡 The idea

Security staff glance at the photo, and a forger only has to make the photo *look right*. ID-Sentinel moves the trust from **"does it look right?"** to **"can it be proven?"** by combining two layers:

| Layer | What it does | Catches |
|---|---|---|
| **1. Signed Authenticity Seal** (our twist) | The card's QR holds `ID · Name · Expiry · photo fingerprint` signed with an HMAC. The verifier recomputes the fingerprint from the photo *on the card in front of it* and checks the signature, expiry and printed text. | Forged QRs, **QR copied from a real card onto another card**, swapped photos, edited printed text, expired cards. Works **offline**, no lookup. |
| **2. Image forensics** | Error Level Analysis normalised by edge strength, sensor-noise consistency, editor tags in metadata, face presence, blur/resolution gate. | Pasted or edited regions and Photoshop'd files, even on cards with no QR. |

Every check adds **risk points** and writes a human-readable reason. Total risk maps to the verdict: `<25` Genuine, `25-59` Suspicious, `≥60` Fake. A tampered result also shows **where** on the card the problem is.

```mermaid
flowchart LR
  A[Photo / scan] --> B[Find card + straighten]
  B --> C[Quality gate]
  B --> D[Metadata check]
  B --> E[Decode signed QR]
  E --> F[Signature + expiry]
  E --> G[Photo fingerprint match]
  B --> H[OCR ID vs sealed ID]
  B --> I[Face present?]
  B --> J[ELA + noise tamper maps]
  C & D & F & G & H & I & J --> K[Risk score 0-100]
  K --> L{Genuine / Suspicious / Fake + reasons}
```

---

## 🚀 Quick start (2 minutes)

```bash
git clone https://github.com/<your-username>/id-sentinel.git
cd id-sentinel
pip install -r requirements.txt
streamlit run app.py
```

Open http://localhost:8501 → pick a **demo card** from the sidebar (8 are included) or upload your own.

**Optional OCR cross-check** needs the Tesseract binary: `sudo apt install tesseract-ocr` · `brew install tesseract` · [Windows installer](https://github.com/UB-Mannheim/tesseract/wiki). Without it everything else still works.

**No-install option:** `docker build -t id-sentinel . && docker run -p 8501:8501 id-sentinel`

### Command line

```bash
python cli.py samples/                   # analyse the whole demo folder
python cli.py samples/fake_photo_swap.jpg
python cli.py card.jpg --json            # machine-readable output
python cli.py card.jpg --no-seal-required --save-vis out/   # cards without our QR
pytest -q                                # 12 tests
```

### As a library

```python
from idsentinel import analyze
rep = analyze("card.jpg")
print(rep.verdict, rep.risk_score)   # Fake 95
print(rep.reasons)                   # list of plain-English reasons
```

---

## 🧪 Demo results (included in `samples/`)

All cards are rendered, then "photographed" (rotation, background, sensor noise, blur, JPEG). Forgeries are edited **after** capture, like a real forger would.

| Sample | What was done | Verdict | Risk | Main evidence |
|---|---|---|---|---|
| `genuine_01.jpg` | Valid card | ✅ Genuine | 0 | Valid seal, photo matches, ID matches |
| `genuine_02.jpg` | Valid card, tilted | ✅ Genuine | 0 | Valid seal, photo matches |
| `suspicious_expired.jpg` | Valid seal, expired 2024 | ⚠️ Suspicious | 40 | Card expired |
| `suspicious_blurry_lowres.jpg` | Shaky, low-res photo | ⚠️ Suspicious | 40 | Too blurry to verify, seal unreadable |
| `fake_photo_swap.jpg` | New photo pasted, real QR kept | ⛔ Fake | 95 | Photo ≠ sealed fingerprint, ELA hot-spot |
| `fake_text_edit.jpg` | Printed ID number changed | ⛔ Fake | 60 | Printed ID ≠ sealed ID |
| `fake_forged_qr.jpg` | Attacker generated own QR | ⛔ Fake | 80 | QR signature invalid |
| `fake_no_seal_photoshop.jpg` | Home-made card from Photoshop | ⛔ Fake | 60 | Editor tag, no seal |

Regenerate them any time: `python tools/make_samples.py`.

---

## 🗂️ Project structure

```
app.py                  Streamlit UI (verdict, reasons, heat-maps, JSON download)
cli.py                  Command-line interface
idsentinel/
  config.py             Institution name, secret key, template boxes, thresholds
  seal.py               Signed-QR payload, photo dHash, QR decoding
  forensics.py          Card straightening, ELA, noise, EXIF, face, OCR
  detector.py           Runs all checks, scoring, verdict, annotated image
tools/make_samples.py   Generates genuine + forged demo cards (also shows how cards are issued)
tests/test_detector.py  End-to-end tests (verdicts, rotated, flat scan, explainability)
samples/                8 ready-made demo images
```

## ⚙️ Adapting to your campus

Edit `idsentinel/config.py`: institution name, `PHOTO_BOX` / `QR_BOX` (fractions of the card), `ID_REGEX`, thresholds. Set the signing key with `export IDS_SECRET=...`. Issue cards by embedding `seal.make_payload(id, name, expiry, dhash(photo))` as the QR (see `tools/make_samples.py`).

## ⚠️ Honest limitations

- It is a **screening aid for guards, not a court-grade verifier**. "Suspicious" means *send to manual check*.
- Cards **without** the signed seal can only be judged by forensics (use `--no-seal-required`); those signals are heuristic and thresholds were tuned on the synthetic samples. Real-world calibration on genuine scans would be the first next step.
- ELA works best on first-generation camera JPEGs; heavily re-shared images (WhatsApp, screenshots) weaken it, and the tool says so through the quality/metadata findings.
- The demo uses a symmetric HMAC key; production should use asymmetric signatures (e.g. Ed25519) so verifier devices cannot mint cards.
- Photo fingerprint tolerance is a trade-off: stricter catches look-alike swaps, looser tolerates bad lighting.

## 🛣️ Roadmap

Ed25519 seals · multi-template support · copy-move/clone detection · hologram/UV pattern checks · batch gate-scanning mode · liveness/selfie match against the card photo.

## 🧰 Tech

Python · OpenCV · NumPy · Pillow · Streamlit · Tesseract (optional) · qrcode · pytest.
Demo portrait: `skimage.data.astronaut()` (public domain, NASA). All names and IDs are fictional.

## 📄 License

MIT
