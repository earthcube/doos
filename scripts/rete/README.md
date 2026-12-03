# rete: DOOS graph as a single `.rete` file

[rete](https://caviri.github.io/rete/docs/) (v0.7.10 tested; the project calls
itself experimental, with breaking changes expected before 1.0) packs an RDF
graph into one immutable file. The file can be queried locally, or over HTTP
range requests from any static host (GitHub Pages, raw.githubusercontent, R2,
Zenodo) without downloading it whole.

`build_rete.py` turns the RDF this repo generates into such a file.

## Quick start

```bash
source .venv/bin/activate          # pyoxigraph, PyYAML, tqdm
python scripts/rete/build_rete.py  # → scripts/rete/output/doos.rete (+ doos.manifest.json)

rete card scripts/rete/output/doos.rete
rete sparql --union-default-graph scripts/rete/output/doos.rete \
  'SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }'
```

## What it builds

**Inputs.** By default these are the provider outputs listed in
`scripts/loadToOxigraph/oxigraph_load.yaml` (the list the Oxigraph loader uses),
restricted to **N-Triples and Turtle**. `--formats nt,ttl,nq,jsonld` adds the
N-Quads (OBIS, BODC) and JSON-LD (AODN sample) sources. Positional paths
(files or directories) replace the config entirely.

```bash
python scripts/rete/build_rete.py --dry-run                     # list sources, build nothing
python scripts/rete/build_rete.py --formats nt,ttl,nq,jsonld    # every loader source
python scripts/rete/build_rete.py --sources argo,bcodmo -o /tmp/two.rete
python scripts/rete/build_rete.py a.ttl b.nt --graph urn:doos:test -o test.rete
python scripts/rete/build_rete.py --graph-mode default          # no named graphs
```

**How it builds:**

1. **Staging.** Each source is written as N-Quads (pyoxigraph, in a temp dir)
   into its provider graph `urn:doos:<provider>`, the same graph names the
   Oxigraph store uses, so the scoreboard's provider detection works unchanged.
   Blank nodes are renamed **per input file**: ARGO's 2,458 profile files are
   URDNA2015 N-Triples that all reuse `_:c14n0` …, and treating them as one
   document would join unrelated nodes.
2. **`rete build`.** One build with a Dataset Card: title, description, the
   repo as `source`, `derived_from` (the input paths), keywords, and three
   curated example queries. `--license` is left out unless you pass one, because
   the sources carry different licences.
3. **Checks.** `rete verify` (content hash), then triples per graph from the
   built file, written to `<output>.manifest.json` next to the staged counts.

**The default graph is empty.** All data is in named graphs. Use
`--union-default-graph` (on `rete sparql`, `sparql-url`, …) or `GRAPH ?g { … }`
patterns. Without either, `?s ?p ?o` returns nothing.

## Results (2 Dec 2026)

| Build | Graphs | Triples | File | Time |
|---|---|---:|---:|---:|
| default (NT/TTL): ARGO, AODN crawl, BCO-DMO | 3 | 74,433 | 0.80 MB | ~2 s |
| `--formats nt,ttl,nq,jsonld`: + OBIS, BODC, AODN sample | 5 | 176,563 | 1.34 MB | ~3.5 s |

In the all-formats build, BODC goes from 53,911 staged quads to 38,595 triples
and OBIS loses 120. Collapsing their per-record graphs into one provider graph
merges triples repeated across records (an RDF graph is a set). The Oxigraph
loader's `graph:` override does the same.

**Same answers as Oxigraph.** All ten `SPARQL/scoreboard/*.rq` queries, run with
`--union-default-graph`, returned exactly the rows pyoxigraph returns on the
same staged data:

| Query | rete | pyoxigraph (in memory) |
|---|---:|---:|
| datasets, google_required, variable_measured, strict_depbelowsurf | ~0.02 s | <0.01 s |
| seafloor | 5 s | 0.02 s |
| pressure | 16 s | 0.06 s |
| l1, l2, l3 | ~21 s each | ~0.07 s |

The depth-tier queries (UNION/MINUS sets of anchored `REGEX` filters) are where
rete is slow. They are correct, but a published file queried remotely would pay
for the scans. Fixes to try:
- `--text-index`, though rete says regex still scans
- simpler tier queries for rete
- a precomputed tier flag per dataset

## Known issue in rete

`rete card-audit` marks curated queries 2 and 3 as "empty: reads only the default
graph", although they use `GRAPH ?g`. `rete card-audit --measure` runs them (3
and 25 rows) and itself prints "the run disagrees with the card". Worth
reporting upstream.

## Publishing (not done yet)

From the rete hosting docs:
- Anything under 100 MB can go on GitHub Pages or a raw GitHub URL; check that
  `curl -r 0-1023 <url>` returns 206.
- Then `rete card-url <url>` and
  `rete sparql-url --union-default-graph <url> '…'`.
- The file is immutable, so an update means rebuilding and re-uploading.
  `scripts/rete/output/` is not git-ignored; decide whether built files are
  committed or published elsewhere.
