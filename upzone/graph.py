"""Low-level graph queries against upzone.rl.

All functions accept an open `relate.Connection` and return plain Python
dicts/lists so the caller never touches Cypher directly.
"""

from __future__ import annotations

from typing import Any


# ------------------------------------------------------------------ #
# Parcel resolution
# ------------------------------------------------------------------ #

def find_parcel_by_apn(db, apn: str) -> dict | None:
    row = db.execute(
        "MATCH (p:Parcel {apn: $apn}) RETURN p",
        {"apn": apn},
    ).fetchone()
    return dict(row["p"]) if row else None


def find_parcel_by_address(db, address: str) -> list[dict]:
    """Case-insensitive substring match on address.

    GIS addresses have double spaces (e.g. "1110  TENNESEE RD").  We try two
    strategies: first a straight CONTAINS on the raw query, then — if that
    yields nothing — an AND of all whitespace-split tokens so "1110 Tennesee"
    still matches "1110  TENNESEE RD".
    """
    def _run(q: str, params: dict) -> list[dict]:
        rows = db.execute(q, params).fetchall()
        return [dict(r["p"]) for r in rows]

    # Strategy 1: direct substring
    results = _run(
        """MATCH (p:Parcel)
           WHERE toLower(p.address) CONTAINS toLower($addr)
           RETURN p LIMIT 10""",
        {"addr": address},
    )
    if results:
        return results

    # Strategy 2: every token must appear in the address (handles double-space)
    tokens = address.split()
    if not tokens:
        return []
    conditions = " AND ".join(
        f"toLower(p.address) CONTAINS toLower($t{i})" for i in range(len(tokens))
    )
    params = {f"t{i}": t for i, t in enumerate(tokens)}
    return _run(
        f"MATCH (p:Parcel) WHERE {conditions} RETURN p LIMIT 10",
        params,
    )


# ------------------------------------------------------------------ #
# Buildability traversal
# ------------------------------------------------------------------ #

def get_subdivision_rules(db, apn: str) -> dict:
    """Return full rule set for the parcel's subdivision.

    Returns:
      {
        "parcel":     {...},
        "subdivision": {...},
        "clauses": [
          {
            "clause_no": "5a",
            "text": "...",
            "source_ref": "...",
            "source_quote": "...",
            "restricts": [{"id": ..., "name": ...}, ...],
            "allows":    [...],
            "requires":  [{"id": ..., "kind": ..., "op": ...,
                           "value": ..., "unit": ..., "condition": ...}, ...],
          }, ...
        ],
        "uses_allowed":    [{"id": ..., "name": ..., "category": ...}],
        "uses_restricted": [...],
        "dim_rules":       [...],
      }
    """
    # Basic parcel + subdivision
    row = db.execute(
        """MATCH (p:Parcel {apn: $apn})-[:IN_SUBDIVISION]->(s:Subdivision)
           RETURN p, s""",
        {"apn": apn},
    ).fetchone()
    if not row:
        return {}

    parcel = dict(row["p"])
    sub = dict(row["s"])
    sub_name = sub["name"]

    # Clauses
    clause_rows = db.execute(
        """MATCH (s:Subdivision {name: $sub})-[:GOVERNED_BY]->(c:BOAClause)
           RETURN c
           ORDER BY c.clause_no""",
        {"sub": sub_name},
    ).fetchall()

    clauses = []
    for cr in clause_rows:
        c = dict(cr["c"])
        cid = c["id"]

        # Uses restricted/allowed by this clause
        restricts = db.execute(
            """MATCH (c:BOAClause {id: $cid})-[:RESTRICTS]->(u:Use)
               RETURN u""",
            {"cid": cid},
        ).fetchall()
        allows = db.execute(
            """MATCH (c:BOAClause {id: $cid})-[:ALLOWS]->(u:Use)
               RETURN u""",
            {"cid": cid},
        ).fetchall()

        # DimensionalRules required by this clause
        requires = db.execute(
            """MATCH (c:BOAClause {id: $cid})-[:REQUIRES]->(d:DimensionalRule)
               RETURN d""",
            {"cid": cid},
        ).fetchall()

        clauses.append({
            "clause_no":    c["clause_no"],
            "text":         c["text"],
            "source_ref":   c.get("source_ref", ""),
            "source_quote": c.get("source_quote", ""),
            "restricts":    [dict(r["u"]) for r in restricts],
            "allows":       [dict(r["u"]) for r in allows],
            "requires":     [dict(r["d"]) for r in requires],
        })

    # Aggregate uses and dim_rules across all clauses
    all_allowed = {}
    all_restricted = {}
    all_dim_rules = {}
    for cl in clauses:
        for u in cl["allows"]:
            all_allowed[u["id"]] = u
        for u in cl["restricts"]:
            all_restricted[u["id"]] = u
        for d in cl["requires"]:
            all_dim_rules[d["id"]] = d

    return {
        "parcel":           parcel,
        "subdivision":      sub,
        "clauses":          clauses,
        "uses_allowed":     list(all_allowed.values()),
        "uses_restricted":  list(all_restricted.values()),
        "dim_rules":        list(all_dim_rules.values()),
    }


