#!/usr/bin/env python3
"""Hand-built demo video from real evidence. Ledger-style slides
rendered with PIL, assembled with ffmpeg. No generated footage."""
import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE / "out" / "video"
PAPER = (244, 236, 217)
INK = (26, 23, 16)
FADED = (92, 85, 70)
VERMILLION = (179, 58, 31)
GREEN = (46, 93, 58)
W, H = 1920, 1080


def font(size, bold=False, mono=False):
    names = []
    if mono:
        names = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
                 if bold else
                 "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]
    else:
        names = ["/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
                 if bold else
                 "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    for n in names:
        if Path(n).exists():
            return ImageFont.truetype(n, size)
    return ImageFont.load_default()


def slide(title, lines, stamp=None, stamp_color=VERMILLION):
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    d.rectangle([60, 60, W - 60, H - 60], outline=INK, width=3)
    d.rectangle([72, 72, W - 72, H - 72], outline=INK, width=1)
    y = 150
    d.text((140, y), title, font=font(72, bold=True), fill=INK)
    y += 130
    d.line([140, y, W - 140, y], fill=INK, width=3)
    y += 50
    for line, size, color, mono in lines:
        d.text((140, y), line, font=font(size, mono=mono), fill=color)
        y += int(size * 1.55)
    if stamp:
        d.rectangle([W - 560, 150, W - 140, 240],
                    outline=stamp_color, width=6)
        d.text((W - 520, 172), stamp, font=font(52, bold=True),
               fill=stamp_color)
    return img


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    # Numbers below are the final merged state (Qualia upgrades,
    # main eb7d94e), checked against repo/README.md and evidence JSON.
    # Recheck every figure against the README before re-rendering
    # after any later evidence change.
    slides = [
        (8, slide("Context Autopsy", [
            ("One folder. One Savant prompt. Every citation checked.", 42, FADED, False),
            ("", 30, INK, False),
            ("$ python3 context_autopsy.py /path/to/your/folder", 40, INK, True),
        ])),
        (14, slide("Auditing Celery itself", [
            ("646 files \u00b7 1,759,854 tokens \u00b7 --passes 2", 50, INK, True),
            ("9 real contradictions, open on GitHub.", 52, VERMILLION, True),
            ("SECURITY.md supports only 5.4.x; repo is 5.7.0.", 44, INK, False),
            ("README still advertises celery[riak], removed in 5.0.", 44, INK, False),
        ], stamp="VERIFIED", stamp_color=GREEN)),
        (14, slide("Passes accumulate, cached", [
            ("Pass 1: 7 verified \u00b7 $0.1939 list", 50, INK, True),
            ("Pass 2: 99.99% cached \u00b7 $0.0225", 52, VERMILLION, True),
            ("+3 new real contradictions. Union: 10 verified,", 44, INK, False),
            ("9 real, 1 context-misread, 2 rejected. All published.", 44, FADED, False),
        ])),
        (14, slide("Non-leaky benchmark v2", [
            ("20 planted pairs, no ID codes.", 48, INK, True),
            ("Full context: 8/20 and 12/20", 52, VERMILLION, True),
            ("128K BM25 retrieval: 2/20, twice.", 52, INK, True),
            ("Retrieval held both sides of only 2 of 20 pairs.", 44, FADED, False),
        ])),
        (14, slide("The flagship corpus", [
            ("366 files \u00b7 3,686,068 tokens, one request", 48, INK, True),
            ("Four passes union to 9/9 known contradictions.", 48, VERMILLION, True),
            ("Honest control: 64K retrieval matched one pass, 3/9.", 44, FADED, False),
            ("Ranges overlap. The table is in the repo.", 44, FADED, False),
        ])),
        (12, slide("Code disposes", [
            ("Deterministic verifier re-checks every quote on disk.", 42, INK, False),
            ("--baseline gates pull requests in CI. Exit 0/1/2.", 42, INK, False),
            ("51/51 tests. Offline replay: 9 verified, 4 rejected.", 42, FADED, False),
        ], stamp="REJECTED")),
        (10, slide("Run it on your folder", [
            ("Sample corpus included. Mock run needs no key.", 44, INK, False),
            ("", 30, INK, False),
            ("github.com/bO-05/context-autopsy", 48, VERMILLION, True),
        ])),
    ]
    list_file = OUT / "slides.txt"
    entries = []
    for i, (dur, img) in enumerate(slides):
        p = OUT / f"slide_{i:02d}.png"
        img.save(p)
        entries.append(f"file '{p.name}'\nduration {dur}")
    entries.append(f"file 'slide_{len(slides)-1:02d}.png'")
    list_file.write_text("\n".join(entries))
    out_mp4 = HERE / "demo" / "context-autopsy-demo.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i",
         str(list_file), "-vf", "fps=30,format=yuv420p",
         "-c:v", "libx264", "-r", "30", str(out_mp4)],
        check=True, capture_output=True)
    print(out_mp4, out_mp4.stat().st_size)


if __name__ == "__main__":
    main()
