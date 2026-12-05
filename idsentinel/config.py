"""Central configuration. Edit to match your institution's card template."""
import os

INSTITUTION = "DEMO UNIVERSITY"

# Secret used to sign / verify the QR "authenticity seal".
# In production keep this on the issuing server only (or use asymmetric signatures).
SECRET_KEY = os.environ.get("IDS_SECRET", "demo-secret-change-me").encode()

# Normalised card size after perspective correction (CR80 ratio 85.6 x 54 mm)
CARD_W, CARD_H = 856, 540

# Photo and QR positions as fractions of the card (x0, y0, x1, y1) - template-specific
PHOTO_BOX = (0.04, 0.27, 0.34, 0.92)
QR_BOX = (0.72, 0.52, 0.97, 0.93)

# ID number format of the institution (used for the OCR cross-check)
ID_REGEX = r"DU\d{4}[A-Z]{2}\d{3}"

# Thresholds
MIN_CARD_WIDTH_PX = 500        # below this the scan is too small to verify
MIN_SHARPNESS = 40.0           # Laplacian variance of the card
PHOTO_HASH_MAX_DIST = 14       # max Hamming distance (of 64 bits) photo vs. sealed hash
EDITOR_SOFTWARE = ("photoshop", "gimp", "canva", "pixlr", "paint", "affinity",
                   "snapseed", "picsart", "lightroom", "photopea", "illustrator")

# Verdict thresholds on the 0-100 risk score
SUSPICIOUS_AT = 25
FAKE_AT = 60

# If True a card without a valid signed seal can never be "Genuine"
REQUIRE_SEAL = True
