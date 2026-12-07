#!/usr/bin/env python3
"""Upzone CLI — answers "what can I actually build here?"

Commands:
    upzone ask   <APN|address> [--use USE_ID] [--json]
    upzone neighbors <APN> [--json]
    upzone parcel    <APN|address>

USE_ID defaults to "USE-sfd" (single-family dwelling).
Valid USE IDs: USE-sfd, USE-mobilehome, USE-garage, USE-duplex, USE-commercial

Examples:
    python -m upzone ask 800-07706-000
    python -m upzone ask "1502 Miller" --use USE-mobilehome
    python -m upzone neighbors 800-07706-000
    python -m upzone parcel 800-07706-000
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import relate

from upzone import graph, verdict as vmod

DEFAULT_DB = Path(__file__).resolve().parent.parent / "upzone.rl"
DEFAULT_USE = "USE-sfd"

VALID_USES = {
    "USE-sfd":        "single-family dwelling",
    "USE-mobilehome": "mobile home",
    "USE-garage":     "detached garage / accessory structure",
    "USE-duplex":     "dwelling, 2–4 units",
    "USE-commercial": "commercial / business use",
}


def _resolve_parcel(db, query: str) -> dict | None:
    """Resolve APN (contains '-') or address substring to a single parcel."""
    # APN pattern: digits and hyphens only
    looks_like_apn = all(c.isdigit() or c == "-" for c in query.strip())
    if looks_like_apn:
        return graph.find_parcel_by_apn(db, query.strip())

    # Address search
    matches = graph.find_parcel_by_address(db, query.strip())
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    # Ambiguous — print options and bail
    print(f"Multiple parcels match '{query}':")
    for m in matches:
        print(f"  {m['apn']:20s}  {m['address']}  ({m['subdivision']})")
    print("Re-run with the exact APN.")
    return None


# ------------------------------------------------------------------ #
# ask
# ------------------------------------------------------------------ #

def cmd_ask(db, args) -> int:
    p = _resolve_parcel(db, args.parcel)
    if p is None:
        print(f"Parcel not found: {args.parcel!r}", file=sys.stderr)
        return 1

    use_id = args.use
    if use_id not in VALID_USES:
        print(f"Unknown use '{use_id}'. Valid: {', '.join(VALID_USES)}", file=sys.stderr)
        return 1

    rules_data = graph.get_subdivision_rules(db, p["apn"])
    permit = graph.get_permit_for_use(db, use_id)
    neighbor_diffs = graph.get_neighbor_diff(db, p["apn"])

    v = vmod.build_verdict(rules_data, use_id, permit, neighbor_diffs)

    if args.json:
        print(json.dumps(vmod.render_verdict_json(v), indent=2))
    else:
        print(vmod.render_verdict(v))
    return 0


# ------------------------------------------------------------------ #
# neighbors
# ------------------------------------------------------------------ #

def cmd_neighbors(db, args) -> int:
    p = _resolve_parcel(db, args.parcel)
    if p is None:
        print(f"Parcel not found: {args.parcel!r}", file=sys.stderr)
        return 1

    neighbors = graph.get_adjacent_parcels(db, p["apn"])
    diffs = graph.get_neighbor_diff(db, p["apn"])

    if args.json:
        print(json.dumps({
            "apn": p["apn"],
            "address": p.get("address"),
            "subdivision": p.get("subdivision"),
            "adjacent_count": len(neighbors),
            "adjacent_parcels": neighbors,
            "cross_subdivision_diffs": diffs,
        }, indent=2))
        return 0

    print(f"{'=' * 60}")
    print(f"NEIGHBORS of {p['apn']} ({p.get('address', '')})")
    print(f"Subdivision: {p.get('subdivision', 'unknown')}")
    print(f"{'=' * 60}")
    print(f"{len(neighbors)} adjacent parcel(s):\n")
    for n in neighbors:
        marker = "  *" if n.get("subdivision") != p.get("subdivision") else "   "
        print(f"{marker} {n['apn']:20s}  {n.get('address',''):30s}  {n.get('subdivision','')}")

    if diffs:
        print(f"\nCROSS-SUBDIVISION RULE DIFFERENCES (* above):")
        print("-" * 60)
        for d in diffs:
            print(f"\n  {d['subdivision']}  (e.g. {d['example_addr'] or d['example_apn']}):")
            for dr in d["dim_rules"]:
                cond = f"  ({dr['condition']})" if dr.get("condition") else ""
                print(f"    {dr['kind'].replace('_',' '):30s}  "
                      f"{dr['op']} {dr['value']} {dr['unit']}{cond}")
        # Home-subdivision rules for comparison
        home_data = graph.get_subdivision_rules(db, p["apn"])
        if home_data:
            print(f"\n  {p.get('subdivision','')}  (your parcel — for comparison):")
            for dr in home_data["dim_rules"]:
                cond = f"  ({dr['condition']})" if dr.get("condition") else ""
                print(f"    {dr['kind'].replace('_',' '):30s}  "
                      f"{dr['op']} {dr['value']} {dr['unit']}{cond}")
    else:
        print("\n(all adjacent parcels are in the same subdivision)")
    return 0


# ------------------------------------------------------------------ #
# parcel info
# ------------------------------------------------------------------ #

def cmd_parcel(db, args) -> int:
    p = _resolve_parcel(db, args.parcel)
    if p is None:
        print(f"Parcel not found: {args.parcel!r}", file=sys.stderr)
        return 1

    if args.json:
        # point objects aren't JSON-serialisable; drop them
        safe = {k: v for k, v in p.items() if not hasattr(v, "latitude")}
        print(json.dumps(safe, indent=2))
        return 0

    print(f"APN:          {p.get('apn')}")
    print(f"Address:      {p.get('address')}")
    print(f"Subdivision:  {p.get('subdivision')}")
    print(f"Owner:        {p.get('owner')}")
    print(f"Parcel type:  {p.get('parceltype')}")
    print(f"Land value:   ${p.get('landvalue', 0):,.0f}")
    print(f"Total value:  ${p.get('totalvalue', 0):,.0f}")
    print(f"Coordinates:  {p.get('lat'):.6f}, {p.get('lon'):.6f}")
    return 0


# ------------------------------------------------------------------ #
# Entry point
# ------------------------------------------------------------------ #

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="upzone",
        description="Parcel buildability agent for Horseshoe Bend, AR",
    )
    parser.add_argument(
        "--db", default=str(DEFAULT_DB),
        help=f"path to upzone.rl  (default: {DEFAULT_DB})",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    # ask
    p_ask = sub.add_parser("ask", help="buildability verdict for a parcel + use")
    p_ask.add_argument("parcel", help="APN (800-07706-000) or address substring")
    p_ask.add_argument("--use", default=DEFAULT_USE,
                       help=f"use ID (default {DEFAULT_USE}); "
                            f"one of: {', '.join(VALID_USES)}")
    p_ask.add_argument("--json", action="store_true", help="output JSON")

    # neighbors
    p_nb = sub.add_parser("neighbors", help="adjacent parcels + cross-subdivision rule diff")
    p_nb.add_argument("parcel", help="APN or address substring")
    p_nb.add_argument("--json", action="store_true", help="output JSON")

    # parcel
    p_pi = sub.add_parser("parcel", help="basic parcel info")
    p_pi.add_argument("parcel", help="APN or address substring")
    p_pi.add_argument("--json", action="store_true", help="output JSON")

    args = parser.parse_args(argv)

    db_path = args.db
    if not Path(db_path).exists():
        print(
            f"Graph store not found: {db_path}\n"
            "Run:  python scripts/build_graph.py",
            file=sys.stderr,
        )
        return 1

    db = relate.connect(db_path)
    try:
        dispatch = {"ask": cmd_ask, "neighbors": cmd_neighbors, "parcel": cmd_parcel}
        return dispatch[args.command](db, args)
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
