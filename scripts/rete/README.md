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

## Querying: script and agent skill

`query_rete.py` wraps `rete sparql` (local path) and `rete sparql-url` (URL) with
named queries and table output. Standard library only, plus the rete CLI. The
default target is the copy on GitHub,
`https://raw.githubusercontent.com/earthcube/doos/main/scripts/rete/output/doos.rete`,
queried in place over HTTP range requests. `--local` uses the repo build.

```bash
python scripts/rete/query_rete.py --list                 # named queries
python scripts/rete/query_rete.py card                   # Dataset Card (two range reads)
python scripts/rete/query_rete.py datasets               # datasets per provider graph
python scripts/rete/query_rete.py depth --limit 10       # DepBelowSurf min/max/unit
python scripts/rete/query_rete.py search --text squid
python scripts/rete/query_rete.py dataset --iri https://www.bco-dmo.org/dataset/471977
python scripts/rete/query_rete.py --sparql 'SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }'
python scripts/rete/query_rete.py datasets --local --json
```

For agents: the skill `skills/DOOS_bundle/doos-rete/` (`SKILL.md`) points at
this script (`scripts/query_rete.py` there is a symlink to it). It covers the
workflow (card, then named queries, then SPARQL), the data model and the speed
caveats. To use it in Claude Code, link it into a skills folder:

```bash
mkdir -p .claude/skills && ln -s ../../skills/DOOS_bundle/doos-rete .claude/skills/doos-rete
```

### Demo with Pi

[Pi](https://github.com/badlogic/pi-mono) (the `pi` coding agent, 1.7.0 tested)
implements the Agent Skills spec, so it loads `skills/DOOS_bundle/doos-rete/`
as is. The agent reads `SKILL.md`, runs `scripts/query_rete.py` with its bash
tool, and answers from the results.

**You need:**
- The `rete` CLI on PATH (`cargo install rete-cli --locked`) and `python3`.
- Pi with a model provider configured (`pi`, then `/login`, or an API key; see
  Pi's `docs/providers.md`). Any model that can use tools works.
- A clone of this repo with `skills/DOOS_bundle/doos-rete/` in it. The skill
  only reads the file from GitHub, so no virtualenv is needed.

**One-shot runs** (`-p` prints the answer and exits). Run them from the repo
root; `--skill` loads the skill for this run only:

```bash
pi --skill skills/DOOS_bundle/doos-rete -p \
  "Using the doos-rete skill, how many datasets does each provider have in the DOOS rete file on GitHub?"

pi --skill skills/DOOS_bundle/doos-rete -p \
  "Which datasets in the DOOS rete file on GitHub sample deeper than 1000 m? Give counts per provider and list them."
```

**Interactive run.** This is better for a live demo, because the audience sees
each `query_rete.py` call and its output:

```bash
pi --skill skills/DOOS_bundle/doos-rete
```

Then type `/skill:doos-rete` followed by the question. That forces the skill
to load; otherwise the model picks it from its description.

Example questions:
- *What is in the DOOS rete file on GitHub?* → card: 3 graphs, 74,433 triples
- *How many datasets does each provider have?*
- *Which datasets sample deeper than 1000 m?*
- *Find datasets about squid and show everything about one of them.*
- *What are the most common variableMeasured names?*

**Expected answers** (2 Dec 2026 build, both checked with Pi using the default
model in `~/.pi/agent/settings.json`):

| Question | Answer |
|---|---|
| Datasets per provider | `urn:doos:argo` 2,458, `urn:doos:aodn` 200, `urn:doos:bcodmo` 76 (2,734 in all) |
| Deeper than 1000 m | 4, all AODN: EAC3 deep-water mooring (max 4393) and three IMOS bioacoustics cruises (max 1195); no `unitText` |

**Tips:**
- **Say "on GitHub" in the prompt.** Run inside the repo, the model may pick
  the local build (`--local`) on its own. Both files are the same build, but the
  point of the demo is the remote query.
- **Make the skill permanent** instead of passing `--skill` each time. Link
  it into Pi's user skills folder:

  ```bash
  ln -s "$PWD/skills/DOOS_bundle/doos-rete" ~/.pi/agent/skills/doos-rete
  ```

  Pi also discovers project `.pi/skills/` and `.agents/skills/`, but those
  ask for project trust (`--approve`) the first time.
- **The script alone gives the same answers without an agent:**
  `python scripts/rete/query_rete.py datasets`.
- **Speed.** Exact-match questions return in about a second. Questions that make
  the model write `REGEX` or `CONTAINS` filters take longer (see the speed
  notes above), and `search` is one of these.

Remote querying was tested against a local server that answers Range requests
(206), the way GitHub raw does. Remember that the file must be committed and
pushed before the default GitHub URL works.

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
  `rete sparql-url --union-default-graph <url> '…'`, or
  `python scripts/rete/query_rete.py card --target <url>`.
- The file is immutable, so an update means rebuilding and re-uploading.
  `scripts/rete/output/` is not git-ignored; decide whether built files are
  committed or published elsewhere.
