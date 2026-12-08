# Upzone MCP Demo Script

This document records all tested MCP queries against `upzone.rl` with real
results. Use it to build the demo video and as a reference for what an AI
agent can answer by writing Cypher against the live graph.

## Setup

```bash
# Start the MCP server (keep running in a terminal)
relate serve --database ./upzone.rl --mcp 7475

# Auth token is persisted in upzone.rl.auth-token
# .mcp.json in this repo wires Claude Code to the server automatically
```

### System prompt (paste into Claude Code before starting the demo)

```
You are a buildability assistant for parcel 800-07706-000 at 1502 Miller Lane,
Horseshoe Bend, AR 72512 (subdivision: Pine Ridge). Use the upzone MCP tools
to answer questions about what can be built on this lot. When you need to query
the graph, always use apn = '800-07706-000' as the parcel identifier.
```

This lets you ask questions naturally ("my lot", "my parcel", "this property")
without hardcoding the APN in every question — Claude resolves the reference
from context and writes the correct Cypher on its own.

---

## Demo case 1 — "Is RV living allowed on my lot?"

**Why it's the best opener:** The GIS record says `parceltype: RV` on the
test parcel. A landowner naturally asks whether that means RV use is allowed.
The answer requires three hops across two data sources — no single document
can answer it.

**What to say:** *"The county GIS says my parcel is type RV — does that mean
I can live in an RV here?"*

Claude reads the system prompt, knows the APN, and writes the traversal itself.

### Step 1 — Look up the parcel

```cypher
MATCH (p:Parcel {apn: '800-07706-000'})
RETURN p.apn, p.address, p.parceltype, p.owner, p.subdivision
```

**Result:** `parceltype: RV`, `subdivision: PINE RIDGE`

**Key point:** `RV` most likely means *Residential Vacant* (an empty lot),
not recreational vehicle permission: all 628 `RV` parcels in the graph have
`totalvalue = landvalue` (no improvements), while the 32 `RI` parcels all have
improvements. The county's code table isn't in this repo, so this is an
inference.

### Step 2 — Traverse to the BOA use rules

```cypher
MATCH (p:Parcel {apn: '800-07706-000'})
      -[:IN_SUBDIVISION]->(s:Subdivision)
      -[:GOVERNED_BY]->(c:BOAClause)
      -[rel:RESTRICTS|ALLOWS]->(u:Use)
RETURN c.clause_no, type(rel) AS ruling, u.name, c.source_quote
ORDER BY c.clause_no
```

**Result:**

| Clause | Ruling | Use |
|--------|--------|-----|
| 1 | ALLOWS | single-family dwelling |
| 1 | RESTRICTS | mobile home |
| 1 | RESTRICTS | dwelling 2-4 units |
| 1 | RESTRICTS | commercial / business use |

