# Upzone — Parcel Buildability Agent for Horseshoe Bend, AR

> **"What can I actually build here?"**
>
> Point Upzone at a parcel by APN or address and it traverses the parcel's
> subdivision Bill of Assurance, the city building code, and adjacent-parcel
> covenants as a connected graph — returning a verdict with the exact
> rule-path (BOA clause + source quote) behind every constraint.

Built for the [Relate by Neo4j Hackathon](https://relate.devpost.com/) · December 2026.

---

## Use case

**Problem:** a homeowner or builder asks "what can I actually build on this lot?" The answer is scattered across the county parcel record, a subdivision's private Bill of Assurance (BOA), and the municipal code. Nobody reads all three.

**Relationships that matter:** parcel → subdivision → BOA clause → rule → use, plus parcel ↔ parcel adjacency (so you can compare the rules on either side of a boundary).

### Why this is a graph problem

Buildability is a multi-hop, conditional question. A parcel sits in a
subdivision, which is governed by a Bill of Assurance, which layers its private
covenants on top of the municipal building code. The answer is a *traversal*,
not a lookup:

```
(:Parcel)-[:IN_SUBDIVISION]->(:Subdivision)
         -[:GOVERNED_BY]->(:BOAClause)
         -[:REQUIRES]->(:DimensionalRule)-[:DEFINED_IN]->(:BOAClause)
         -[:RESTRICTS | :ALLOWS]->(:Use)
(:Parcel)-[:ADJACENT_TO]->(:Parcel)
```

The killer demo is the **adjacent-parcel rule diff**: Pine Ridge and State
subdivisions share a street boundary (Tennessee Rd / Minneapolis Ln). Both
subdivisions allow single-family dwellings — but State requires **1,100–1,450
sq ft** minimum floor area (Pine Ridge: 1,050 sq ft), and State has a
**50 ft rear setback** on specifically described lots (30 ft on standard lots,
the same as Pine Ridge). That difference is invisible
in a flat database; it's one graph query here.

---

## Graph schema

| Node | Key properties |
|------|---------------|
| `Parcel` | `apn`, `address`, `subdivision`, `owner`, `lon`, `lat`, `point` (WGS-84) |
| `Subdivision` | `name`, `boa_url`, `boa_file` |
| `BOAClause` | `subdivision`, `clause_no`, `text`, `source_quote`, `embedding` |
| `DimensionalRule` | `id`, `kind`, `op`, `value`, `unit`, `applies_to`, `condition` |
| `Use` | `id`, `name`, `category` |
| `PermitRequirement` | `id`, `name`, `fee`, `deposit`, `trigger` |
| `CodeSection` | `id`, `section`, `title`, `text`, `embedding` |

| Relationship | Meaning |
|-------------|---------|
| `ADJACENT_TO` | Geospatially derived (bbox proximity, ~10 m buffer). Stored one-way, so match it undirected: `(a)-[:ADJACENT_TO]-(b)` |
| `IN_SUBDIVISION` | Parcel → Subdivision (normalized name join) |
| `GOVERNED_BY` | Subdivision → BOAClause |
| `REQUIRES` | BOAClause → DimensionalRule |
| `RESTRICTS / ALLOWS` | BOAClause → Use |
| `DEFINED_IN` | DimensionalRule / PermitRequirement → source clause |
| `NEEDS` | Use → PermitRequirement |

---

## How it uses Relate

- **Mode:** single file (`upzone.rl`)
- **Why this mode:** the whole graph (parcels, BOA clauses, rules, code sections) is one ~1.3 MB file committed to the repo. Judges clone it and query it immediately: no server, no import step, no rebuild. The same file can also be served over MCP (`relate serve`) so an AI agent can write Cypher against it.
- **What the graph models:** the parcel → subdivision → BOA clause → dimensional rule → use chain, `ADJACENT_TO` edges between parcels, and `Use → PermitRequirement → CodeSection` links to the municipal code. See [Graph schema](#graph-schema). Every rule node carries a `source_quote` back to the original text.

**Relate features used:**
- `MERGE` / parameterized Cypher for idempotent ingest
- `CREATE POINT INDEX` on `Parcel.point` (WGS-84 points, built from GIS centroids)
- Variable-depth and multi-hop traversal for the buildability and neighbor-diff queries
- MCP server (`relate serve --mcp`) for agent access
- `CREATE VECTOR INDEX` on `BOAClause.embedding` / `CodeSection.embedding`: **indexes are created, but the stored embeddings are zero-vector placeholders.** No semantic search is implemented yet; the current queries are all graph traversals.

## Where the data lives

| Path | What |
|------|------|
| [`upzone.rl`](upzone.rl) | **The persistent Relate store** (single file, committed). Open it with `relate.connect("upzone.rl")` or `relate serve --database ./upzone.rl` |
| `data/extracted/*.json` | Structured rules and parcels the graph is built from |
| `data/raw/`, `data/ocr/`, `sources/` | Snapshotted GIS data, BOA PDFs and municipal code PDFs/OCR text |

Rebuild the store from these with `scripts/build_graph.py --reset` (see [step 3](#3--optional-rebuild-from-raw-data)).

## Demo

- Demo video: **TODO: add Devpost/YouTube link**
- Browser demo, with a **Graph view** tab that draws the parcel's neighborhood from the live `upzone.rl` (parcels, subdivisions, BOA clauses, rules, uses; click a node to see its `source_quote`). Needs the MCP server running:
  ```bash
  relate serve --database ./upzone.rl --mcp 7475      # terminal 1
  .venv/bin/python scripts/serve_demo.py              # terminal 2 → http://localhost:8742
  ```
  ![Graph view of parcel 800-07639-000: Pine Ridge and State parcels, their BOA clauses and rules](docs/screenshot-graph.png)
  *Parcel 800-07639-000 (white), its Pine Ridge and State neighbors, and the BOA clauses and rules that govern each subdivision.*
- Recorded MCP queries and results: [`docs/mcp-demo-script.md`](docs/mcp-demo-script.md), [`docs/demo-rv-case.md`](docs/demo-rv-case.md)

---

## Data sources

All raw inputs are **snapshotted in the repo** (`data/raw/`). The build runs
fully offline from those snapshots — no live API calls at judge runtime.

| Source | What | License / access |
|--------|------|-----------------|
| [Arkansas GIS Office](https://gis.arkansas.gov/) | 669 real parcel polygons (WGS-84), addresses, owner names, subdivision names | Public, free, no auth |
| [City of Horseshoe Bend BOA & Plat Maps](https://cityofhorseshoebendar.gov/boaandplatmaps/) | Bill of Assurance PDFs (native text layer, no OCR needed) | Public city website |
| City of Horseshoe Bend Municipal Code (PDFs in `sources/`) | Title 11 — Buildings & Construction (permits, fees, inspections) | Public |

---

## Setup and run

**Fastest path to a first result** (no rebuild needed):

```bash
git clone https://github.com/lineker/relate-upzone && cd relate-upzone
python3 -m venv .venv && .venv/bin/pip install relate-db==1.5.0
chmod +x upzone.sh && ./upzone.sh ask 800-07706-000
```

Details below.

### Prerequisites

| Tool | macOS | Ubuntu/Debian |
|------|-------|--------------|
| Python 3.11+ | `brew install python` | `apt install python3 python3-venv` |
| poppler (PDF tools) | `brew install poppler` | `apt install poppler-utils` |
| tesseract (OCR fallback) | `brew install tesseract` | `apt install tesseract-ocr` |

Poppler and tesseract are only needed if you rebuild from raw data (step 3).
They are **not** required to run the agent against the committed `upzone.rl`.

### 1 — Clone and create the virtual environment

```bash
git clone https://github.com/lineker/relate-upzone
cd relate-upzone

# Create and activate the venv
python3 -m venv .venv
source .venv/bin/activate        # macOS / Linux
# .venv\Scripts\activate.bat     # Windows

# Install the only Python dependency
pip install relate-db==1.5.0

# Make the CLI wrapper executable (macOS / Linux)
chmod +x upzone.sh
```

> **Note — always use `./upzone.sh` (or `.venv/bin/python -m upzone`).**
> The bare `python` on your PATH does not have `relate-db` installed.
> `upzone.sh` automatically uses `.venv/bin/python` so you don't need to
> activate the venv each time.

### 2 — The graph is already built

`upzone.rl` is committed to the repo. Skip straight to **step 4** — the agent
works immediately after `pip install relate-db`. Steps 3a–3d rebuild the graph
from scratch if you want to verify the full pipeline.

### 3 — (Optional) Rebuild from raw data

```bash
# 3a  OCR the municipal code PDFs (requires poppler + tesseract)
.venv/bin/python scripts/ocr_code.py

# 3b  Download + extract BOA PDFs (requires network)
.venv/bin/python scripts/download_boas.py --slice      # Pine Ridge + State only
.venv/bin/python scripts/extract_boa_text.py

# 3c  Pull + build parcel data (requires network)
.venv/bin/python scripts/pull_parcels.py --subdivision "PINE RIDGE" STATE
.venv/bin/python scripts/build_parcels.py

# 3d  Build the graph store
.venv/bin/python scripts/build_graph.py --reset
```

### 4 — Ask buildability questions

> **Note:** a single-file `.rl` store is locked by one process at a time. If `relate serve` is running on `upzone.rl`, `./upzone.sh` fails with `storage locked`. Stop the server first, or use the MCP/Cypher route instead.

```bash
# Is a single-family dwelling allowed on 1502 Miller Ln?
./upzone.sh ask 800-07706-000

# Is a mobile home allowed there?
./upzone.sh ask 800-07706-000 --use USE-mobilehome

# What rules apply if I search by street address?
./upzone.sh ask "1110 Tennesee"

# Show adjacent parcels + cross-subdivision rule differences
./upzone.sh neighbors 800-07639-000

# Basic parcel info
./upzone.sh parcel 800-07706-000

# JSON output (pipe-friendly)
./upzone.sh ask 800-07706-000 --json
./upzone.sh neighbors 800-07639-000 --json
```

---

## Demo queries

### Buildability verdict

```
$ ./upzone.sh ask 800-07706-000
====================================================================
UPZONE VERDICT
  Parcel:       800-07706-000
  Address:      1502 MILLER LN
  Subdivision:  PINE RIDGE
  Use asked:    USE-sfd
====================================================================

PERMITTED: a single-family dwelling is allowed in PINE RIDGE,
subject to 11 BOA requirement(s).

APPLICABLE RULES (from BOA + city code):
--------------------------------------------------
  [PINE RIDGE BOA clause 1]
    single-family dwelling is PERMITTED in PINE RIDGE
    "Each homesite in Pine Ridge Addition ... is restricted to the …"

  [PINE RIDGE BOA clause 5a]
    min floor area: min 1050.0 sqft
    "Each dwelling unit must have at least 1050 square feet of floor space …"
  ...
```

### "Why must my neighbor build a bigger house than me?"

```
$ ./upzone.sh neighbors 800-07639-000
============================================================
NEIGHBORS of 800-07639-000 (1110  TENNESEE RD)
Subdivision: PINE RIDGE
============================================================
10 adjacent parcel(s):

  * 800-12124-000         1109 S TENNESSEE RD             STATE
    800-07641-000         1202  TENNESEE RD               PINE RIDGE
    ...

CROSS-SUBDIVISION RULE DIFFERENCES (* above):
------------------------------------------------------------

  STATE  (e.g. 1109 S TENNESSEE RD):
    min floor area                  min 1450.0 sqft  (Lots 1-40, 224-226, 236, 237)
    min floor area                  min 1100.0 sqft  (standard lots)
    rear setback                    min 50.0 ft  (specifically described lots)
    rear setback                    min 30.0 ft  (standard lots)
    ...

  PINE RIDGE  (your parcel — for comparison):
    min floor area                  min 1050.0 sqft
    rear setback                    min 30.0 ft
    ...
```

### Mobile home prohibition

```
$ ./upzone.sh ask 800-07706-000 --use USE-mobilehome

PROHIBITED: a mobile home is not permitted in PINE RIDGE under the
Bill of Assurance. This is an interpretation: the BOA does not name this use,
but limits each lot to one single-family dwelling (clause 1) that must be a
permanent structure (clause 4).

  [PINE RIDGE BOA clause 1]
    mobile home is PROHIBITED in PINE RIDGE (inferred from the one-dwelling-per-lot covenant)
    "Each homesite in Pine Ridge Addition ... is restricted to the
     construction of one single family dwelling unit per lot."
```

---

## Available use IDs

| ID | Description |
|----|-------------|
| `USE-sfd` | Single-family dwelling *(default)* |
| `USE-mobilehome` | Mobile home |
| `USE-garage` | Detached garage / accessory structure *(not addressed by the Pine Ridge or State BOAs, so there is no `RESTRICTS`/`ALLOWS` edge and the verdict is `INDETERMINATE`: city code governs)* |
| `USE-duplex` | Dwelling, 2–4 units |
| `USE-commercial` | Commercial / business use |

---

## Relate MCP server

```bash
# Install the Relate CLI first (one-time, adds ~/.local/bin/relate)
curl -sSfL https://relatedb.ai/install.sh | bash

# Start the MCP server pointing at the committed graph store
relate serve --database ./upzone.rl --mcp 7475
```

Then add to your MCP client config:

```json
{
  "mcpServers": {
    "upzone": {
      "command": "relate",
      "args": ["serve", "--database", "./upzone.rl", "--mcp", "7475"]
    }
  }
}
```

Claude Code can then query the graph directly with Cypher.

> **Note on `.mcp.json`:** The repo includes a `.mcp.json` with an
> `Authorization` header. This is the Relate server's own auto-generated local
> credential, not a third-party API key; it only grants access to the local MCP
> server you run yourself. The token file (`upzone.rl.auth-token`) is gitignored,
> so a fresh clone's server may generate a different token. If your MCP client
> gets a 401, copy the token from the `upzone.rl.auth-token` file that
> `relate serve` writes next to `upzone.rl` into the `Authorization` header in
> `.mcp.json`. The CLI (`./upzone.sh`) needs no token.

### Sample questions you can ask an AI agent

Once the MCP server is connected, an AI agent (Claude Code, Cursor, etc.) can
answer free-form questions by writing Cypher against the live graph. Try these:

---

**"The county GIS says my parcel is type RV — does that mean I can live in an RV here?"**

The agent discovers that `parceltype: RV` most likely means *Residential Vacant*
(all 628 `RV` parcels have no improvements; the county's code table isn't in
this repo), not recreational vehicle permission. It then traverses to the Pine
Ridge BOA, which restricts the lot to one single-family dwelling (clause 1) that
must be a permanent structure (clause 4). The BOA never names RVs or mobile
homes, so the verdict, **PROHIBITED**, is an interpretation; the graph flags
those restrictions as inferred. A city mobile-home permit exists but cannot
override a BOA covenant.

---

**"Why must my neighbor across Tennessee Rd build a bigger house than me?"**

Parcels on opposite sides of Tennessee Rd are in different subdivisions.
The agent finds the boundary pairs via `ADJACENT_TO` edges and compares
`DimensionalRule` nodes: State subdivision requires a minimum of 1,100–1,450
sqft of floor area; Pine Ridge requires a minimum of 1,050 sqft. The invisible boundary is
one graph query.

---

**"What are my setback rules and where do they come from?"**

Returns all four setbacks (front ≥ 45 ft, rear ≥ 30 ft, interior side ≥ 15 ft,
street-facing side ≥ 30 ft) with the verbatim BOA source quote behind each one,
so you can verify against the original PDF.

---

**"Can I build a detached garage on this lot?"**

Returns 0 rows — the Pine Ridge BOA does not explicitly address detached garages.
The agent explains that the *absence of a relationship* is itself meaningful: no
restriction in the BOA, but city building code and commission approval still apply.

---

**"How much does it cost to demolish a building?"**

Traverses `PermitRequirement -[:DEFINED_IN]-> CodeSection` and returns: no fee,
$100 refundable deposit (returned on final inspection), source: Title 11 §11.04.02 p.3.

---

**"Who owns the lots next to mine?"**

Returns all adjacent parcel owners from the Arkansas GIS public record via
materialized `ADJACENT_TO` edges — no scraping, no paid service.

---

**"What permits does building a house require, and what do they cost?"**

Traverses `Use -[:NEEDS]-> PermitRequirement -[:DEFINED_IN]-> CodeSection` and
returns the full fee schedule (tiered by estimated construction value: $12 for
under $1k to $220 + $15 per $10k over $99,999), deposit, and 1-year validity
period.

---

## Project layout

```
upzone.rl                     ← the built graph store (ship this)
upzone/
  __init__.py
  __main__.py                 ← CLI entry point
  graph.py                    ← all Cypher traversals
  verdict.py                  ← verdict builder + renderers
scripts/
  build_graph.py              ← Phase E: builds upzone.rl
  build_parcels.py            ← compute adjacency + centroids
  pull_parcels.py             ← fetch parcel geodata from Arkansas GIS
  download_boas.py            ← download BOA PDFs
  extract_boa_text.py         ← extract text from BOA PDFs
  ocr_code.py                 ← OCR scanned municipal code PDFs
  serve_demo.py               ← serves the browser demo in docs/
docs/                         ← browser demo (index.html) + recorded MCP demo scripts
sources/                      ← original scanned municipal code PDFs
data/
  raw/
    parcels/                  ← snapshotted GIS parcel features (JSON)
    boa_pdfs/                 ← downloaded BOA PDFs
  ocr/
    code/                     ← OCR'd municipal code text
    boa/                      ← extracted BOA text
  extracted/
    parcels.json              ← 669 clean parcel records + adjacency edges
    code_rules.json           ← permit requirements, uses, code sections
    boa_rules.json            ← BOA clauses + dimensional rules
```

---

## AI tools used

The **verdict traversal is deterministic** — it runs real Relate queries and
produces a verdict with no LLM involvement. This project is not "only prompts."

| Component | Tool | Purpose |
|-----------|------|---------|
| `scripts/build_graph.py` | None | Pure Relate + Python |
| `upzone/graph.py` | None | Pure Cypher traversals |
| `upzone/verdict.py` | None | Pure Python verdict logic |
| Structured rule extraction (`data/extracted/`) | Claude (Anthropic) | Assisted converting OCR'd legal prose to typed JSON; every extracted rule carries a `source_quote` for human verification |
| Development assistance | Claude Code (Anthropic) | Coding assistant |

No LLM API key is required to run the agent or explore the graph.

---

## Disclaimer

*Informational only, generated from public records (Horseshoe Bend municipal
code + subdivision Bills of Assurance). Not legal or permitting advice —
verify all requirements with the City of Horseshoe Bend before any
construction.*

---

## License

MIT
