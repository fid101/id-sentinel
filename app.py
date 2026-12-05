"""ID-Sentinel web UI  ->  streamlit run app.py"""
import json
from pathlib import Path

import cv2
import numpy as np
import streamlit as st

from idsentinel import analyze, config

st.set_page_config(page_title="ID-Sentinel", page_icon="🛡️", layout="wide")

COLORS = {"Genuine": ("#0f9d58", "✅"), "Suspicious": ("#f4a300", "⚠️"), "Fake": ("#d93025", "⛔")}
STATUS = {"pass": "✅", "warn": "⚠️", "fail": "❌", "info": "ℹ️"}
SAMPLES = sorted((Path(__file__).parent / "samples").glob("*.jpg"))

st.title("🛡️ ID-Sentinel — Fake ID Card Detector")
st.caption("Upload a photo or scan of an ID card. Get a verdict (Genuine / Suspicious / Fake) "
           "with the evidence behind it.")

with st.sidebar:
    st.header("Input")
    mode = st.radio("Source", ["Sample cards", "Upload image", "Use camera"])
    data, label = None, ""
    if mode == "Sample cards":
        if not SAMPLES:
            st.warning("Run `python tools/make_samples.py` first.")
        else:
            pick = st.selectbox("Pick a demo card", SAMPLES, format_func=lambda p: p.stem)
            data, label = pick.read_bytes(), pick.name
    elif mode == "Upload image":
        up = st.file_uploader("ID card photo / scan", type=["jpg", "jpeg", "png", "webp"])
        if up:
            data, label = up.getvalue(), up.name
    else:
        cam = st.camera_input("Hold the card flat, fill the frame")
        if cam:
            data, label = cam.getvalue(), "camera.jpg"
    st.divider()
    require_seal = st.toggle("Institution issues signed QR seal", value=True,
                             help="OFF = forensics-only mode for ordinary cards without our signed QR.")
    st.caption(f"Template: **{config.INSTITUTION}**")

if data is None:
    st.info("Choose a sample, upload a card image, or use the camera to begin.")
    st.stop()

with st.spinner("Analysing…"):
    rep = analyze(data, require_seal=require_seal)

color, icon = COLORS[rep.verdict]
st.markdown(
    f"""<div style="padding:18px 24px;border-radius:12px;background:{color};color:white;">
    <span style="font-size:2rem;font-weight:700;">{icon} {rep.verdict.upper()}</span>
    <span style="float:right;font-size:1.2rem;">Risk score: <b>{rep.risk_score}/100</b></span></div>""",
    unsafe_allow_html=True)
st.progress(rep.risk_score / 100)

left, right = st.columns([1, 1])
with left:
    st.subheader("Why this verdict")
    if rep.reasons:
        for r in rep.reasons:
            st.markdown(f"- {r}")
    else:
        st.success("All checks passed — no tampering evidence found.")
    if rep.seal_data:
        st.caption(f"Sealed identity: **{rep.seal_data['name']}** · {rep.seal_data['id']} · valid till {rep.seal_data['expiry']}")
    with st.expander("All checks", expanded=True):
        for f in rep.findings:
            st.markdown(f"{STATUS[f.status]} **{f.check}** — {f.detail}"
                        + (f" _(+{f.points})_" if f.points else ""))
    st.download_button("Download JSON report", json.dumps(rep.to_dict(), indent=2),
                       file_name=f"{Path(label).stem}_report.json", mime="application/json")
with right:
    rgb = lambda im: cv2.cvtColor(im, cv2.COLOR_BGR2RGB)
    t1, t2, t3 = st.tabs(["Straightened card", "Suspicious regions", "ELA heat-map"])
    t1.image(rgb(rep.card_image))
    t2.image(rgb(rep.annotated),
             caption="Red = compression anomaly · Orange = noise anomaly")
    t3.image(rgb(rep.ela_heatmap),
             caption="Bright areas were saved differently from the rest of the card")
