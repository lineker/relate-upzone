"""Upzone verdict engine.

Takes raw graph data (from upzone.graph) and produces a structured
Verdict object — no LLM required for the core logic.
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass, field

DISCLAIMER = (
    "Informational only, generated from public records "
    "(Horseshoe Bend municipal code + subdivision Bills of Assurance). "
    "Not legal or permitting advice — verify requirements with the "
    "City of Horseshoe Bend before any construction."
)


@dataclass
class RuleResult:
    source: str          # e.g. "PINE RIDGE clause 5a"
    kind: str            # e.g. "min_floor_area"
    description: str     # human-readable single line
    source_quote: str    # verbatim text from BOA/code


@dataclass
class Verdict:
    apn: str
    address: str
    subdivision: str
    use_requested: str
    allowed: bool | None      # None = indeterminate (use not explicitly listed)
    summary: str              # one-sentence headline
    rules: list[RuleResult] = field(default_factory=list)
    permit: dict | None = None
    neighbor_diffs: list[dict] = field(default_factory=list)
    disclaimer: str = DISCLAIMER


# ------------------------------------------------------------------ #
# Verdict builder
# ------------------------------------------------------------------ #

def _fmt_dim(d: dict) -> str:
    cond = f" ({d['condition']})" if d.get("condition") else ""
    return f"{d['kind'].replace('_', ' ')}: {d['op']} {d['value']} {d['unit']}{cond}"


def build_verdict(
    rules_data: dict,
    use_id: str,
    permit: dict | None,
    neighbor_diffs: list[dict],
) -> Verdict:
    """
    rules_data:    output of graph.get_subdivision_rules()
    use_id:        e.g. "USE-sfd"
    permit:        output of graph.get_permit_for_use() or None
    neighbor_diffs: output of graph.get_neighbor_diff()
    """
    if not rules_data:
        return Verdict(
            apn="?", address="unknown", subdivision="unknown",
            use_requested=use_id, allowed=None,
            summary="Parcel not found in the graph.",
        )

    parcel = rules_data["parcel"]
    sub = rules_data["subdivision"]
    clauses = rules_data["clauses"]

    apn = parcel.get("apn", "?")
    address = parcel.get("address", "unknown")
    sub_name = sub.get("name", "unknown")

    # Determine if the requested use is explicitly allowed or restricted
    all_allowed_ids = {u["id"] for u in rules_data["uses_allowed"]}
    all_restricted_ids = {u["id"] for u in rules_data["uses_restricted"]}

    if use_id in all_restricted_ids:
        allowed = False
    elif use_id in all_allowed_ids:
        allowed = True
    else:
        allowed = None  # not explicitly mentioned — city code governs

    # Collect rule evidence for the requested use
    rules: list[RuleResult] = []
    for cl in clauses:
        source_label = f"{sub_name} BOA clause {cl['clause_no']}"
        quote = cl.get("source_quote", "")

        # Use restrictions/allowances touching our use
        for u in cl["restricts"]:
            if u["id"] == use_id:
                rules.append(RuleResult(
                    source=source_label,
                    kind="use_restriction",
                    description=f"{u['name']} is PROHIBITED in {sub_name} (inferred from the one-dwelling-per-lot covenant)",
                    source_quote=quote,
                ))
        for u in cl["allows"]:
            if u["id"] == use_id:
                rules.append(RuleResult(
                    source=source_label,
                    kind="use_allowed",
                    description=f"{u['name']} is PERMITTED in {sub_name}",
                    source_quote=quote,
                ))

        # Dimensional rules for the requested use
        for d in cl["requires"]:
            if d.get("applies_to") == use_id or d.get("applies_to") is None:
                rules.append(RuleResult(
                    source=source_label,
                    kind=d["kind"],
                    description=_fmt_dim(d),
                    source_quote=quote,
                ))

    # Summary line
    use_names = {
        "USE-sfd":        "a single-family dwelling",
        "USE-mobilehome": "a mobile home",
        "USE-garage":     "a detached garage / accessory structure",
        "USE-duplex":     "a 2–4 unit dwelling",
        "USE-commercial": "a commercial/business use",
    }
    use_label = use_names.get(use_id, use_id)

    if allowed is False:
        summary = (
            f"PROHIBITED: {use_label} is not permitted in {sub_name} under the "
            f"Bill of Assurance. This is an interpretation: the BOA does not name "
            f"this use, but limits each lot to one single-family dwelling "
            f"(clause 1) that must be a permanent structure (clause 4)."
        )
    elif allowed is True:
        summary = (
            f"PERMITTED: {use_label} is allowed in {sub_name}, "
            f"subject to {len(rules)} BOA requirement(s)."
        )
    else:
        summary = (
            f"INDETERMINATE: {use_label} is not explicitly listed in the "
            f"{sub_name} BOA — city building code governs. "
            f"A building permit is required for most construction."
        )

    return Verdict(
        apn=apn,
        address=address,
        subdivision=sub_name,
        use_requested=use_id,
        allowed=allowed,
        summary=summary,
        rules=rules,
        permit=permit,
        neighbor_diffs=neighbor_diffs,
        disclaimer=DISCLAIMER,
    )


# ------------------------------------------------------------------ #
# Plain-text renderer
# ------------------------------------------------------------------ #

def render_verdict(v: Verdict) -> str:
    lines = [
        "=" * 68,
        f"UPZONE VERDICT",
        f"  Parcel:       {v.apn}",
        f"  Address:      {v.address}",
        f"  Subdivision:  {v.subdivision}",
        f"  Use asked:    {v.use_requested}",
        "=" * 68,
        "",
        v.summary,
        "",
    ]

    if v.rules:
        lines.append("APPLICABLE RULES (from BOA + city code):")
        lines.append("-" * 50)
        for r in v.rules:
            lines.append(f"  [{r.source}]")
            lines.append(f"    {r.description}")
            if r.source_quote:
                q = textwrap.shorten(r.source_quote, width=72, placeholder=" …")
                lines.append(f'    "{q}"')
            lines.append("")

    if v.permit:
        lines += [
            "PERMIT REQUIRED:",
            "-" * 50,
            f"  {v.permit['name']}",
            f"  Fee:     {v.permit.get('fee', 'see city schedule')}",
            f"  Deposit: {v.permit.get('deposit', 'none')}",
            f"  Source:  {v.permit.get('source_ref', '')}",
            "",
        ]

    if v.neighbor_diffs:
        lines += [
            "ADJACENT SUBDIVISIONS WITH DIFFERENT RULES:",
            "-" * 50,
        ]
        for nd in v.neighbor_diffs:
            lines.append(f"  {nd['subdivision']}  (e.g. {nd['example_addr'] or nd['example_apn']})")
            for d in nd["dim_rules"]:
                lines.append(f"    {_fmt_dim(d)}")
            lines.append("")

    lines += [
        "─" * 68,
        f"NOTE: {textwrap.fill(v.disclaimer, width=64, subsequent_indent='      ')}",
        "─" * 68,
    ]

    return "\n".join(lines)


def render_verdict_json(v: Verdict) -> dict:
    """Structured JSON-friendly representation of the verdict."""
    return {
        "apn": v.apn,
        "address": v.address,
        "subdivision": v.subdivision,
        "use_requested": v.use_requested,
        "allowed": v.allowed,
        "summary": v.summary,
        "rules": [
            {
                "source": r.source,
                "kind": r.kind,
                "description": r.description,
                "source_quote": r.source_quote,
            }
            for r in v.rules
        ],
        "permit": v.permit,
        "neighbor_diffs": v.neighbor_diffs,
        "disclaimer": v.disclaimer,
    }
