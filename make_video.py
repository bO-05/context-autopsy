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
    abl = json.loads((HERE / "out/ablation/ablation_results.json")
                     .read_text())
    bench_hard = json.loads(
        (HERE / "out/benchmark/3m-hard/score.json").read_text())
    slides = [
        (8, slide("Context Autopsy", [
            ("One folder. One Savant request. No retrieval.", 44, FADED, False),
            ("", 30, INK, False),
            ("$ python3 context_autopsy.py /path/to/your/folder", 40, INK, True),
        ])),
        (12, slide("The flagship run", [
            ("1,879,371 stars scanned", 52, INK, True),
            ("751,095 raw flags · 79 survivors", 52, INK, True),
            ("363 files in one prompt", 52, INK, True),
            ("2,744,164 prompt tokens · about $0.29", 52, VERMILLION, True),
        ])),
        (18, slide("Verified findings: 9", [
            ("Top uncatalogued survivor TIC 357911163", 46, INK, False),
            ("is SIMBAD EB* + Gaia ECL in the project's", 46, INK, False),
            ("own catalogue layers. The README had not", 46, INK, False),
            ("caught up. Both citations checked by code.", 46, INK, False),
        ], stamp="VERIFIED", stamp_color=GREEN)),
        (14, slide("Rejected: 4, shown", [
            ("Findings that failed citation checks stay", 46, INK, False),
            ("in the register, with reasons. Three were", 46, INK, False),
            ("right in substance, wrong in citation form.", 46, INK, False),
        ], stamp="REJECTED")),
        (14, slide("Full context vs retrieval", [
            (f"A full context recall: "
             f"{abl['A_full_recorded']['recall_hits']}/9 known", 48, INK, True),
            (f"B BM25 retrieval recall: "
             f"{abl['B_retrieval_bm25']['recall_hits']}/9 known", 48, INK, True),
            ("Retrieval finds keyword-dense flags.", 44, FADED, False),
            ("It loses pairs that share little vocabulary.", 44, FADED, False),
        ])),
        (14, slide("Planted benchmark", [
            (f"20 planted contradictions, "
             f"{bench_hard['usage']['prompt_tokens']:,} tokens", 46, INK, True),
            (f"Hard set verified recall {bench_hard['recall']}", 52, VERMILLION, True),
            ("Savant returned 19/20 raw; the verifier", 48, INK, True),
            ("rejected 4 on numeric-check form.", 44, FADED, False),
        ])),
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
