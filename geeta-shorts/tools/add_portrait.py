#!/usr/bin/env python3
"""
Register a canonical reference portrait for a character — this is what LOCKS
the character's face so it stops changing between scenes.

Usage:
    python tools/add_portrait.py krishna path/to/krishna.png
    python tools/add_portrait.py krishna ref.jpg --box 0.5 0.4 0.18
        (--box cx cy half  — all as fractions of width, to crop a face out of
         a wider image; cx/cy are the centre, half is half the crop size)

The image can come from anywhere: a frame you liked from an earlier run, a
Gemini/Midjourney render, concept art you commissioned, a photo of a painting.
Head-and-shoulders, face clearly visible, neutral-ish expression works best.

It is saved to assets/characters/<id>.png, which is the path the character
bible already points at, so the pipeline picks it up automatically.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "steps"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("character", help="character id from content/characters.json")
    ap.add_argument("image", help="source image file")
    ap.add_argument("--box", nargs=3, type=float, metavar=("CX", "CY", "HALF"),
                    help="crop a square out of a wider image, as fractions of width")
    ap.add_argument("--size", type=int, default=512)
    a = ap.parse_args()

    from PIL import Image
    bible = json.loads((ROOT / "content/characters.json").read_text(encoding="utf-8"))
    if a.character not in bible["characters"]:
        sys.exit(f"Unknown character '{a.character}'. Known: "
                 f"{', '.join(bible['characters'])}")

    src = Path(a.image)
    if not src.exists():
        sys.exit(f"No such image: {src}")
    im = Image.open(src).convert("RGB")

    if a.box:
        W, H = im.size
        cx, cy, half = int(a.box[0] * W), int(a.box[1] * H), int(a.box[2] * W)
        im = im.crop((max(0, cx - half), max(0, cy - half),
                      min(W, cx + half), min(H, cy + half)))
    else:  # centre square
        W, H = im.size
        s = min(W, H)
        im = im.crop(((W - s) // 2, (H - s) // 2, (W + s) // 2, (H + s) // 2))

    out_dir = ROOT / "assets" / "characters"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{a.character}.png"
    im.resize((a.size, a.size), Image.LANCZOS).save(out)

    # make sure the bible points at it
    ent = bible["characters"][a.character]
    ent["reference_image"] = f"assets/characters/{a.character}.png"
    (ROOT / "content/characters.json").write_text(
        json.dumps(bible, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"✓ {a.character} reference saved → {out}")
    print("  Enable the lock with  images.ip_adapter: true  in config.yaml")


if __name__ == "__main__":
    main()
