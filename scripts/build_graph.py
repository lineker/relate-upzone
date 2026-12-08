#!/usr/bin/env python3
"""Phase E — Graph importer.  Builds upzone.rl from:

    data/extracted/code_rules.json   -- CodeSection, Use, PermitRequirement
    data/extracted/boa_rules.json    -- Subdivision, BOAClause, DimensionalRule
    data/extracted/parcels.json      -- Parcel nodes + ADJACENT_TO edges

Relationships created:
    Use           -[:NEEDS]->         PermitRequirement
    PermitRequirement -[:DEFINED_IN]-> CodeSection
    Subdivision   -[:GOVERNED_BY]->   BOAClause
    BOAClause     -[:RESTRICTS]->     Use
    BOAClause     -[:ALLOWS]->        Use
    BOAClause     -[:REQUIRES]->      DimensionalRule
    DimensionalRule -[:DEFINED_IN]->  BOAClause
    Parcel        -[:IN_SUBDIVISION]-> Subdivision
    Parcel        -[:ADJACENT_TO]->   Parcel  (materialized from edge list)

Indexes created:
    POINT INDEX  on Parcel.point
    VECTOR INDEX on BOAClause.embedding   (256-dim placeholder, ready for real embeddings)
    VECTOR INDEX on CodeSection.embedding (256-dim placeholder)
    INDEX        on Parcel.apn
    INDEX        on Subdivision.name

Usage:
    python scripts/build_graph.py [--db ./upzone.rl] [--reset]
"""

import argparse
import json
import sys
from pathlib import Path

import relate

REPO = Path(__file__).resolve().parent.parent
CODE_JSON = REPO / "data" / "extracted" / "code_rules.json"
BOA_JSON = REPO / "data" / "extracted" / "boa_rules.json"
PARCELS_JSON = REPO / "data" / "extracted" / "parcels.json"

# Placeholder embedding dimension — placeholder zeros so the index can be
# created and queried even without an LLM key.  Phase F will replace zeros
# with real sentence-transformer embeddings when available.
EMBED_DIM = 256


def _zero_vec(dim: int) -> list[float]:
    return [0.0] * dim


