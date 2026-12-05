"""Command line usage:
    python cli.py samples/genuine_01.jpg
    python cli.py samples/                 # whole folder
    python cli.py card.jpg --json --no-seal-required --save-vis out/
"""
import argparse
import json
from pathlib import Path

import cv2

from idsentinel import analyze

ICON = {"pass": "[ OK ]", "warn": "[WARN]", "fail": "[FAIL]", "info": "[info]"}


def run(path, args):
    rep = analyze(path, require_seal=not args.no_seal_required)
    if args.save_vis:
        out = Path(args.save_vis)
        out.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out / f"{Path(path).stem}_annotated.jpg"), rep.annotated)
        cv2.imwrite(str(out / f"{Path(path).stem}_ela.jpg"), rep.ela_heatmap)
    if args.json:
        print(json.dumps({"file": str(path), **rep.to_dict()}, indent=2))
        return rep
    print(f"\n=== {Path(path).name}: {rep.verdict.upper()}  (risk {rep.risk_score}/100)")
    for f in rep.findings:
        print(f"  {ICON[f.status]} {f.check:<24} {f.detail}")
    return rep


def main():
    ap = argparse.ArgumentParser(description="ID-Sentinel: fake ID card detector")
    ap.add_argument("path", help="image file or folder of images")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--no-seal-required", action="store_true",
                    help="forensics-only mode for cards without a signed QR")
    ap.add_argument("--save-vis", metavar="DIR", help="save annotated + ELA images")
    args = ap.parse_args()
    p = Path(args.path)
    files = sorted(f for f in p.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png")) if p.is_dir() else [p]
    for f in files:
        run(f, args)


if __name__ == "__main__":
    main()
