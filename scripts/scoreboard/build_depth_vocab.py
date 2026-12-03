#!/usr/bin/env python3
"""Generate depth shapes, alias UPDATE and scoreboard queries from depth_vocab.yaml.

Outputs (overwritten; do not hand-edit):
    SHACL/depth_profile.ttl         L1 + L2 (pass = sampling depth with numeric range)
    SHACL/depth_profile_l3.ttl      L1 + L2 + L3 (adds a recognised unit)
    SPARQL/alias_depthbelowsurf.ru  load --alias UPDATE (sampling depth -> DepBelowSurf)
    SPARQL/scoreboard/<metric>.rq   count-by-provider queries for the QLever UI

Usage:
    python scripts/scoreboard/build_depth_vocab.py
    python scripts/scoreboard/build_depth_vocab.py --check   # exit 1 if outputs are stale
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from depth_vocab import (
    DATASET,
    NAME,
    REPO_ROOT,
    TIER_LABELS,
    VM,
    VOCAB_PATH,
    DepthVocab,
)
from scoreboard_queries import build_metrics, count_query

HEADER = "Generated from SHACL/depth_vocab.yaml by scripts/scoreboard/build_depth_vocab.py. Do not edit."

TIER_MESSAGES = {
    1: "No sampling-depth variableMeasured (see SHACL/depth_vocab.yaml; "
    "seafloor depth, pressure and below-seafloor depth do not count)",
    2: "Sampling-depth variable lacks numeric schema:minValue and schema:maxValue",
    3: "Sampling-depth variable with a range lacks a recognised unit (metres or feet)",
}


def shape_ttl(vocab: DepthVocab, levels: tuple[int, ...], title: str) -> str:
    """Turtle shapes: one SPARQL-based NodeShape per tier on schema:Dataset.

    SHACL forbids MINUS in SPARQL constraints, so shapes use FILTER NOT EXISTS.
    """
    vocab = vocab.with_negation("not_exists")
    blocks = []
    for level in levels:
        pattern = vocab.tier_pattern(level, dataset="$this")
        select = (
            f"SELECT $this WHERE {{\n"
            f"        $this a {DATASET} .\n"
            f"        FILTER NOT EXISTS {{ {pattern} }}\n"
            f"      }}"
        )
        if '"""' in select:
            raise ValueError("generated SPARQL contains a triple quote")
        blocks.append(
            f""":DepthProfileL{level}
    a sh:NodeShape ;
    sh:targetClass schema:Dataset ;
    rdfs:label "{TIER_LABELS[level]}" ;
    sh:sparql [
        a sh:SPARQLConstraint ;
        sh:message "{TIER_MESSAGES[level]}" ;
        sh:select \"\"\"
      {select}
\"\"\"
    ] .
"""
        )
    return (
        f"# {title}\n# {HEADER}\n#\n"
        "# Tiers (per schema:Dataset; L2/L3 must hold on the same variable as L1):\n"
        + "".join(f"#   {TIER_LABELS[lvl]}\n" for lvl in (1, 2, 3))
        + "# Pass = L2. SHACL/depth_one.ttl stays the strict DepBelowSurf check.\n\n"
        "@prefix : <https://w3id.org/doos/shapes/depth#> .\n"
        "@prefix sh: <http://www.w3.org/ns/shacl#> .\n"
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
        "@prefix schema: <https://schema.org/> .\n\n" + "\n".join(blocks)
    )


def alias_update(vocab: DepthVocab) -> str:
    """SPARQL UPDATE adding schema:name "DepBelowSurf" to sampling-depth variables."""
    return f"""# SPARQL UPDATE: add the OIH canonical depth name to sampling-depth variables.
# {HEADER}
#
# For each schema:variableMeasured value classified as sampling depth by
# SHACL/depth_vocab.yaml (curated names, NERC/CF ids; never seafloor depth,
# pressure or below-seafloor depth), INSERT schema:name "DepBelowSurf" in the
# same named graph. Original names, ranges and units are left unchanged.
#
# Apply against Oxigraph (or any SPARQL 1.1 Update endpoint), e.g.:
#   python scripts/loadToOxigraph/loadToOxigraph.py --export-only --alias
#   ./SPARQL/alias_depthbelowsurf.sh http://localhost:7878
#
# Re-running is safe: FILTER NOT EXISTS skips values that already have it.

INSERT {{
  GRAPH ?g {{ ?pv {NAME} "DepBelowSurf" . }}
}}
WHERE {{
  GRAPH ?g {{
    ?d {VM} ?pv .
    {vocab.sampling_group("?pv")}
    FILTER NOT EXISTS {{ ?pv {NAME} "DepBelowSurf" }}
  }}
}}
"""


def outputs(vocab: DepthVocab) -> dict[Path, str]:
    """Map output path -> content."""
    files = {
        REPO_ROOT / "SHACL" / "depth_profile.ttl": shape_ttl(
            vocab, (1, 2), "DOOS relaxed depth profile: L1 + L2 (pass = L2)"
        ),
        REPO_ROOT / "SHACL" / "depth_profile_l3.ttl": shape_ttl(
            vocab, (1, 2, 3), "DOOS relaxed depth profile: L1 + L2 + L3 (units)"
        ),
        REPO_ROOT / "SPARQL" / "alias_depthbelowsurf.ru": alias_update(vocab),
    }
    for metric in build_metrics(vocab):
        files[REPO_ROOT / "SPARQL" / "scoreboard" / f"{metric.key}.rq"] = count_query(metric)
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--vocab", type=Path, default=VOCAB_PATH, help="Vocabulary YAML")
    parser.add_argument(
        "--check", action="store_true", help="Exit 1 if any output differs; write nothing"
    )
    args = parser.parse_args()

    try:
        vocab = DepthVocab.load(args.vocab)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    stale = []
    for path, content in outputs(vocab).items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == content:
            continue
        stale.append(path)
        if not args.check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            print(f"wrote {path.relative_to(REPO_ROOT)}")
    if args.check and stale:
        for path in stale:
            print(f"stale: {path.relative_to(REPO_ROOT)}", file=sys.stderr)
        return 1
    if not stale:
        print("all outputs up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