def get_permit_for_use(db, use_id: str) -> dict | None:
    row = db.execute(
        """MATCH (u:Use {id: $uid})-[:NEEDS]->(p:PermitRequirement)
           RETURN p""",
        {"uid": use_id},
    ).fetchone()
    return dict(row["p"]) if row else None


# ------------------------------------------------------------------ #
# Neighbor diff
# ------------------------------------------------------------------ #

def get_adjacent_parcels(db, apn: str) -> list[dict]:
    rows = db.execute(
        """MATCH (p:Parcel {apn: $apn})-[:ADJACENT_TO]->(n:Parcel)
           RETURN n
           UNION
           MATCH (n:Parcel)-[:ADJACENT_TO]->(p:Parcel {apn: $apn})
           RETURN n""",
        {"apn": apn},
    ).fetchall()
    return [dict(r["n"]) for r in rows]


def get_neighbor_diff(db, apn: str) -> list[dict]:
    """Return cross-subdivision adjacent parcels with their subdivision's
    min_floor_area and rear_setback rules, to power the contrast demo.

    Returns list of dicts, one per unique neighboring subdivision (excluding
    the query parcel's own subdivision).
    """
    # First get the query parcel's subdivision
    home_row = db.execute(
        "MATCH (p:Parcel {apn: $apn})-[:IN_SUBDIVISION]->(s:Subdivision) RETURN s.name AS sub",
        {"apn": apn},
    ).fetchone()
    if not home_row:
        return []
    home_sub = home_row["sub"]

    # Adjacent parcels in a different subdivision
    neighbor_rows = db.execute(
        """MATCH (p:Parcel {apn: $apn})-[:ADJACENT_TO]->(n:Parcel)-[:IN_SUBDIVISION]->(s:Subdivision)
           WHERE s.name <> $home_sub AND n.subdivision <> ''
           RETURN DISTINCT s.name AS sub_name, n.apn AS neighbor_apn, n.address AS neighbor_addr
           UNION
           MATCH (n:Parcel)-[:ADJACENT_TO]->(p:Parcel {apn: $apn})
           MATCH (n)-[:IN_SUBDIVISION]->(s:Subdivision)
           WHERE s.name <> $home_sub AND n.subdivision <> ''
           RETURN DISTINCT s.name AS sub_name, n.apn AS neighbor_apn, n.address AS neighbor_addr""",
        {"apn": apn, "home_sub": home_sub},
    ).fetchall()

    if not neighbor_rows:
        return []

    # For each distinct neighboring subdivision, pull key dimensional rules
    seen_subs: set[str] = set()
    diffs = []
    for nr in neighbor_rows:
        sub_name = nr["sub_name"]
        if sub_name in seen_subs:
            continue
        seen_subs.add(sub_name)

        dim_rows = db.execute(
            """MATCH (s:Subdivision {name: $sub})-[:GOVERNED_BY]->(c:BOAClause)
                     -[:REQUIRES]->(d:DimensionalRule)
               RETURN d
               ORDER BY d.kind""",
            {"sub": sub_name},
        ).fetchall()

        diffs.append({
            "subdivision":  sub_name,
            "dim_rules":    [dict(r["d"]) for r in dim_rows],
            "example_apn":  nr["neighbor_apn"],
            "example_addr": nr.get("neighbor_addr", ""),
        })

    return diffs


# ------------------------------------------------------------------ #
# Nearby parcels by distance
# ------------------------------------------------------------------ #

def get_nearby_parcels(db, lat: float, lon: float, limit: int = 10) -> list[dict]:
    rows = db.execute(
        """MATCH (p:Parcel)
           WHERE p.point IS NOT NULL
           WITH p, point.distance(p.point, point({latitude: $lat, longitude: $lon})) AS dist
           ORDER BY dist
           LIMIT $limit
           RETURN p, dist""",
        {"lat": lat, "lon": lon, "limit": limit},
    ).fetchall()
    return [{"parcel": dict(r["p"]), "dist_m": r["dist"]} for r in rows]
