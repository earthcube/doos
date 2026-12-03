#!/usr/bin/env python3
"""DOOS depth coverage scoreboard: per-provider depth metrics from a SPARQL endpoint.

Runs the metric queries in ``scoreboard_queries.py`` (built from
``SHACL/depth_vocab.yaml``) against a SPARQL endpoint, then writes a dated
snapshot:

    runs/scoreboard/<utc>/scoreboard.jsonld   metrics contract (JSON-LD, inline @context)
    runs/scoreboard/<utc>/scoreboard.csv      one row per provider + total
    runs/scoreboard/<utc>/verification.json   SPARQL tiers vs pyshacl on a sample
    runs/scoreboard/<utc>/queries/*.rq        exact queries executed
    runs/scoreboard/<utc>/index.html          static page (also copied to docs/scoreboard/)

Usage:
    python scripts/scoreboard/scoreboard.py
    python scripts/scoreboard/scoreboard.py https://qlever.../graphspace/deepoceans --verify 40
    python scripts/scoreboard/scoreboard.py http://localhost:7878/query --verify 0 --no-docs
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import random
import shutil
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import requests
from depth_vocab import REPO_ROOT, TIER_LABELS, VOCAB_PATH, DepthVocab
from scoreboard_html import render_html
from scoreboard_queries import PROVIDER_LABELS, Metric, build_metrics, rows_query

DEFAULT_ENDPOINT = "https://qlever.geocodes-aws-dev.earthcube.org/graphspace/deepoceans"
USER_AGENT = "DOOS-Scoreboard/0.1 (+https://github.com/earthcube/doos)"
QUERY_TIMEOUT = 600
SHAPES_L3 = REPO_ROOT / "SHACL" / "depth_profile_l3.ttl"
SHAPE_NS = "https://w3id.org/doos/shapes/depth#DepthProfileL"
CONTEXT = {
    "@vocab": "https://w3id.org/doos/pipeline#",
    "schema": "https://schema.org/",
    "prov": "http://www.w3.org/ns/prov#",
    "name": "schema:name",
    "description": "schema:description",
    "dateCreated": "schema:dateCreated",
    "isBasedOn": {"@id": "schema:isBasedOn", "@type": "@id"},
    "previous": {"@id": "prov:wasRevisionOf", "@type": "@id"},
}
# Adoption measures from the DOOS wider-use review (Hermes structure). The graph
# cannot show these; they stay placeholders until the design group sets targets.
ADOPTION_PLACEHOLDERS = [
    "Providers updating records after the first publish",
    "Integrations actually tested (ODIS, DCAT/OGC, MCP agent)",
    "Users reusing records in a real workflow",
    "Provider effort and support time per record",
    "Visibility receipts sent, and whether providers acted on them",
]
DISCOVERABILITY_PLACEHOLDERS = [
    "Relevance of results to the agreed test queries",
    "Time to interpret a record",
]


def run_query(endpoint: str, query: str, accept: str = "text/csv") -> str:
    """GET a SPARQL query; raise with the server's message on failure."""
    resp = requests.get(
        endpoint,
        params={"query": query},
        headers={"Accept": accept, "User-Agent": USER_AGENT},
        timeout=QUERY_TIMEOUT,
    )
    if not resp.ok:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:500]}")
    return resp.text


def fetch_rows(endpoint: str, metric: Metric) -> dict[str, set[str]]:
    """Return provider -> set of dataset IRIs for one metric."""
    text = run_query(endpoint, rows_query(metric))
    out: dict[str, set[str]] = {}
    for row in csv.DictReader(io.StringIO(text)):
        src = (row.get("src") or "").strip() or "(unknown)"
        out.setdefault(src, set()).add(row["d"])
    return out


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def collect(endpoint: str, metrics: list[Metric]) -> tuple[dict, dict]:
    """Run every metric. Returns (sets[metric][provider], timings)."""
    sets: dict[str, dict[str, set[str]]] = {}
    timings = {}
    for metric in metrics:
        start = time.monotonic()
        print(f"  {metric.key:<22}", end="", flush=True)
        sets[metric.key] = fetch_rows(endpoint, metric)
        timings[metric.key] = round(time.monotonic() - start, 2)
        n = len(set().union(*sets[metric.key].values())) if sets[metric.key] else 0
        print(f"{n:>8,} datasets  {timings[metric.key]:>6.1f}s")
    return sets, timings


