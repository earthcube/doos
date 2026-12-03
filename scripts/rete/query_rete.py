#!/usr/bin/env python3
"""Query the DOOS ``.rete`` graph file, locally or straight from GitHub.

A ``.rete`` file answers SPARQL over HTTP range requests, so a published file is
queried in place: only the parts a query needs are fetched, nothing is
downloaded whole. This wraps the ``rete`` CLI (``rete sparql`` for a local
path, ``rete sparql-url`` for a URL) with a few named queries and a plain table
output.

All DOOS data sits in named graphs (``urn:doos:<provider>``); queries run with
``--union-default-graph`` so ``?s ?p ?o`` sees all of them (``--no-union`` to
turn that off).

Usage:
    python scripts/rete/query_rete.py --list                 # named queries
    python scripts/rete/query_rete.py card                   # what is in the file
    python scripts/rete/query_rete.py datasets               # datasets per provider
    python scripts/rete/query_rete.py depth --limit 10       # DepBelowSurf ranges
    python scripts/rete/query_rete.py dataset --iri https://www.bco-dmo.org/dataset/471977
    python scripts/rete/query_rete.py --sparql 'SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }'
    python scripts/rete/query_rete.py datasets --target scripts/rete/output/doos.rete
    python scripts/rete/query_rete.py datasets --json
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_URL = "https://raw.githubusercontent.com/earthcube/doos/main/scripts/rete/output/doos.rete"
LOCAL_FILE = Path(__file__).resolve().parent / "output" / "doos.rete"

PREFIX = "PREFIX schema: <https://schema.org/>\n"

QUERIES = {
    "graphs": (
        "Triples per provider graph",
        "SELECT ?graph (COUNT(*) AS ?triples) WHERE { GRAPH ?graph { ?s ?p ?o } } "
        "GROUP BY ?graph ORDER BY DESC(?triples)",
    ),
    "datasets": (
        "schema:Dataset count per provider graph",
        PREFIX + "SELECT ?graph (COUNT(DISTINCT ?d) AS ?datasets) "
        "WHERE { GRAPH ?graph { ?d a schema:Dataset } } GROUP BY ?graph ORDER BY DESC(?datasets)",
    ),
    "depth": (
        "Datasets with a DepBelowSurf variable and its range (if given)",
        PREFIX + "SELECT ?graph ?dataset ?min ?max ?unit WHERE { GRAPH ?graph { "
        "?dataset schema:variableMeasured ?v . ?v schema:name \"DepBelowSurf\" . "
        "OPTIONAL { ?v schema:minValue ?min } OPTIONAL { ?v schema:maxValue ?max } "
        "OPTIONAL { ?v schema:unitText ?unit } } } ORDER BY ?graph ?dataset LIMIT {limit}",
    ),
    "variables": (
        "Most common variableMeasured names",
        PREFIX + "SELECT ?name (COUNT(DISTINCT ?d) AS ?datasets) WHERE { "
        "?d schema:variableMeasured ?v . ?v schema:name ?name } "
        "GROUP BY ?name ORDER BY DESC(?datasets) LIMIT {limit}",
    ),
    "search": (
        "Datasets whose name contains --text (case-insensitive)",
        PREFIX + "SELECT ?graph ?dataset ?name WHERE { GRAPH ?graph { "
        "?dataset a schema:Dataset ; schema:name ?name . "
        "FILTER(CONTAINS(LCASE(STR(?name)), LCASE(\"{text}\"))) } } LIMIT {limit}",
    ),
    "dataset": (
        "Every statement about one dataset (--iri)",
        "SELECT ?p ?o WHERE { <{iri}> ?p ?o } ORDER BY ?p LIMIT {limit}",
    ),
}


def find_rete(path: str | None) -> str:
    rete = path or shutil.which("rete")
    if not rete:
        print("Error: rete CLI not found; install with `cargo install rete-cli --locked` "
              "(https://caviri.github.io/rete/docs/)", file=sys.stderr)
        sys.exit(1)
    return rete


def is_url(target: str) -> bool:
    return target.startswith(("http://", "https://"))


def run_card(rete: str, target: str) -> int:
    cmd = [rete, "card-url" if is_url(target) else "card", target]
    return subprocess.run(cmd, check=False).returncode


def run_sparql(rete: str, target: str, query: str, union: bool) -> dict:
    cmd = [rete, "sparql-url" if is_url(target) else "sparql", "--json"]
    if union:
        cmd.append("--union-default-graph")
    cmd += ["--query-file", "-", target]
    proc = subprocess.run(cmd, input=query, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"rete exited {proc.returncode}")
    return json.loads(proc.stdout)


def short(term: dict) -> str:
    """Compact display of a SPARQL JSON term."""
    value = term.get("value", "")
    if term.get("type") == "bnode":
        return f"_:{value}"
    if term.get("type") == "literal" and "xml:lang" in term:
        return f"{value}@{term['xml:lang']}"
    return value


def print_table(result: dict, width: int = 70) -> None:
    if "boolean" in result:
        print(result["boolean"])
        return
    cols = result["head"]["vars"]
    rows = [[short(b.get(c, {})) for c in cols] for b in result["results"]["bindings"]]
    clip = lambda s: s if len(s) <= width else s[: width - 1] + "…"
    rows = [[clip(v) for v in r] for r in rows]
    widths = [max([len(c)] + [len(r[i]) for r in rows]) for i, c in enumerate(cols)]
    print("  ".join(c.ljust(w) for c, w in zip(cols, widths)))
    print("  ".join("-" * w for w in widths))
    for r in rows:
        print("  ".join(v.ljust(w) for v, w in zip(r, widths)))
    print(f"({len(rows)} row{'s' if len(rows) != 1 else ''})")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Query the DOOS .rete graph (local file or URL) with the rete CLI.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Usage:" + __doc__.split("Usage:", 1)[1],
    )
    parser.add_argument("name", nargs="?", help=f"card, or a named query: {', '.join(QUERIES)}")
    parser.add_argument("--target", default=DEFAULT_URL,
                        help="URL or path of the .rete file (default: the copy on GitHub)")
    parser.add_argument("--local", action="store_true",
                        help=f"Use the local build ({LOCAL_FILE.relative_to(LOCAL_FILE.parents[2])})")
    parser.add_argument("--sparql", help="Run this SPARQL instead of a named query")
    parser.add_argument("--query-file", help="Run the SPARQL in this file")
    parser.add_argument("--iri", help="Dataset IRI for the 'dataset' query")
    parser.add_argument("--text", help="Search text for the 'search' query")
    parser.add_argument("--limit", type=int, default=25, help="Row limit for named queries")
    parser.add_argument("--no-union", action="store_true",
                        help="Query the (empty) default graph only, without --union-default-graph")
    parser.add_argument("--json", action="store_true", help="Print SPARQL results JSON")
    parser.add_argument("--show-query", action="store_true", help="Print the SPARQL before running")
    parser.add_argument("--list", action="store_true", help="List the named queries")
    parser.add_argument("--rete", help="Path to the rete CLI (default: on PATH)")
    args = parser.parse_args()

    if args.list:
        for key, (title, _) in QUERIES.items():
            print(f"  {key:10} {title}")
        print(f"  {'card':10} The file's Dataset Card (counts, graphs, starter queries)")
        return

    target = str(LOCAL_FILE) if args.local else args.target
    rete = find_rete(args.rete)

    if args.name == "card":
        sys.exit(run_card(rete, target))

    if args.sparql:
        query = args.sparql
    elif args.query_file:
        query = Path(args.query_file).read_text(encoding="utf-8")
    elif args.name in QUERIES:
        if args.name == "dataset" and not args.iri:
            parser.error("the 'dataset' query needs --iri")
        if args.name == "search" and not args.text:
            parser.error("the 'search' query needs --text")
        query = QUERIES[args.name][1]
        query = (query.replace("{limit}", str(args.limit))
                 .replace("{iri}", args.iri or "")
                 .replace("{text}", (args.text or "").replace('"', '\\"')))
    else:
        parser.error("give card, a named query (--list), --sparql or --query-file")

    if args.show_query:
        print(query, file=sys.stderr)
    try:
        result = run_sparql(rete, target, query, union=not args.no_union)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print_table(result)


if __name__ == "__main__":
    main()
