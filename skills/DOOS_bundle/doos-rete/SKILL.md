---
name: doos-rete
description: >
  Query the DOOS deep-ocean metadata graph published as a single .rete file
  (locally or over HTTP from GitHub) with the rete CLI. Use when the user asks
  what is in the DOOS graph, how many datasets each provider has, which datasets
  report sampling depth (DepBelowSurf) and its range, wants to look up or search
  a dataset, or wants to run SPARQL against doos.rete or another .rete URL.
  Triggers: rete, .rete file, doos.rete, query the DOOS file, rete sparql,
  datasets per provider, depth range. Not for: live SPARQL endpoints such as
  Oxigraph or QLever (use doos-sparql), building the file (scripts/rete/build_rete.py),
  SHACL validation.
license: Apache-2.0
metadata:
  project: DOOS
  version: "0.1"
  author: DOOS / GoFAIR US
---

# Query the DOOS `.rete` graph

`doos.rete` is the DOOS schema.org graph packed into one file by
`scripts/rete/build_rete.py`. rete answers SPARQL over **HTTP range requests**,
so the copy on GitHub is queried in place; only the parts a query touches are
fetched.

**Tool:** `scripts/query_rete.py` in this skill (the same file as
`scripts/rete/query_rete.py` in the DOOS repo). It wraps the `rete` CLI.

- Default target: `https://raw.githubusercontent.com/earthcube/doos/main/scripts/rete/output/doos.rete`
- `--local`: the repo build, `scripts/rete/output/doos.rete`
- `--target <url-or-path>`: any other `.rete`

Needs the `rete` CLI on PATH (`cargo install rete-cli --locked`). Python
standard library only.

## Workflow

1. **Start with the card.** It is cheap (two small range reads) and gives
   counts, named graphs, top predicates and classes, and example queries:

   ```bash
   python scripts/query_rete.py card
   ```

2. **Use a named query when one fits** (`--list` shows them):

   | Name | Answers | Extra flags |
   |---|---|---|
   | `graphs` | triples per provider graph | |
   | `datasets` | `schema:Dataset` count per provider | |
   | `depth` | datasets with a `DepBelowSurf` variable, and its min/max/unit | `--limit` |
   | `variables` | most common `variableMeasured` names | `--limit` |
   | `search` | datasets whose name contains a text | `--text "…"` |
   | `dataset` | every statement about one dataset | `--iri <IRI>` |

   ```bash
   python scripts/query_rete.py datasets
   python scripts/query_rete.py depth --limit 10
   python scripts/query_rete.py search --text "squid"
   python scripts/query_rete.py dataset --iri https://www.bco-dmo.org/dataset/471977
   ```

3. **Otherwise write SPARQL** and run it with `--sparql '…'` (or
   `--query-file`); add `--show-query` to echo it and `--json` for raw
   results. Follow the data model below.

## Data model (what to know before writing SPARQL)

- **Named graphs only.** Each provider is a graph `urn:doos:<provider>`
  (`argo`, `aodn`, `bcodmo`, and with an all-formats build `obis`, `bodc`). The
  default graph is empty. The tool passes `--union-default-graph`, so plain
  patterns see every graph. Use `GRAPH ?graph { … }` when you need the provider.
- **Vocabulary:** schema.org with **https**, `PREFIX schema: <https://schema.org/>`.
  Records are `schema:Dataset` with `schema:name`, `schema:description`,
  `schema:url` and `schema:variableMeasured` → `schema:PropertyValue`
  (`schema:name`, `schema:propertyID`, `schema:minValue`, `schema:maxValue`,
  `schema:unitText`). Variable nodes are blank nodes, shown as `_:…`.
- **Depth:** `DepBelowSurf` is the OIH name for sampling depth below the sea
  surface. Providers also use raw names such as `depth`, `depth_m` or `DEPTH`. The
  full classification (sampling depth vs seafloor depth vs pressure) is in the
  repo's `SHACL/depth_vocab.yaml`. Seafloor depth and pressure are **not**
  sampling depth.
- **Numbers** are typed literals. Compare with `FILTER(?max >= 1000)`, not
  string matching.

Example: datasets that sample deeper than 1000 m, per provider:

```bash
python scripts/query_rete.py --sparql 'PREFIX schema: <https://schema.org/>
SELECT ?graph (COUNT(DISTINCT ?d) AS ?n) WHERE { GRAPH ?graph {
  ?d schema:variableMeasured ?v . ?v schema:name "DepBelowSurf" ; schema:maxValue ?max .
  FILTER(?max > 1000) } } GROUP BY ?graph'
```

## Performance

- **Exact matches are fast.** Exact names (`schema:name "DepBelowSurf"`), counts
  and `GRAPH` scans return in well under a second, even remotely.
- **Text scans are slow.** `REGEX`, and `CONTAINS` / `LCASE` over many literals,
  scan everything: the repo's depth-tier queries take 5–20 s on this file. Prefer
  exact terms, add `LIMIT`, and tell the user when a query will be slow.
- **Preview cost:** `rete cost <file> '<query>'` estimates bytes and requests
  before running.

## Answering

- Report counts per provider graph and name the graph (`urn:doos:aodn` = AODN).
- Say which file was queried (GitHub URL or local) and that values come from
  provider metadata, not from the data files.
- Note when a range has no unit (`unit` empty): the provider gave none.

## Troubleshooting

| Symptom | Cause |
|---|---|
| `404` / cannot open URL | The file is not on that branch/path (push `scripts/rete/output/doos.rete`), or the URL is wrong |
| Every count is 0 | `--no-union` was used, or a pattern is outside `GRAPH` without union |
| `rete CLI not found` | Install with `cargo install rete-cli --locked`, or pass `--rete <path>` |
| Host returns 200, not 206 | It ignores Range requests; use GitHub raw/Pages, R2/S3 with CORS, or Zenodo |

## Alternatives

- **MCP:** rete also ships an MCP server (`docker run ghcr.io/caviri/rete-server`,
  a `rete.mcpb` bundle for Claude Desktop, or a hosted server for public data;
  see <https://caviri.github.io/rete/docs/agents.html>). Use it for agents that
  only take MCP tools; this skill is enough where a shell and the CLI exist.
- **Python:** the `rete-graph` package (`rete_graph.open(url).query(...)`) does
  the same without the CLI.
