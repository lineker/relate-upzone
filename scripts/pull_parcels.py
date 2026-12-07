#!/usr/bin/env python3
"""Pull Horseshoe Bend parcels from the Arkansas GIS Office public API and
snapshot the raw features into data/raw/parcels/ for a reproducible, offline
build.

Source (free, no auth): Arkansas GIS Office, Planning_Cadastre MapServer,
layer 6 PARCEL_POLYGON_CAMP.

Usage:
    python scripts/pull_parcels.py                 # all HSB parcels
    python scripts/pull_parcels.py --subdivision "PINE RIDGE" "STATE"
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "data" / "raw" / "parcels"

BASE = ("https://gis.arkansas.gov/arcgis/rest/services/FEATURESERVICES/"
        "Planning_Cadastre/MapServer/6/query")
HSB_WHERE = "UPPER(county)='IZARD' AND UPPER(adrcity) LIKE '%HORSESHOE%'"
PAGE = 200  # server maxRecordCount is 200; larger requests are silently capped


def fetch(where: str, offset: int) -> dict:
    params = {
        "where": where,
        "outFields": "*",
        "outSR": "4326",
        "returnGeometry": "true",
        "resultOffset": str(offset),
        "resultRecordCount": str(PAGE),
        "f": "json",
    }
    url = BASE + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "upzone-build/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def pull(where: str) -> list[dict]:
    feats: list[dict] = []
    offset = 0
    while True:
        data = fetch(where, offset)
        batch = data.get("features", [])
        feats.extend(batch)
        print(f"  offset {offset}: +{len(batch)} (total {len(feats)})")
        more = data.get("exceededTransferLimit") or len(batch) == PAGE
        if not batch or not more:
            break
        offset += len(batch)
        time.sleep(0.3)  # be polite to a public endpoint
    return feats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--subdivision", nargs="*", default=None,
                    help="limit to these subdivision values (exact, upper)")
    args = ap.parse_args()

    where = HSB_WHERE
    tag = "hsb_all"
    if args.subdivision:
        subs = " OR ".join(f"subdivision='{s}'" for s in args.subdivision)
        where = f"{HSB_WHERE} AND ({subs})"
        tag = "hsb_" + "_".join(s.replace(" ", "") for s in args.subdivision).lower()

    OUT.mkdir(parents=True, exist_ok=True)
    print(f"pulling parcels where: {where}")
    feats = pull(where)
    if not feats:
        print("no features returned", file=sys.stderr)
        return 1

    out = OUT / f"{tag}.json"
    out.write_text(json.dumps({"where": where, "count": len(feats),
                               "features": feats}, indent=0), encoding="utf-8")
    print(f"-> {out.relative_to(REPO)} ({len(feats)} parcels, "
          f"{out.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