def build(db_path: str) -> None:
    print(f"connecting to {db_path}")
    db = relate.connect(db_path)

    # ------------------------------------------------------------------ #
    # 1.  Constraints & indexes (idempotent IF NOT EXISTS)
    # ------------------------------------------------------------------ #
    print("creating indexes …")
    stmts = [
        "CREATE INDEX parcel_apn IF NOT EXISTS FOR (p:Parcel) ON (p.apn)",
        "CREATE INDEX subdivision_name IF NOT EXISTS FOR (s:Subdivision) ON (s.name)",
        "CREATE INDEX use_id IF NOT EXISTS FOR (u:Use) ON (u.id)",
        "CREATE INDEX dr_id IF NOT EXISTS FOR (d:DimensionalRule) ON (d.id)",
        "CREATE POINT INDEX parcel_point IF NOT EXISTS FOR (p:Parcel) ON (p.point)",
        "CREATE INDEX parcel_subdivision IF NOT EXISTS FOR (p:Parcel) ON (p.subdivision)",
        "CREATE INDEX dr_kind IF NOT EXISTS FOR (d:DimensionalRule) ON (d.kind)",
        "CREATE INDEX pr_id IF NOT EXISTS FOR (p:PermitRequirement) ON (p.id)",
        f"""CREATE VECTOR INDEX boa_clause_embedding IF NOT EXISTS
            FOR (c:BOAClause) ON (c.embedding)
            OPTIONS {{indexConfig: {{'vector.dimensions': {EMBED_DIM},
                                     'vector.similarity_function': 'cosine'}}}}""",
        f"""CREATE VECTOR INDEX code_section_embedding IF NOT EXISTS
            FOR (s:CodeSection) ON (s.embedding)
            OPTIONS {{indexConfig: {{'vector.dimensions': {EMBED_DIM},
                                     'vector.similarity_function': 'cosine'}}}}""",
    ]
    for stmt in stmts:
        db.execute(stmt)
    print("  indexes ok")

    # ------------------------------------------------------------------ #
    # 2.  Code rules — CodeSection, Use, PermitRequirement, relationships
    # ------------------------------------------------------------------ #
    print("loading code_rules.json …")
    code = json.loads(CODE_JSON.read_text())

    for cs in code["code_sections"]:
        db.execute(
            """MERGE (n:CodeSection {id: $id})
               SET n.title      = $title,
                   n.section    = $section,
                   n.ordinance  = $ordinance,
                   n.text       = $text,
                   n.source_ref = $source_ref,
                   n.embedding  = vector($emb, $dim, FLOAT32)""",
            {
                "id": cs["id"],
                "title": cs["title"],
                "section": cs["section"],
                "ordinance": cs.get("ordinance"),
                "text": cs["text"],
                "source_ref": cs["source_ref"],
                "emb": _zero_vec(EMBED_DIM),
                "dim": EMBED_DIM,
            },
        )
    print(f"  {len(code['code_sections'])} CodeSection nodes")

    for pr in code["permit_requirements"]:
        db.execute(
            """MERGE (n:PermitRequirement {id: $id})
               SET n.name       = $name,
                   n.trigger    = $trigger,
                   n.fee        = $fee,
                   n.deposit    = $deposit,
                   n.validity   = $validity,
                   n.source_ref = $source_ref""",
            {
                "id": pr["id"],
                "name": pr["name"],
                "trigger": pr["trigger"],
                "fee": pr.get("fee"),
                "deposit": pr.get("deposit"),
                "validity": pr.get("validity"),
                "source_ref": pr["source_ref"],
            },
        )
        # PermitRequirement -[:DEFINED_IN]-> CodeSection
        db.execute(
            """MATCH (pr:PermitRequirement {id: $pr_id}),
                     (cs:CodeSection       {id: $cs_id})
               MERGE (pr)-[:DEFINED_IN]->(cs)""",
            {"pr_id": pr["id"], "cs_id": pr["defined_in"]},
        )
    print(f"  {len(code['permit_requirements'])} PermitRequirement nodes")

    for u in code["uses"]:
        db.execute(
            """MERGE (n:Use {id: $id})
               SET n.name     = $name,
                   n.category = $category""",
            {"id": u["id"], "name": u["name"], "category": u["category"]},
        )
    print(f"  {len(code['uses'])} Use nodes")

    for up in code["use_permits"]:
        db.execute(
            """MATCH (u:Use              {id: $uid}),
                     (p:PermitRequirement {id: $pid})
               MERGE (u)-[:NEEDS]->(p)""",
            {"uid": up["use"], "pid": up["needs"]},
        )
    print(f"  {len(code['use_permits'])} Use-[:NEEDS]->PermitRequirement edges")

    # ------------------------------------------------------------------ #
    # 3.  BOA rules — Subdivision, BOAClause, DimensionalRule
    # ------------------------------------------------------------------ #
    print("loading boa_rules.json …")
    boa = json.loads(BOA_JSON.read_text())

    for sub in boa["subdivisions"]:
        sub_name = sub["name"]

        db.execute(
            """MERGE (s:Subdivision {name: $name})
               SET s.boa_url  = $boa_url,
                   s.boa_file = $boa_file""",
            {
                "name": sub_name,
                "boa_url": sub.get("boa_url", ""),
                "boa_file": sub.get("boa_file", ""),
            },
        )

        # DimensionalRule nodes (one pass before clauses so DEFINED_IN works)
        for dr in sub["dimensional_rules"]:
            db.execute(
                """MERGE (d:DimensionalRule {id: $id})
                   SET d.kind       = $kind,
                       d.op         = $op,
                       d.value      = $value,
                       d.unit       = $unit,
                       d.applies_to = $applies_to,
                       d.condition  = $condition,
                       d.defined_in = $defined_in""",
                {
                    "id": dr["id"],
                    "kind": dr["kind"],
                    "op": dr["op"],
                    "value": float(dr["value"]),
                    "unit": dr["unit"],
                    "applies_to": dr["applies_to"],
                    "condition": dr.get("condition"),
                    "defined_in": dr["defined_in"],
                },
            )

        # BOAClause nodes + relationships
        for clause in sub["clauses"]:
            clause_id = f"{sub_name}:{clause['clause_no']}"

            db.execute(
                """MERGE (c:BOAClause {id: $id})
                   SET c.subdivision  = $subdivision,
                       c.clause_no    = $clause_no,
                       c.text         = $text,
                       c.source_ref   = $source_ref,
                       c.source_quote = $source_quote,
                       c.restricts_basis = $restricts_basis,
                       c.embedding    = vector($emb, $dim, FLOAT32)""",
                {
                    "id": clause_id,
                    "subdivision": sub_name,
                    "clause_no": clause["clause_no"],
                    "text": clause["text"],
                    "source_ref": clause["source_ref"],
                    "source_quote": clause.get("source_quote", ""),
                    "restricts_basis": clause.get("restricts_basis"),
                    "emb": _zero_vec(EMBED_DIM),
                    "dim": EMBED_DIM,
                },
            )

            # Subdivision -[:GOVERNED_BY]-> BOAClause
            db.execute(
                """MATCH (s:Subdivision {name: $sub}),
                         (c:BOAClause   {id:   $cid})
                   MERGE (s)-[:GOVERNED_BY]->(c)""",
                {"sub": sub_name, "cid": clause_id},
            )

            # BOAClause -[:RESTRICTS]-> Use
            for use_id in clause.get("restricts", []):
                db.execute(
                    """MATCH (c:BOAClause {id: $cid}),
                             (u:Use       {id: $uid})
                       MERGE (c)-[:RESTRICTS]->(u)""",
                    {"cid": clause_id, "uid": use_id},
                )

            # BOAClause -[:ALLOWS]-> Use
            for use_id in clause.get("allows", []):
                db.execute(
                    """MATCH (c:BOAClause {id: $cid}),
                             (u:Use       {id: $uid})
                       MERGE (c)-[:ALLOWS]->(u)""",
                    {"cid": clause_id, "uid": use_id},
                )

            # BOAClause -[:REQUIRES]-> DimensionalRule
            for dr_id in clause.get("requires", []):
                db.execute(
                    """MATCH (c:BOAClause      {id: $cid}),
                             (d:DimensionalRule {id: $did})
                       MERGE (c)-[:REQUIRES]->(d)""",
                    {"cid": clause_id, "did": dr_id},
                )

        # DimensionalRule -[:DEFINED_IN]-> BOAClause  (back-link for provenance)
        for dr in sub["dimensional_rules"]:
            raw = dr["defined_in"]  # e.g. "PINE RIDGE:5a"
            # defined_in is "SUBDIVISION:clause_no"
            clause_id = raw if ":" in raw else f"{sub_name}:{raw}"
            db.execute(
                """MATCH (d:DimensionalRule {id:  $did}),
                         (c:BOAClause       {id:  $cid})
                   MERGE (d)-[:DEFINED_IN]->(c)""",
                {"did": dr["id"], "cid": clause_id},
            )

    print(f"  {len(boa['subdivisions'])} Subdivision nodes + BOAClauses + DimensionalRules")

    # ------------------------------------------------------------------ #
    # 4.  Parcels — Parcel nodes + IN_SUBDIVISION + ADJACENT_TO
    # ------------------------------------------------------------------ #
    print("loading parcels.json …")
    parcel_data = json.loads(PARCELS_JSON.read_text())
    parcels = parcel_data["parcels"]
    adjacency = parcel_data["adjacency"]

    total = len(parcels)
    for i, p in enumerate(parcels):
        if i % 100 == 0:
            print(f"  parcel {i}/{total} …", end="\r", flush=True)

        pt = relate.Point(4326, p["lon"], p["lat"])

        db.execute(
            """MERGE (n:Parcel {apn: $apn})
               SET n.address          = $address,
                   n.subdivision      = $subdivision,
                   n.subdivision_raw  = $subdivision_raw,
                   n.owner            = $owner,
                   n.parceltype       = $parceltype,
                   n.landvalue        = $landvalue,
                   n.totalvalue       = $totalvalue,
                   n.lon              = $lon,
                   n.lat              = $lat,
                   n.point            = point({longitude: $lon, latitude: $lat})""",
            {
                "apn": p["apn"],
                "address": p.get("address", ""),
                "subdivision": p.get("subdivision", ""),
                "subdivision_raw": p.get("subdivision_raw", ""),
                "owner": p.get("owner", ""),
                "parceltype": p.get("parceltype", ""),
                "landvalue": float(p.get("landvalue") or 0),
                "totalvalue": float(p.get("totalvalue") or 0),
                "lon": p["lon"],
                "lat": p["lat"],
            },
        )

        # Parcel -[:IN_SUBDIVISION]-> Subdivision  (only if name is known)
        sub_name = p.get("subdivision", "")
        if sub_name:
            db.execute(
                """MATCH (n:Parcel      {apn:  $apn}),
                         (s:Subdivision {name: $sub})
                   MERGE (n)-[:IN_SUBDIVISION]->(s)""",
                {"apn": p["apn"], "sub": sub_name},
            )

    print(f"\n  {total} Parcel nodes")

    print(f"materializing {len(adjacency)} ADJACENT_TO edges …")
    for i, edge in enumerate(adjacency):
        if i % 500 == 0:
            print(f"  edge {i}/{len(adjacency)} …", end="\r", flush=True)
        db.execute(
            """MATCH (a:Parcel {apn: $a}),
                     (b:Parcel {apn: $b})
               MERGE (a)-[:ADJACENT_TO]->(b)""",
            {"a": edge[0], "b": edge[1]},
        )
    print(f"\n  {len(adjacency)} ADJACENT_TO edges done")

    # ------------------------------------------------------------------ #
    # 5.  Verification queries
    # ------------------------------------------------------------------ #
    print("\nverification:")
    checks = [
        ("Parcel count",     "MATCH (p:Parcel) RETURN count(p) AS n"),
        ("Subdivision count","MATCH (s:Subdivision) RETURN count(s) AS n"),
        ("BOAClause count",  "MATCH (c:BOAClause) RETURN count(c) AS n"),
        ("DimRule count",    "MATCH (d:DimensionalRule) RETURN count(d) AS n"),
        ("Use count",        "MATCH (u:Use) RETURN count(u) AS n"),
        ("ADJACENT_TO",      "MATCH ()-[r:ADJACENT_TO]->() RETURN count(r) AS n"),
        ("IN_SUBDIVISION",   "MATCH ()-[r:IN_SUBDIVISION]->() RETURN count(r) AS n"),
        ("GOVERNED_BY",      "MATCH ()-[r:GOVERNED_BY]->() RETURN count(r) AS n"),
        ("REQUIRES",         "MATCH ()-[r:REQUIRES]->() RETURN count(r) AS n"),
        ("DEFINED_IN",       "MATCH ()-[r:DEFINED_IN]->() RETURN count(r) AS n"),
    ]
    for label, q in checks:
        row = db.execute(q).fetchone()
        print(f"  {label:25s} {row['n']}")

    # Demo traversal: test APN → subdivision → covenants
    print("\ndemo traversal (APN 800-07706-000):")
    rows = db.execute(
        """MATCH (p:Parcel {apn: $apn})-[:IN_SUBDIVISION]->(s:Subdivision)
                 -[:GOVERNED_BY]->(c:BOAClause)-[:REQUIRES]->(d:DimensionalRule)
           RETURN s.name AS sub, c.clause_no AS clause, d.kind AS rule,
                  d.op AS op, d.value AS val, d.unit AS unit
           ORDER BY d.kind""",
        {"apn": "800-07706-000"},
    ).fetchall()
    if rows:
        for r in rows:
            print(f"  {r['sub']:12s}  clause {r['clause']:4s}  "
                  f"{r['rule']:30s}  {r['op']} {r['val']} {r['unit']}")
    else:
        print("  (no rows — check APN or subdivision link)")

    # Demo: adjacent parcels with different subdivisions
    print("\nadjacent cross-subdivision pairs (first 5):")
    rows = db.execute(
        """MATCH (a:Parcel)-[:ADJACENT_TO]->(b:Parcel)
           WHERE a.subdivision <> b.subdivision
             AND a.subdivision <> ''
             AND b.subdivision <> ''
           RETURN a.apn AS a_apn, a.subdivision AS a_sub,
                  b.apn AS b_apn, b.subdivision AS b_sub
           LIMIT 5""",
    ).fetchall()
    for r in rows:
        print(f"  {r['a_apn']}  ({r['a_sub']})  <->  {r['b_apn']}  ({r['b_sub']})")

    db.close()
    print(f"\nupzone.rl written to {db_path}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="./upzone.rl", help="path to .rl store")
    ap.add_argument("--reset", action="store_true",
                    help="delete existing .rl before rebuilding")
    args = ap.parse_args()

    if args.reset:
        p = Path(args.db)
        if p.exists():
            p.unlink()
            print(f"deleted {args.db}")

    build(args.db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
