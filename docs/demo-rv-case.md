# Demo Case: "Is RV Living Allowed on My Lot?"

## Why this question is interesting

The test parcel (`800-07706-000`, 1502 Miller Ln, Pine Ridge) has
`parceltype: RV` in the county GIS records. In fact **628 of the 669 parcels
in this graph — 94% — are GIS-classified as type `RV`**. It is a reasonable
question for a landowner to ask: *"The county calls this an RV lot — can I
live in an RV here?"*

The answer requires traversing three different layers of authority that are
only connected as a graph:

```
GIS parceltype = "RV"            ← county land classification
       ↓
Pine Ridge BOA clause 1          ← private subdivision covenant
       ↓
City building code (Title 11)    ← municipal permit rules
```

No single document answers the question. The graph does.

---

## The graph traversal

### Step 1 — What does "parceltype: RV" actually mean?

`RV` is an **Izard County assessor classification code** — it means
*Residential Vacant* (an unimproved residential lot), not "recreational
vehicle." The county uses it for empty lots awaiting construction. This is
a critical disambiguation: the GIS label sounds like it permits RV living
but it actually just means the lot is vacant.

```cypher
MATCH (p:Parcel {apn: '800-07706-000'})
RETURN p.parceltype, p.address, p.owner
-- parceltype: "RV" (Residential Vacant), address: "1502 MILLER LN"
```

### Step 2 — What does the subdivision BOA say about uses?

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

The BOA says nothing about "RV" explicitly. But it **does** restrict mobile
homes — and a recreational vehicle used as a dwelling falls under that
category. The source text:

> *"Each homesite in Pine Ridge Addition … is restricted to the construction
> of one single family dwelling unit per lot."*

An RV is not a "single family dwelling unit constructed on the lot." It is
either a mobile structure (closest to mobile home) or simply outside the
permitted use set entirely.

### Step 3 — Does the city code have an RV permit?

```cypher
MATCH (u:Use)-[:NEEDS]->(pr:PermitRequirement)
RETURN u.name, pr.name, pr.fee, pr.source_ref
```

The city's Title 11 defines permits for:
- **Building** (new construction / alteration)
- **Mobile home installation** — $75 install, $10 removal
- **Demolition**
- **Building move**

There is no RV-specific permit. The closest is the **mobile home
installation permit** — but that permit only matters if the use is first
allowed by the BOA. It isn't.

### Full evidence path

```
(:Parcel {apn: '800-07706-000', parceltype: 'RV'})
  -[:IN_SUBDIVISION]->
(:Subdivision {name: 'PINE RIDGE'})
  -[:GOVERNED_BY]->
(:BOAClause {clause_no: '1', text: 'restricted to one SFD per lot'})
  -[:RESTRICTS]->
(:Use {id: 'USE-mobilehome', name: 'mobile home'})

+ city code has no RV use category → no permit path exists
```

---

## Verdict

**RV living is NOT permitted on this parcel** for two compounding reasons:

1. **"RV" in the GIS does not mean recreational vehicle** — it means
   *Residential Vacant* (empty lot awaiting construction).
2. **The Pine Ridge BOA (clause 1) restricts the lot to one single-family
   dwelling unit** — an RV used as a residence is not a constructed SFD,
   and mobile homes are explicitly prohibited by the same clause.

The city does have a mobile home installation permit, but a permit from the
city cannot override a BOA restriction — the BOA is a private covenant that
runs with the land.

---

## Why this demo matters for the graph argument

This question cannot be answered by looking at any single document:

- The GIS record alone suggests RV use might be appropriate
- The BOA alone doesn't use the word "RV"
- The city code alone has a mobile home permit that looks like a path to approval

Only the **connected graph** reveals that:
1. The GIS classification is a county code (not a use permission)
2. The BOA closes the mobile-home / non-SFD path
3. The city permit is moot because the BOA blocks the use upstream

This is exactly the kind of reasoning that justifies a graph — the answer
lives in the **relationships between documents**, not in any one document.

---

## Running this query

```bash
# The CLI verdict (uses pre-traversed graph)
./upzone.sh ask 800-07706-000 --use USE-mobilehome

# Or via the Relate MCP server — start it, then ask Claude Code:
#   "Query upzone.rl: is RV living allowed on parcel 800-07706-000?
#    Check the BOA covenants, the GIS parcel type meaning, and the city
#    permit code, and show the full evidence path."
relate serve --database ./upzone.rl --mcp 7475
```

---

## Suggested demo script (video)

1. Show the parcel in the county GIS map — highlight `parceltype: RV`
2. Run `./upzone.sh parcel 800-07706-000` — point out `parceltype: RV`
3. Ask: *"Does RV mean I can park an RV and live in it?"*
4. Run `./upzone.sh ask 800-07706-000 --use USE-mobilehome`
5. Walk through the three-layer reasoning:
   - GIS `RV` = Residential Vacant (not recreational vehicle)
   - BOA clause 1 restricts to SFD, explicitly prohibits mobile homes
   - City permit for mobile homes exists but is blocked by the BOA upstream
6. Show the graph traversal: *"The answer lives in the connections, not in
   any single record."*
