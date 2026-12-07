#!/usr/bin/env python3
"""Download Horseshoe Bend subdivision Bill of Assurance PDFs into
data/raw/boa_pdfs/ for a reproducible, offline build. GET only.

The BOA_URLS map is transcribed from the city's BOA & Plat Maps page:
https://cityofhorseshoebendar.gov/boaandplatmaps/
Keys are the NORMALIZED subdivision name (matching GIS `subdivision`, upper,
single-spaced); values are the official PDF URLs. `slice` marks the two
subdivisions used for the first end-to-end slice (Pine Ridge + State).

Usage:
    python scripts/download_boas.py --slice      # just Pine Ridge + State
    python scripts/download_boas.py              # all mapped BOAs
"""
import argparse
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "data" / "raw" / "boa_pdfs"
UP = "https://cityofhorseshoebendar.gov/wp-content/uploads/2025/07"

# normalized GIS subdivision name -> BOA PDF url
BOA_URLS = {
    "PINE RIDGE": f"{UP}/BOA-Pine-Ridge.pdf",
    "STATE": f"{UP}/BOA-State-Addition.pdf",
    "GOLF PARK 1": f"{UP}/BOA-Golf-Park-Addition.pdf",
    "GOLF PARK 2": f"{UP}/BOA-Golf-Park-Second-Addition.pdf",
    "CROWN ADDITION": f"{UP}/BOA-Crown-Addition.pdf",
    "CROWN VIEW": f"{UP}/BOA-Crown-View-Addition.pdf",
    "CROWN VIEW II": f"{UP}/BOA-Crown-View-2nd-Addition.pdf",
    "MARINA VILLAGE": f"{UP}/BOA-Marina-Village.pdf",
    "CEDAR GLADE": f"{UP}/BOA-Cedar-Glade-Addition.pdf",
    "EMERALD COVE": f"{UP}/BOA-Emerald-Cove-Addition.pdf",
    "SLEEPY HOLLOW": f"{UP}/BOA-Sleepy-Hollow.pdf",
    "DIAMOND COVE": f"{UP}/BOA-Diamond-Cove-Addition.pdf",
    "EDGE HILL": f"{UP}/BOA-Edge-Hill.pdf",
    "EXECUTIVE": f"{UP}/BOA-Executive-Addition.pdf",
    "FAIRWAY": f"{UP}/BOA-Fairway.pdf",
    "FORREST HEIGHTS": f"{UP}/BOA-Forrest-Heights-Addition.pdf",
    "FRONTIER": f"{UP}/BOA-Frontier-Village-Manor.pdf",
    "GREEN BRIAR": f"{UP}/BOA-Greenbirar.pdf",      # sic: city's filename typo
    "GREEN VALLEY": f"{UP}/BOA-Green-Valley-Addition.pdf",
    "HILLCREST": f"{UP}/BOA-Hillcrest.pdf",
    "LAKEVIEW": f"{UP}/BOA-Lakeview.pdf",
    "LYNWOOD": f"{UP}/BOA-Lynwood.pdf",
    "NORTH SHORE": f"{UP}/BOA-North-Shore.pdf",
    "PARADISE ACRES": f"{UP}/BOA-Paradise-Acres.pdf",
    "PIONEER PARK": f"{UP}/BOA-Pioneer-Park.pdf",
    "PIONEER VILLAGE MANOR": f"{UP}/BOA-Pioneer-Village-Manor-Homes.pdf",
    "PLEASANT VALLEY": f"{UP}/BOA-Pleasant-Valley.pdf",
    "RIVER VIEW": f"{UP}/BOA-Riverview-Addition.pdf",
    "ROLLING ACRES": f"{UP}/BOA-Rolling-Acres.pdf",
    "SCENIC ACRES": f"{UP}/BOA-Scenic-Acres.pdf",
    "SCIENCE & INDUSTRY": f"{UP}/BOA-Science-and-Industry.pdf",
    "SEQUOIA": f"{UP}/BOA-Sequoia-Park.pdf",
    "SETTLERS PARK": f"{UP}/BOA-Settler-Park.pdf",
    "SHARP ADDITION #1": f"{UP}/BOA-Sharp-Addition.pdf",
    "SOUTH SHORE": f"{UP}/BOA-South-Shore-Addition.pdf",
    "SPRING": f"{UP}/BOA-Spring-Addition.pdf",
    "TIMBER RIDGE": f"{UP}/BOA-Timber-Ridge-Addition.pdf",
    "TRACT A": f"{UP}/BOA-Tract-A-1.pdf",
    "TRACT B": f"{UP}/BOA-Tract-B.pdf",
    "TRACT C": f"{UP}/BOA-Tract-C.pdf",
    "TRACT D": f"{UP}/BOA-Tract-D.pdf",
    "TRACT E": f"{UP}/BOA-Tract-E.pdf",
    "TREASURE HILLS": f"{UP}/BOA-Treasure-Hills-Addition.pdf",
    "VALLEY VIEW": f"{UP}/BOA-Valley-View-Addition.pdf",
    "BUSINESS CENTER": f"{UP}/BOA-Business-Center-Amended.pdf",
    "BUSINESS & INDUSTRIAL": f"{UP}/BOA-Business-and-Industrial.pdf",
    "CAPITOL": f"{UP}/BOA-Capitol-Addition.pdf",
    "CHURCH & PROFESSIONAL": f"{UP}/BOA-Church-and-Professional.pdf",
    "BEN'S CREEK": f"{UP}/BOA-Bens-Creek-Addition.pdf",
}

SLICE = {"PINE RIDGE", "STATE"}


def filename_for(sub: str, url: str) -> str:
    safe = sub.replace(" ", "_").replace("&", "and").replace("#", "no").replace("'", "")
    return f"{safe}.pdf"


def download(sub: str, url: str) -> tuple[bool, str]:
    dest = OUT / filename_for(sub, url)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "upzone-build/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        if not data[:4] == b"%PDF":
            return False, f"not a PDF ({len(data)} bytes)"
        dest.write_bytes(data)
        return True, f"{len(data):,} bytes -> {dest.name}"
    except Exception as e:  # noqa: BLE001
        return False, str(e)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slice", action="store_true", help="only Pine Ridge + State")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    items = {k: v for k, v in BOA_URLS.items() if (k in SLICE or not args.slice)}
    print(f"downloading {len(items)} BOA PDF(s)")
    ok = fail = 0
    for sub, url in items.items():
        good, msg = download(sub, url)
        print(f"  [{'ok ' if good else 'FAIL'}] {sub}: {msg}")
        ok += good
        fail += not good
        time.sleep(0.3)
    print(f"done: {ok} ok, {fail} failed")
    return 1 if fail and args.slice else 0


if __name__ == "__main__":
    raise SystemExit(main())