def summarize(sets: dict, metrics: list[Metric]) -> tuple[list[dict], dict]:
    """Per-provider and overall counts, ratios and derived measures."""
    providers = sorted(
        sets["datasets"], key=lambda p: len(sets["datasets"][p]), reverse=True
    )

    def block(get) -> dict:
        counts = {m.key: len(get(m.key)) for m in metrics}
        l1, l2, sea, pres = get("l1"), get("l2"), get("seafloor"), get("pressure")
        counts["l1_without_range"] = len(l1 - l2)
        counts["pressure_only"] = len(pres - l1)
        counts["sampling_and_seafloor"] = len(l1 & sea)
        total = counts["datasets"] or 1
        ratios = {k: round(v / total, 4) for k, v in counts.items() if k != "datasets"}
        return {"counts": counts, "ratios": ratios}

    rows = []
    for p in providers:
        rows.append(
            {
                "provider": p,
                "label": PROVIDER_LABELS.get(p, p),
                **block(lambda key, p=p: sets[key].get(p, set())),
            }
        )
    total = block(lambda key: set().union(*sets[key].values()) if sets[key] else set())
    total["providersPassing"] = sum(1 for r in rows if r["counts"]["l2"] > 0)
    total["providers"] = len(rows)
    return rows, total


def _tier_of(d: str, sets: dict) -> int:
    for level in (3, 2, 1):
        if any(d in s for s in sets[f"l{level}"].values()):
            return level
    return 0


def verify(endpoint: str, sets: dict, per_provider: int, seed: int) -> dict:
    """Compare SPARQL tiers with pyshacl (SHACL/depth_profile_l3.ttl) on a sample."""
    from pyshacl import validate
    from rdflib import RDF, Graph, Namespace, URIRef

    sh = Namespace("http://www.w3.org/ns/shacl#")
    rng = random.Random(seed)
    sample: list[str] = []
    for p, ds in sorted(sets["datasets"].items()):
        l1 = sets["l1"].get(p, set())
        pos = sorted(ds & l1)
        neg = sorted(ds - l1)
        half = per_provider // 2
        sample += rng.sample(pos, min(len(pos), half))
        sample += rng.sample(neg, min(len(neg), per_provider - min(len(pos), half)))

    data = Graph()
    errors = []
    for i in range(0, len(sample), 40):
        chunk = sample[i : i + 40]
        values = " ".join(f"<{d}>" for d in chunk)
        q = (
            "CONSTRUCT { ?d a <https://schema.org/Dataset> . "
            "?d <https://schema.org/variableMeasured> ?pv . ?pv ?p ?o } "
            f"WHERE {{ VALUES ?d {{ {values} }} ?d a <https://schema.org/Dataset> . "
            "OPTIONAL { ?d <https://schema.org/variableMeasured> ?pv . ?pv ?p ?o } }"
        )
        try:
            data.parse(data=run_query(endpoint, q, accept="text/turtle"), format="turtle")
        except Exception as e:  # keep going; report what could not be checked
            errors.append(f"chunk {i // 40}: {e}")

    _conforms, report, _text = validate(
        data, shacl_graph=str(SHAPES_L3), inference="none"
    )
    if not isinstance(report, Graph):
        raise RuntimeError(f"pyshacl could not run the shapes: {report}")
    failed: dict[str, set[int]] = {}
    for result in report.subjects(RDF.type, sh.ValidationResult):
        focus = str(report.value(result, sh.focusNode))
        shape = str(report.value(result, sh.sourceShape))
        failed.setdefault(focus, set()).add(int(shape.removeprefix(SHAPE_NS)))

    checked = [d for d in sample if (URIRef(d), RDF.type, None) in data]
    mismatches = []
    for d in checked:
        misses = failed.get(d, set())
        shacl_tier = next((lvl - 1 for lvl in (1, 2, 3) if lvl in misses), 3)
        sparql_tier = _tier_of(d, sets)
        if shacl_tier != sparql_tier:
            mismatches.append({"dataset": d, "sparql": sparql_tier, "shacl": shacl_tier})
    return {
        "method": "Random sample per provider (half L1, half not), CONSTRUCT from the "
        "endpoint, validated with pyshacl against SHACL/depth_profile_l3.ttl",
        "seed": seed,
        "perProvider": per_provider,
        "sampled": len(sample),
        "checked": len(checked),
        "agree": len(checked) - len(mismatches),
        "mismatches": mismatches[:50],
        "errors": errors,
    }


def previous_snapshot(out_root: Path, current: Path, endpoint: str) -> dict | None:
    """Most recent earlier snapshot for the same endpoint, if any."""
    for path in sorted(out_root.glob("*/scoreboard.jsonld"), reverse=True):
        if path.parent == current:
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if doc.get("endpoint") == endpoint:
            return doc
    return None


def write_csv(path: Path, rows: list[dict], total: dict) -> None:
    keys = list(rows[0]["counts"]) if rows else list(total["counts"])
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["provider", "label", *keys])
        for r in rows:
            writer.writerow([r["provider"], r["label"], *(r["counts"][k] for k in keys)])
        writer.writerow(["TOTAL", "All providers (distinct datasets)", *(total["counts"][k] for k in keys)])


def publish_docs(snapshot: Path) -> None:
    """Copy the snapshot page and JSON-LD to docs/scoreboard/ (stable latest URL)."""
    docs = REPO_ROOT / "docs" / "scoreboard"
    docs.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(snapshot / "index.html", docs / "index.html")
    shutil.copyfile(snapshot / "scoreboard.jsonld", docs / "scoreboard.jsonld")


