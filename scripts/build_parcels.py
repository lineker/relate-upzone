#!/usr/bin/env python3
"""Transform raw GIS parcel features into clean Upzone parcel records and
compute ADJACENT_TO edges from polygon geometry. Pure-stdlib, offline — reads
the committed snapshot, writes data/extracted/parcels.json.

Adjacency: two parcels are adjacent if their polygon bounding boxes are within
a small buffer of touching. This is a pragmatic shared-boundary proxy (exact
polygon edge intersection is overkill for the demo and needs shapely); it is
documented as an approximation.

Usage:
    python scripts/build_parcels.py                       # default slice file
    python scripts/build_parcels.py --in data/raw/parcels/hsb_all.json
"""
import argparse
import json
import math
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_IN = REPO / "data" / "raw" / "parcels" / "hsb_pineridge_state.json"
OUT = REPO / "data" / "extracted" / "parcels.json"

# Buffer in degrees for "bounding boxes nearly touch" (~1e-4 deg ≈ 9-11 m here).
ADJ_BUFFER = 0.00012


def centroid(rings: list[list[list[float]]]) -> tuple[float, float]:
    pts = rings[0]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return sum(xs) / len(xs), sum(ys) / len(ys)


def bbox(rings: list[list[list[float]]]) -> tuple[float, float, float, float]:
    pts = rings[0]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def bbox_near(a, b, buf: float) -> bool:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return not (ax1 + buf < bx0 or bx1 + buf < ax0
                or ay1 + buf < by0 or by1 + buf < ay0)


def norm_sub(raw: str | None) -> str | None:
    if not raw:
        return None
    return " ".join(raw.strip().upper().split())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="infile", default=str(DEFAULT_IN))
    ap.add_argument("--adj-buffer", type=float, default=ADJ_BUFFER)
    args = ap.parse_args()

    raw = json.loads(Path(args.infile).read_text())
    feats = raw["features"]
    print(f"loaded {len(feats)} raw features from {args.infile}")

    parcels = []
    boxes = []
    for ft in feats:
        a = ft["attributes"]
        g = ft.get("geometry") or {}
        rings = g.get("rings")
        if not rings:
            continue
        lon, lat = centroid(rings)
        parcels.append({
            "apn": a.get("parcelid"),
            "address": (a.get("adrlabel") or "").strip() or None,
            "subdivision_raw": a.get("subdivision"),
            "subdivision": norm_sub(a.get("subdivision")),
            "owner": a.get("ownername"),
            "parceltype": a.get("parceltype"),
            "landvalue": a.get("landvalue"),
            "totalvalue": a.get("totalvalue"),
            "lon": round(lon, 7),
            "lat": round(lat, 7),
        })
        boxes.append(bbox(rings))

    # adjacency via bbox proximity (O(n^2); fine for a few hundred parcels)
    adj = []
    n = len(parcels)
    for i in range(n):
        for j in range(i + 1, n):
            if bbox_near(boxes[i], boxes[j], args.adj_buffer):
                adj.append([parcels[i]["apn"], parcels[j]["apn"]])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "source": args.infile,
        "adj_buffer_deg": args.adj_buffer,
        "parcel_count": len(parcels),
        "adjacency_count": len(adj),
        "parcels": parcels,
        "adjacency": adj,
    }, indent=1), encoding="utf-8")
    print(f"-> {OUT.relative_to(REPO)}: {len(parcels)} parcels, "
          f"{len(adj)} adjacency edges")

    # quick sanity: neighbors of the test parcel, and cross-subdivision pairs
    test = "800-07706-000"
    by_apn = {p["apn"]: p for p in parcels}
    nbrs = [b if a == test else a for a, b in adj if test in (a, b)]
    print(f"test parcel {test} neighbors: {len(nbrs)}")
    cross = sum(1 for a, b in adj
                if by_apn[a]["subdivision"] != by_apn[b]["subdivision"])
    print(f"cross-subdivision adjacent pairs: {cross} "
          f"(these power the 'why can my neighbor...' demo)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
