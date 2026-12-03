#!/usr/bin/env python3
"""Build a ``.rete`` graph file from the RDF outputs generated in this repo.

By default the inputs are the provider outputs listed in
``scripts/loadToOxigraph/oxigraph_load.yaml`` (the same list the Oxigraph loader
uses), restricted to N-Triples and Turtle. Each source is staged as N-Quads in
its provider named graph (``urn:doos:<provider>``, as in the Oxigraph store),
then one ``rete build`` writes the file with an embedded Dataset Card.

Blank nodes are renamed per input file while staging: per-record outputs such as
ARGO's 2,458 profile files are URDNA2015 N-Triples that all reuse the labels
``_:c14n0`` …, and merging them as one document would join unrelated nodes.

The default graph is empty; data lives in the named graphs. Query with
``--union-default-graph`` (as the DOOS scoreboard queries expect), or use
``GRAPH ?g { … }`` patterns:

    rete sparql --union-default-graph doos.rete 'SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }'

Usage:
    python scripts/rete/build_rete.py                          # NT/TTL loader sources
    python scripts/rete/build_rete.py --formats nt,ttl,nq,jsonld   # every loader source
    python scripts/rete/build_rete.py --sources argo,bcodmo -o /tmp/two.rete
    python scripts/rete/build_rete.py path/a.ttl path/b.nt --graph urn:doos:test -o test.rete
    python scripts/rete/build_rete.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

import yaml
from pyoxigraph import DefaultGraph, NamedNode, Quad, RdfFormat, parse, serialize
from tqdm import tqdm

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = REPO_ROOT / "scripts" / "loadToOxigraph" / "oxigraph_load.yaml"
DEFAULT_OUTPUT = REPO_ROOT / "scripts" / "rete" / "output" / "doos.rete"
REPO_URL = "https://github.com/earthcube/doos"

# extension -> (config format key, pyoxigraph format)
EXTENSIONS = {
    ".nt": ("nt", RdfFormat.N_TRIPLES),
    ".ttl": ("ttl", RdfFormat.TURTLE),
    ".nq": ("nq", RdfFormat.N_QUADS),
    ".trig": ("trig", RdfFormat.TRIG),
    ".jsonld": ("jsonld", RdfFormat.JSON_LD),
    ".json": ("jsonld", RdfFormat.JSON_LD),
    ".rdf": ("rdfxml", RdfFormat.RDF_XML),
    ".owl": ("rdfxml", RdfFormat.RDF_XML),
}
QUAD_FORMATS = {"nq", "trig"}
DEFAULT_FORMATS = "nt,ttl"

# Starter queries stored in the Dataset Card. GRAPH patterns, so they answer
# without --union-default-graph (the card's own audit runs them that way).
EXAMPLE_QUERIES = [
    (
        "SELECT ?g (COUNT(*) AS ?triples) WHERE { GRAPH ?g { ?s ?p ?o } } "
        "GROUP BY ?g ORDER BY DESC(?triples)"
    ),
    (
        "PREFIX schema: <https://schema.org/> "
        "SELECT ?g (COUNT(DISTINCT ?d) AS ?datasets) WHERE { GRAPH ?g { ?d a schema:Dataset } } "
        "GROUP BY ?g ORDER BY DESC(?datasets)"
    ),
    (
        "PREFIX schema: <https://schema.org/> "
        "SELECT ?g ?d ?min ?max WHERE { GRAPH ?g { ?d schema:variableMeasured ?v . "
        '?v schema:name "DepBelowSurf" . OPTIONAL { ?v schema:minValue ?min } '
        "OPTIONAL { ?v schema:maxValue ?max } } } LIMIT 25"
    ),
]


def resolve_files(path: Path, exts: list[str]) -> list[Path]:
    """A source path's files: the file itself, or a directory's files with these extensions."""
    if path.is_file():
        return [path]
    if path.is_dir():
        files: list[Path] = []
        for ext in exts:
            files.extend(sorted(path.glob(f"*{ext}")))
        return files
    return []


def sources_from_config(config: Path, formats: set[str], only: set[str] | None) -> list[dict]:
    """Loader-config sources in the selected formats, with their files resolved."""
    data = yaml.safe_load(config.read_text(encoding="utf-8"))
    sources = []
    for src in data.get("sources", []):
        name, fmt = src["name"], src["format"]
        if only and name not in only:
            continue
        exts = [e for e, (key, _) in EXTENSIONS.items() if key == fmt]
        path = Path(src["path"])
        path = path if path.is_absolute() else REPO_ROOT / path
        entry = {"name": name, "format": fmt, "graph": src.get("graph"), "path": path,
                 "files": resolve_files(path, exts)}
        if fmt not in formats:
            entry["skipped"] = f"format {fmt} not in --formats"
        elif not entry["files"]:
            entry["skipped"] = "no files on disk"
        sources.append(entry)
    if only:
        unknown = only - {s["name"] for s in sources}
        if unknown:
            raise ValueError(f"unknown source(s) in --sources: {', '.join(sorted(unknown))}")
    return sources


def sources_from_paths(paths: list[str], graph: str | None) -> list[dict]:
    """Ad-hoc inputs: files or directories, all into one graph (or the default graph)."""
    files: list[Path] = []
    for raw in paths:
        p = Path(raw).resolve()
        found = resolve_files(p, list(EXTENSIONS))
        if not found:
            raise FileNotFoundError(f"no RDF files at {raw}")
        files.extend(found)
    return [{"name": "inputs", "format": "mixed", "graph": graph, "path": None, "files": files}]


def stage_source(source: dict, out_dir: Path, graph_mode: str) -> tuple[Path, int]:
    """Write one source as N-Quads; return (path, quad count).

    graph_mode ``provider``: triples go to the source's ``graph`` IRI; quads keep
    their own graph when the source names none (as the Oxigraph loader does).
    graph_mode ``default``: everything goes to the default graph.
    """
    target = NamedNode(source["graph"]) if source.get("graph") else None
    out_path = out_dir / f"{source['name']}.nq"
    count = 0

    def quads():
        nonlocal count
        files = source["files"]
        bar = tqdm(files, desc=f"  {source['name']}", unit="file", disable=len(files) < 20)
        for path in bar:
            ext = path.suffix.lower()
            if ext not in EXTENSIONS:
                continue
            fmt = EXTENSIONS[ext][1]
            # fresh blank nodes per file: per-record URDNA2015 files share labels
            for q in parse(path=str(path), format=fmt, rename_blank_nodes=True):
                if graph_mode == "default":
                    g = DefaultGraph()
                elif target is not None:
                    g = target
                else:
                    g = q.graph_name
                count += 1
                yield Quad(q.subject, q.predicate, q.object, g)

    with out_path.open("wb") as handle:
        serialize(quads(), handle, RdfFormat.N_QUADS)
    return out_path, count


def write_card(path: Path, sources: list[dict], args: argparse.Namespace) -> None:
    """Curated Dataset Card fields (rete derives counts, predicates, classes itself)."""
    derived = [
        str(s["path"].relative_to(REPO_ROOT)) if s.get("path") else f"{len(s['files'])} input files"
        for s in sources if not s.get("skipped")
    ]
    card = {
        "title": args.title,
        "description": args.description,
        "source": REPO_URL,
        "created": date.today().isoformat(),
        "keywords": ["ocean", "deep ocean", "depth", "schema.org", "Ocean InfoHub", "DOOS"],
        "derived_from": derived,
        "example_queries": EXAMPLE_QUERIES,
    }
    if args.license:
        card["license"] = args.license
    path.write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")


def run(cmd: list[str], capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, text=True, capture_output=capture)


def graph_counts(rete: str, output: Path) -> dict[str, int]:
    """Triples per named graph in the built file, plus the default graph."""
    query = "SELECT ?g (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } } GROUP BY ?g"
    res = json.loads(run([rete, "sparql", "--json", str(output), query], capture=True).stdout)
    counts = {b["g"]["value"]: int(b["n"]["value"]) for b in res["results"]["bindings"]}
    res = json.loads(run([rete, "sparql", "--json", str(output),
                          "SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }"], capture=True).stdout)
    counts["(default graph)"] = int(res["results"]["bindings"][0]["n"]["value"])
    return counts


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a .rete file from the repo's generated RDF (loader sources by default).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("Usage:", 1)[1],
    )
    parser.add_argument("inputs", nargs="*",
                        help="RDF files or directories instead of the loader config")
    parser.add_argument("-o", "--output", default=str(DEFAULT_OUTPUT),
                        help=f"Output .rete file (default: {DEFAULT_OUTPUT.relative_to(REPO_ROOT)})")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG),
                        help="Loader YAML whose sources are built (default: the Oxigraph loader's)")
    parser.add_argument("--sources", default=None,
                        help="Comma-separated source names from the config (default: all)")
    parser.add_argument("--formats", default=DEFAULT_FORMATS,
                        help=f"Config source formats to include (default: {DEFAULT_FORMATS}; "
                             "others: nq, trig, jsonld)")
    parser.add_argument("--graph", default=None,
                        help="Named graph IRI for positional inputs (default: default graph)")
    parser.add_argument("--graph-mode", choices=["provider", "default"], default="provider",
                        help="provider: one named graph per source (default); "
                             "default: everything in the default graph")
    parser.add_argument("--title", default="DOOS deep-ocean metadata graph",
                        help="Dataset Card title")
    parser.add_argument("--description",
                        default="Schema.org dataset descriptions from DOOS provider pipelines "
                                "(ARGO, OBIS, AODN, BODC, BCO-DMO, ...), one named graph per "
                                "provider (urn:doos:<provider>). Query with "
                                "--union-default-graph or GRAPH patterns.",
                        help="Dataset Card description")
    parser.add_argument("--license", default=None,
                        help="Dataset Card license (left out unless given; the sources differ)")
    parser.add_argument("--no-pyramid", action="store_true",
                        help="Pass --no-pyramid to rete build (smaller file, no community queries)")
    parser.add_argument("--label-index", action="store_true",
                        help="Pass --label-index to rete build (prefix search on names)")
    parser.add_argument("--keep-staging", action="store_true",
                        help="Keep the staged N-Quads directory and print its path")
    parser.add_argument("--rete", default=shutil.which("rete") or "rete",
                        help="Path to the rete CLI")
    parser.add_argument("--dry-run", action="store_true",
                        help="List what would be built and exit")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output = Path(args.output).resolve()
    formats = {f.strip() for f in args.formats.split(",") if f.strip()}
    only = {s.strip() for s in args.sources.split(",")} if args.sources else None

    try:
        if args.inputs:
            sources = sources_from_paths(args.inputs, args.graph)
        else:
            sources = sources_from_config(Path(args.config), formats, only)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    print("Sources:")
    for s in sources:
        where = "default graph" if args.graph_mode == "default" else (s.get("graph") or "embedded graphs")
        note = f"  SKIPPED ({s['skipped']})" if s.get("skipped") else ""
        print(f"  {s['name']:12} {s['format']:7} {len(s['files']):5} files  -> {where}{note}")
    active = [s for s in sources if not s.get("skipped")]
    if not active:
        print("Error: nothing to build", file=sys.stderr)
        sys.exit(1)
    if args.dry_run:
        return
    if not shutil.which(args.rete) and not Path(args.rete).is_file():
        print(f"Error: rete CLI not found ({args.rete}); see https://caviri.github.io/rete/docs/",
              file=sys.stderr)
        sys.exit(1)

    staging = Path(tempfile.mkdtemp(prefix="doos-rete-"))
    try:
        print("Staging N-Quads:")
        staged, expected = [], {}
        for s in active:
            path, n = stage_source(s, staging, args.graph_mode)
            staged.append(path)
            key = "(default graph)" if args.graph_mode == "default" else (s.get("graph") or "(embedded)")
            expected[key] = expected.get(key, 0) + n
            print(f"  {s['name']:12} {n:9,d} quads")

        card_file = staging / "card.json"
        write_card(card_file, active, args)
        output.parent.mkdir(parents=True, exist_ok=True)
        cmd = [args.rete, "build", *map(str, staged), "-o", str(output),
               "--card-file", str(card_file), "--progress", "off"]
        if args.no_pyramid:
            cmd.append("--no-pyramid")
        if args.label_index:
            cmd.append("--label-index")
        print("Building:", " ".join(Path(c).name if c.startswith(str(staging)) else c for c in cmd))
        run(cmd)
        run([args.rete, "verify", str(output)], capture=True)

        counts = graph_counts(args.rete, output)
        print(f"Built {output} ({output.stat().st_size / 1e6:.2f} MB), content hash verified")
        for g, n in sorted(counts.items(), key=lambda kv: -kv[1]):
            if n:
                print(f"  {g:28} {n:9,d} triples")
        # duplicates collapse in rete (a graph is a set), so built <= staged
        problems = [
            f"{g}: staged {n:,} > built {counts.get(g, 0):,} (duplicates collapsed?)"
            for g, n in expected.items() if g != "(embedded)" and counts.get(g, 0) > n
        ]
        for p in problems:
            print(f"  warning: {p}", file=sys.stderr)

        manifest = {
            "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "rete": run([args.rete, "--version"], capture=True).stdout.strip(),
            "output": str(output.relative_to(REPO_ROOT)) if output.is_relative_to(REPO_ROOT) else str(output),
            "graph_mode": args.graph_mode,
            "sources": [
                {"name": s["name"], "format": s["format"], "graph": s.get("graph"),
                 "files": len(s["files"]), **({"skipped": s["skipped"]} if s.get("skipped") else {})}
                for s in sources
            ],
            "staged_quads": expected,
            "built_triples": counts,
        }
        manifest_path = output.with_suffix(".manifest.json")
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"Manifest: {manifest_path}")
    except subprocess.CalledProcessError as e:
        print(f"Error: {' '.join(map(str, e.cmd[:2]))} failed (exit {e.returncode})", file=sys.stderr)
        if e.stderr:
            print(e.stderr, file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        if args.keep_staging:
            print(f"Staging kept: {staging}")
        else:
            shutil.rmtree(staging, ignore_errors=True)


if __name__ == "__main__":
    main()
