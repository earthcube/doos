"""Scoreboard metric definitions (SPARQL patterns over ``?d``, grouped by ``?src``).

Shared by ``build_depth_vocab.py`` (writes human-readable count queries to
``SPARQL/scoreboard/``) and ``scoreboard.py`` (runs the row form and counts
in Python so per-provider and overall distinct totals come from one request).
"""

from __future__ import annotations

from dataclasses import dataclass

from depth_vocab import DATASET, SCHEMA, VM, DepthVocab

# Provider = source token of the named graph that types ?d as schema:Dataset.
#   urn:gleaner.io:eco:<src>:...            (public DOOS graph)
#   https://gleaner.io/enhancement/x/<src>  (gleaner enhancement graphs)
#   urn:doos:<src>                          (local Oxigraph load)
PROVIDER_BIND = (
    'BIND(IF(STRSTARTS(STR(?g), "urn:gleaner.io:eco:"), '
    'STRBEFORE(STRAFTER(STR(?g), "urn:gleaner.io:eco:"), ":"), '
    'IF(STRSTARTS(STR(?g), "urn:doos:"), '
    'REPLACE(STRAFTER(STR(?g), "urn:doos:"), ":.*$", ""), '
    'REPLACE(STR(?g), "^.*/", ""))) AS ?src)'
)

PROVIDER_LABELS = {
    "ssdbiodp": "IODP SSDB",
    "bcodmo": "BCO-DMO",
    "obis": "OBIS",
    "cchdo": "CCHDO",
    "wodb": "WODB",
    "osmc": "OSMC",
    "argo": "Argo",
    "aodn": "AODN",
    "bodc": "BODC",
}


@dataclass(frozen=True)
class Metric:
    """One scoreboard column: datasets matching ``pattern``."""

    key: str
    label: str
    description: str
    pattern: str
    group: str  # "discoverability" or "signal"


def build_metrics(vocab: DepthVocab) -> list[Metric]:
    """Return metrics in display order. ``datasets`` must stay first."""
    s = SCHEMA
    return [
        Metric("datasets", "Datasets", "schema:Dataset subjects", "", "discoverability"),
        Metric(
            "google_required",
            "Name + description + url",
            "Google Dataset Search required fields all present",
            f"?d <{s}name> ?gn ; <{s}description> ?gd ; <{s}url> ?gu .",
            "discoverability",
        ),
        Metric(
            "variable_measured",
            "Has variableMeasured",
            "At least one schema:variableMeasured",
            f"?d {VM} ?anyvm .",
            "discoverability",
        ),
        Metric(
            "l1",
            "L1 depth variable",
            "A sampling-depth variable is identified (SHACL/depth_vocab.yaml rules)",
            vocab.tier_pattern(1),
            "discoverability",
        ),
        Metric(
            "l2",
            "L2 depth + range (pass)",
            "That variable has numeric minValue and maxValue",
            vocab.tier_pattern(2),
            "discoverability",
        ),
        Metric(
            "l3",
            "L3 range + unit",
            "That variable also has a recognised unit (metres or feet)",
            vocab.tier_pattern(3),
            "discoverability",
        ),
        Metric(
            "seafloor",
            "Seafloor depth",
            "Reports water depth at the station (kept separate; not sampling depth)",
            f"?d {VM} ?pv . {vocab.seafloor_group()}",
            "signal",
        ),
        Metric(
            "pressure",
            "Sea-water pressure",
            "Reports pressure (not counted as depth without a stated conversion)",
            f"?d {VM} ?pv . {vocab.pressure_group()}",
            "signal",
        ),
        Metric(
            "strict_depbelowsurf",
            "Strict DepBelowSurf",
            "variableMeasured named exactly DepBelowSurf (SHACL/depth_one.ttl)",
            f'?d {VM} ?pv . ?pv <{s}name> "DepBelowSurf" .',
            "signal",
        ),
        Metric(
            "geometry_elevation",
            "Geometry elevation",
            "schema:elevation on spatialCoverage/geo (meaning not yet agreed)",
            f"?d <{s}spatialCoverage>/<{s}geo>/<{s}elevation> ?elev .",
            "signal",
        ),
    ]


def rows_query(metric: Metric) -> str:
    """Query returning DISTINCT (?src, ?d) rows for a metric."""
    return (
        f"SELECT DISTINCT ?src ?d WHERE {{\n"
        f"  GRAPH ?g {{ ?d a {DATASET} }}\n  {PROVIDER_BIND}\n  {metric.pattern}\n}}"
    )


def count_query(metric: Metric) -> str:
    """Human-readable count-by-provider query (for the QLever UI)."""
    return (
        f"# DOOS depth scoreboard: {metric.label}\n"
        f"# {metric.description}\n"
        f"# Generated from SHACL/depth_vocab.yaml by scripts/scoreboard/build_depth_vocab.py\n"
        f"SELECT ?src (COUNT(DISTINCT ?d) AS ?datasets) WHERE {{\n"
        f"  GRAPH ?g {{ ?d a {DATASET} }}\n  {PROVIDER_BIND}\n  {metric.pattern}\n}}\n"
        f"GROUP BY ?src\nORDER BY DESC(?datasets)\n"
    )
