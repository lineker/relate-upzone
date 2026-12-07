#!/usr/bin/env python3
"""OCR the Horseshoe Bend municipal code PDFs (scanned images) to text.

Renders each page at 300 DPI with pdftoppm, runs tesseract, and writes one
text file per source PDF into data/ocr/code/ with <<< PAGE n >>> markers so
extracted rules can cite a source page.

Usage:
    python scripts/ocr_code.py                 # all code PDFs
    python scripts/ocr_code.py --only Title-11 # substring filter
    python scripts/ocr_code.py --dpi 400       # override DPI
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "sources"
OUT = REPO / "data" / "ocr" / "code"

CODE_PDFS = [
    "012023-Municipal-Code-Beginning-Title-6.pdf",
    "012023-Muncipal-Code-Title-7-Title-10.pdf",
    "012023-Municipal-Code-Title-11-End.pdf",
]


def page_count(pdf: Path) -> int:
    out = subprocess.run(
        ["pdfinfo", str(pdf)], capture_output=True, text=True, check=True
    ).stdout
    for line in out.splitlines():
        if line.startswith("Pages:"):
            return int(line.split()[1])
    raise RuntimeError(f"could not read page count for {pdf}")


def ocr_pdf(pdf: Path, dpi: int) -> str:
    n = page_count(pdf)
    print(f"  {pdf.name}: {n} pages @ {dpi} DPI")
    parts: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for p in range(1, n + 1):
            stem = tmp / f"page-{p:03d}"
            subprocess.run(
                ["pdftoppm", "-png", "-r", str(dpi), "-f", str(p), "-l", str(p),
                 str(pdf), str(stem)],
                check=True, capture_output=True,
            )
            # pdftoppm appends the page number; find the produced file
            imgs = sorted(tmp.glob(f"page-{p:03d}*.png"))
            if not imgs:
                parts.append(f"<<< PAGE {p} >>>\n[no image rendered]\n")
                continue
            text = subprocess.run(
                ["tesseract", str(imgs[0]), "stdout"],
                check=True, capture_output=True, text=True,
            ).stdout
            parts.append(f"<<< PAGE {p} >>>\n{text.rstrip()}\n")
            imgs[0].unlink(missing_ok=True)
            if p % 10 == 0:
                print(f"    ...page {p}/{n}")
    return "\n".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="substring filter on filename")
    ap.add_argument("--dpi", type=int, default=300)
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    targets = [f for f in CODE_PDFS if args.only in f]
    if not targets:
        print(f"no PDFs match --only {args.only!r}", file=sys.stderr)
        return 1

    for name in targets:
        pdf = SRC / name
        if not pdf.exists():
            print(f"MISSING: {pdf}", file=sys.stderr)
            return 1
        print(f"OCR {name}")
        text = ocr_pdf(pdf, args.dpi)
        out = OUT / (pdf.stem + ".txt")
        out.write_text(text, encoding="utf-8")
        print(f"  -> {out.relative_to(REPO)} ({len(text):,} chars)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