**Key point:** The BOA never names RVs or mobile homes. The `RESTRICTS`
edges are inferred from clause 1 (one single-family dwelling per lot; see the
clause's `restricts_basis` property). Clause 4 adds that the dwelling must be a
permanent structure, and clause 3 allows a temporary structure for only 6
months during construction. The clause 1 source quote:
> *"Each homesite in Pine Ridge Addition … is restricted to the construction
> of one single family dwelling unit per lot."*

### Step 3 — Check the city permit code

```cypher
MATCH (u:Use)-[:NEEDS]->(pr:PermitRequirement)-[:DEFINED_IN]->(cs:CodeSection)
RETURN u.name, pr.name, pr.fee, cs.section
```

The city has a **Mobile home installation permit** ($75 install / $10
removal, Title 11 §11.04.02). But a city permit cannot override a BOA
restriction — the BOA is a private covenant that runs with the land.

### Verdict

**RV living is PROHIBITED.** The GIS label misleads; the BOA closes the
door. The answer lives in the connections between three documents, not in
any one of them.

---

## Demo case 2 — "Why must my neighbor build a bigger house than me?"

**Why it's compelling:** Parcels on opposite sides of Tennessee Rd are in
different subdivisions (Pine Ridge vs State) with genuinely different rules.
The boundary is invisible on the ground.

### Find the boundary parcels

```cypher
// ADJACENT_TO is stored one-way, so match it undirected
// (directed matching finds only 17 of the 42 Pine Ridge–State pairs)
MATCH (a:Parcel {subdivision: 'PINE RIDGE'})-[:ADJACENT_TO]-(b:Parcel {subdivision: 'STATE'})
WHERE toLower(b.address) CONTAINS 'tennessee'
RETURN DISTINCT a.apn, a.address AS pine_ridge,
       b.apn, b.address AS state
ORDER BY state, pine_ridge
LIMIT 8
```

**Result:** 8 adjacent pairs across Tennessee Rd / Minneapolis Ln —
real addresses on the same street facing each other across the subdivision
boundary.

### Compare minimum floor areas

```cypher
MATCH (s:Subdivision)-[:GOVERNED_BY]->(c:BOAClause)
      -[:REQUIRES]->(d:DimensionalRule)
WHERE d.kind = 'min_floor_area'
RETURN s.name AS subdivision,
       max(d.value) AS max_min_sqft,
       min(d.value) AS std_min_sqft
ORDER BY max_min_sqft DESC
```

**Result:**

| Subdivision | Standard min | Premium lot min |
|-------------|-------------|----------------|
| STATE | 1,100 sqft | 1,450 sqft |
| PINE RIDGE | 1,050 sqft | 1,050 sqft |

These are *minimums*: State subdivision premium lots (1–40, 224–226, 236, 237)
must have at least 38% more floor area than Pine Ridge lots. State also has a
50 ft rear setback on "specifically described lots" (30 ft on standard lots,
same as Pine Ridge). Neighbors across the street live
under different rules — and the graph tells you exactly why.

---

## Demo case 3 — "Can I build a detached garage?"

**Why it's interesting:** The garage question returns no rows — which is
itself a meaningful answer requiring explanation.

```cypher
MATCH (p:Parcel {apn: '800-07706-000'})
      -[:IN_SUBDIVISION]->(s:Subdivision)
      -[:GOVERNED_BY]->(c:BOAClause)
      -[rel:RESTRICTS|ALLOWS]->(u:Use {id: 'USE-garage'})
RETURN s.name, type(rel), c.clause_no, c.text
```

**Result:** 0 rows.

**What this means:** The Pine Ridge BOA does not explicitly address
detached garages. The BOA restricts the lot to *one SFD per lot* but does
not mention accessory structures. This means:

1. The BOA places no explicit barrier on a garage
2. The city's building permit requirement still applies
3. For a definitive answer, the city Building Commission would need to
   confirm whether a detached garage counts as an "accessory structure"
   permitted alongside the SFD

**Key graph insight:** The absence of a relationship is itself data. A flat
database would return "not found" with no context; the graph lets an agent
reason about *why* there's no rule and what that means for the question.

---

## Demo case 4 — "What are my setback rules?"

```cypher
MATCH (p:Parcel {apn: '800-07706-000'})
      -[:IN_SUBDIVISION]->(s:Subdivision)
      -[:GOVERNED_BY]->(c:BOAClause)
      -[:REQUIRES]->(d:DimensionalRule)
WHERE d.kind CONTAINS 'setback'
RETURN d.kind, d.op, d.value AS feet,
       d.condition, c.clause_no, c.source_quote
ORDER BY d.kind
```

**Result:**

| Setback | Rule | Source quote |
|---------|------|-------------|
| front_setback | min 45 ft | "No residence shall be located … nearer to the front line than 45 feet" |
| rear_setback | min 30 ft | "… nor nearer to the rear line than 30 feet." |
| side_setback | min 15 ft (or 10% lot width, whichever greater) | "… nearer to the interior lot side line than 15 feet or 10% …" |
| side_setback_street | min 30 ft (if side borders a street) | "… in no event nearer than 30 feet to the side line if it borders a public street" |

Every rule carries the verbatim BOA source quote — judges and homeowners
can verify against the original PDF.

---

## Demo case 5 — "How much to demolish a building?"

```cypher
MATCH (pr:PermitRequirement {id: 'PR-demolition'})
      -[:DEFINED_IN]->(cs:CodeSection)
RETURN pr.name, pr.trigger, pr.fee, pr.deposit,
       cs.section, pr.source_ref
```

**Result:** Demolition permit · $100 refundable deposit (returned on
final inspection) · no fee · source: Title 11 p.3

---

## Demo case 6 — "Who owns the lots next to mine?"

```cypher
MATCH (p:Parcel {apn: '800-07706-000'})-[:ADJACENT_TO]->(n:Parcel)
RETURN n.apn, n.address, n.owner, n.subdivision, n.parceltype
UNION
MATCH (n:Parcel)-[:ADJACENT_TO]->(p:Parcel {apn: '800-07706-000'})
RETURN n.apn, n.address, n.owner, n.subdivision, n.parceltype
```

**Result:**

| APN | Address | Owner |
|-----|---------|-------|
| 800-07705-000 | 1504 Miller Ln | COON PAULINE K & CRAVEN CONSTANCE E |
| 800-07687-000 | 1505 Indianapolis Ave | OPEN AIR PROPERTIES LLC |
| 800-07686-000 | 1503 Indianapolis Ave | OPEN AIR PROPERTIES LLC |

Owner data comes from the Arkansas GIS public record — no scraping, no
paid service. OPEN AIR PROPERTIES LLC owns two adjacent lots; useful for
understanding consolidation potential.

---

## Demo case 7 — "What permits do I need to build a house?"

```cypher
MATCH (u:Use {id: 'USE-sfd'})-[:NEEDS]->(pr:PermitRequirement)
      -[:DEFINED_IN]->(cs:CodeSection)
RETURN u.name, pr.name, pr.fee, pr.deposit,
       pr.validity, cs.section, pr.source_ref
```

**Result:** Building permit · fee tiered by estimated value ($12 for under
$1k → $220 + $15 per $10k over $99,999) · $25 refundable deposit · 1 year
validity, renewable 6 months with Commission approval · source: Title 11
§11.04.02 p.2–3.

---

## Suggested demo video flow (90 seconds)

| Time | Action | What to show |
|------|--------|-------------|
| 0:00 | Open Claude Code in this repo | MCP server already connected, `upzone` tool visible |
| 0:08 | Paste system prompt | *"You are a buildability assistant for parcel 800-07706-000…"* |
| 0:15 | Ask: *"The county GIS says my parcel is type RV — does that mean I can live in an RV here?"* | Claude writes Cypher live, no APN typed by user |
| 0:35 | Show verdict: PROHIBITED | Highlight the 3-hop traversal path in Claude's response |
| 0:45 | Ask: *"Why must my neighbor across Tennessee Rd build a bigger house than me?"* | Claude runs boundary query + size comparison |
| 1:05 | Show: State 1,100–1,450 sqft vs Pine Ridge 1,050 sqft, real addresses | "The difference lives in the graph" |
| 1:20 | Ask: *"What are my setback rules and where do they come from?"* | Claude returns all 4 setbacks with verbatim BOA source quotes |
| 1:35 | End | Show `upzone.rl` file — single file, ships in the repo |

---

## Notes on the graph as an MCP tool

- All queries run in **< 3ms** — the graph fits in memory, responses are instant
- Every result carries a `source_quote` back to the original PDF — verifiable
- The agent writes Cypher it has never seen before against a schema it learned
  from `get_schema` — this is the "agent-native" property Relate is built for
- Missing relationships are as informative as present ones (see garage case)
- Two indexes recommended by the query planner during testing — added to
  `scripts/build_graph.py` for the next rebuild:
  - `CREATE INDEX FOR (n:DimensionalRule) ON (n.kind)`
  - `CREATE INDEX FOR (n:Parcel) ON (n.subdivision)`
