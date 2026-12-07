#!/usr/bin/env python3
"""Extract text from the downloaded BOA PDFs into data/ocr/boa/.

The HSB BOAs carry a real text layer, so pdftotext is used first (fast, exact).
If a PDF yields too little text (scanned exception), fall back to 300-DPI
tesseract OCR. Output is one .txt per BOA with <<< PAGE n >>> markers.

Usage:
    python scripts/extract_boa_text.py
"""
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "data" / "raw" / "boa_pdfs"
OUT = REPO / "data" / "ocr" / "boa"
MIN_CHARS_PER_PAGE = 100  # below this, assume no usable text layer -> OCR


def page_count(pdf: Path) -> int:
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True,
                         check=True).stdout
    for line in out.splitlines():
        if line.startswith("Pages:"):
            return int(line.split()[1])
    return 0


def text_layer(pdf: Path, page: int) -> str:
    return subprocess.run(
        ["pdftotext", "-f", str(page), "-l", str(page), str(pdf), "-"],
        capture_output=True, text=True, check=True).stdout


def ocr_page(pdf: Path, page: int) -> str:
    with tempfile.TemporaryDirectory() as td:
        stem = Path(td) / "p"
        subprocess.run(["pdftoppm", "-png", "-r", "300", "-f", str(page),
                        "-l", str(page), str(pdf), str(stem)],
                       check=True, capture_output=True)
        img = sorted(Path(td).glob("p*.png"))[0]
        return subprocess.run(["tesseract", str(img), "stdout"],
                              check=True, capture_output=True, text=True).stdout


def extract(pdf: Path) -> tuple[str, str]:
    n = page_count(pdf)
    parts, method = [], "pdftotext"
    for p in range(1, n + 1):
        t = text_layer(pdf, p)
        if len(t.strip()) < MIN_CHARS_PER_PAGE:
            t = ocr_page(pdf, p)
            method = "mixed/ocr"
        parts.append(f"<<< PAGE {p} >>>\n{t.rstrip()}\n")
    return "\n".join(parts), method


def main() -> int:
    pdfs = sorted(SRC.glob("*.pdf"))
    if not pdfs:
        print("no BOA PDFs found; run download_boas.py first", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    for pdf in pdfs:
        text, method = extract(pdf)
        out = OUT / (pdf.stem + ".txt")
        out.write_text(text, encoding="utf-8")
        print(f"  {pdf.name}: {method}, {len(text):,} chars -> {out.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