def rerender(snapshot: Path, out_root: Path, publish: bool) -> int:
    """Rebuild index.html for an existing snapshot without querying."""
    try:
        doc = json.loads((snapshot / "scoreboard.jsonld").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    prev = None
    if doc.get("previous"):
        for path in out_root.glob("*/scoreboard.jsonld"):
            cand = json.loads(path.read_text(encoding="utf-8"))
            if cand.get("@id") == doc["previous"]:
                prev = cand
                break
    (snapshot / "index.html").write_text(render_html(doc, prev), encoding="utf-8")
    if publish:
        publish_docs(snapshot)
    print(f"Rendered {snapshot / 'index.html'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("endpoint", nargs="?", default=DEFAULT_ENDPOINT, help="SPARQL query URL")
    parser.add_argument(
        "--out-dir", type=Path, default=REPO_ROOT / "runs" / "scoreboard",
        help="Snapshot root (default: runs/scoreboard)",
    )
    parser.add_argument(
        "--verify", type=int, default=40, metavar="N",
        help="Datasets per provider to cross-check with pyshacl (0 = skip; default 40)",
    )
    parser.add_argument("--seed", type=int, default=2026, help="Sample seed for --verify")
    parser.add_argument(
        "--rerender", type=Path, metavar="SNAPSHOT_DIR",
        help="Only rebuild index.html from an existing snapshot (no queries)",
    )
    parser.add_argument(
        "--no-docs", action="store_true",
        help="Do not copy index.html / scoreboard.jsonld to docs/scoreboard/",
    )
    args = parser.parse_args()

    if args.rerender:
        return rerender(args.rerender, args.out_dir, publish=not args.no_docs)

    generated = datetime.now(UTC)
    stamp = generated.strftime("%Y%m%dT%H%M%SZ")
    out = args.out_dir / stamp
    suffix = 2
    while out.exists():
        out = args.out_dir / f"{stamp}-{suffix}"
        suffix += 1
    (out / "queries").mkdir(parents=True)

    vocab = DepthVocab.load()
    metrics = build_metrics(vocab)
    for m in metrics:
        (out / "queries" / f"{m.key}.rq").write_text(rows_query(m) + "\n", encoding="utf-8")

    print(f"Scoreboard: {args.endpoint}")
    try:
        sets, timings = collect(args.endpoint, metrics)
    except Exception as e:
        print(f"\nError: {e}", file=sys.stderr)
        return 1
    rows, total = summarize(sets, metrics)

    verification = None
    if args.verify > 0:
        print(f"  verifying {args.verify} datasets per provider with pyshacl ...")
        try:
            verification = verify(args.endpoint, sets, args.verify, args.seed)
            print(f"  verification: {verification['agree']}/{verification['checked']} agree")
        except Exception as e:
            verification = {"error": str(e)}
            print(f"  verification failed: {e}", file=sys.stderr)
        (out / "verification.json").write_text(
            json.dumps(verification, indent=2) + "\n", encoding="utf-8"
        )

    prev = previous_snapshot(args.out_dir, out, args.endpoint)
    doc = {
        "@context": CONTEXT,
        "@id": f"urn:doos:scoreboard:{out.name}",
        "@type": ["DepthScoreboard", "prov:Entity", "schema:Dataset"],
        "name": "DOOS depth coverage scoreboard",
        "dateCreated": generated.isoformat(),
        "endpoint": args.endpoint,
        "isBasedOn": "https://github.com/earthcube/doos/blob/main/SHACL/depth_vocab.yaml",
        "vocabularySha256": _sha256(VOCAB_PATH),
        "pass": "l2",
        "tiers": {f"l{k}": v for k, v in TIER_LABELS.items()},
        "metrics": [
            {"key": m.key, "label": m.label, "description": m.description, "group": m.group}
            for m in metrics
        ],
        "providers": rows,
        "total": total,
        "timingsSeconds": timings,
        "verification": verification,
        "adoption": {"status": "not measured", "measures": ADOPTION_PLACEHOLDERS},
        "discoverabilityNotMeasured": DISCOVERABILITY_PLACEHOLDERS,
        "previous": prev["@id"] if prev else None,
    }
    (out / "scoreboard.jsonld").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    write_csv(out / "scoreboard.csv", rows, total)
    (out / "index.html").write_text(render_html(doc, prev), encoding="utf-8")

    if not args.no_docs:
        publish_docs(out)

    t = total["counts"]
    print(
        f"\n{t['datasets']:,} datasets | L1 {t['l1']:,} | L2 (pass) {t['l2']:,} | "
        f"L3 {t['l3']:,} | strict DepBelowSurf {t['strict_depbelowsurf']:,}"
    )
    print(f"Snapshot: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
