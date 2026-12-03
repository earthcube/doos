# DOOS pipeline wrapper

Python CLI that runs the **existing** per-provider graph generators as
sub-tasks. It does not reimplement ingest, mapping, or RDF serialization, and
it does not edit anything under `projects/`.

```
existing project CLI (unchanged)
        │  writes its usual .jsonld / .nt / .nq
        ▼
wrapper records run.json
wrapper writes report.jsonld   ← metrics for dashboards / PDF later
optional SHACL on those published files
optional loadToOxigraph
```

Copy-paste command recipes (full index, per-provider, load): [`QUICKSTART.md`](QUICKSTART.md).

## Setup

Same as the rest of the monorepo (`PYTHONPATH=src`, like the Discovery MCP):

```bash
export PYTHONPATH=src
python -m doos_pipeline --help
```

Or: `PYTHONPATH=src uv run python -m doos_pipeline --help`

Dependencies come from the root `pyproject.toml` (`uv sync`): the wrapper itself
needs PyYAML, rdflib and pyshacl; `load` needs pyoxigraph, requests and tqdm;
the AODN step needs pandas, lxml and saxonche. Providers with their own
manifests (ARGO, OBIS, the BCO-DMO skill) may need those installed too; see
`AGENTS.md`.

## Commands

```bash
# Registry: status, default steps, whether published output exists
python -m doos_pipeline list
python -m doos_pipeline list --json

# Run a provider's existing CLI (wrapper default_args if you pass nothing)
python -m doos_pipeline run --provider aodn
python -m doos_pipeline run --provider aodn -- --uuid 528f280c-b151-45c4-9526-e0746510a617
python -m doos_pipeline run --provider bodc --step harvest -- --limit 50
python -m doos_pipeline run --provider cchdo --step croissant
python -m doos_pipeline run --provider argo --dry-run
python -m doos_pipeline run --provider bcodmo -- --search depth --limit 5

# Local sample defaults only (AODN XML, CCHDO sample NetCDF, CIOOS example)
python -m doos_pipeline run --all

# Also ARGO / OBIS / BODC / BCO-DMO (catalog-scale or network)
python -m doos_pipeline run --all --include-heavy

# SHACL against files the project already wrote (does not rewrite them)
python -m doos_pipeline validate --provider aodn
python -m doos_pipeline validate --provider bodc --limit 0 --output /tmp/bodc_shacl.json

# JSON-LD metrics report (also written automatically after `run`)
python -m doos_pipeline report --provider cchdo
python -m doos_pipeline report --provider argo --max-files 50 --output /tmp/argo.report.jsonld
python -m doos_pipeline report --all

# Existing Oxigraph loader
python -m doos_pipeline load -- --wait
python -m doos_pipeline load -- --wait --alias
```

Args after `--` **replace** that step's `default_args` in `config.yaml` and are
forwarded unchanged to the project script. With `--all`, extra args are
rejected (providers do not share a CLI).

`--all` without `--include-heavy` skips catalog-scale jobs so a full BODC
sitemap harvest or ARGO parquet dump is never started by accident.

Each `run` writes `runs/doos_pipeline/<utc>/run.json` and, unless `--no-report`
or `--dry-run`, a sibling **`report.jsonld`**. That JSON-LD file is the
stable metrics contract for a later dashboard or PDF renderer. This package
does not generate PDF or HTML.

- **Unique run directories.** `<utc>` has one-second resolution. If that
  directory already exists (two invocations in the same second), the wrapper
  uses `<utc>-2`, `<utc>-3`, … so one run never overwrites another's
  `run.json` / `report.jsonld`. `run --all` / `report --all` put each provider
  in a `<provider>/` subdirectory plus a roll-up `report.jsonld` at the top.
- **No report after a failed run.** If any step exits non-zero, `run` records
  the exit code in `run.json` but skips `report.jsonld` for that provider: the
  files on disk predate the failed run, so their metrics would be misleading.
  Use `report --provider NAME` to measure them anyway.

`run.json` is wrapper metadata only; provider output paths are unchanged.

## SHACL validation results

`validate` checks published files against a shapes file (default
`SHACL/depth_one.ttl`, `--limit 25` files/graphs; `--limit 0` = all). N-Quads
are checked per named graph. Each file or graph lands in one bucket:

| Bucket | Meaning |
|---|---|
| `passed` | Shapes targeted at least one node and the graph conforms |
| `failed` | SHACL violations, or the file could not be validated |
| `no_targets` | No instance of the shapes' `sh:targetClass` (e.g. no `schema:Dataset`), so nothing was checked. If the graph uses `http://schema.org/` while the shapes target `https://schema.org/`, the message says so |
| `skipped` | Output marked `shacl: false` in `config.yaml`; not read |

Per-provider status line, e.g.
`[aodn] PASS  passed=2 failed=0 no_targets=1 missing=0`:

| Status | When | Exit code |
|---|---|---|
| `FAIL` | Any `failed`, or a configured output is missing | 1 |
| `PASS` | At least one `passed`, none `failed` | 0 |
| `SKIP` | Nothing was actually validated (only `skipped` / `no_targets`, or no RDF files) | 0 |

`no_targets` never counts as a pass. The `--json` / `--output` report carries
the same fields (`passed`, `failed`, `no_targets`, `status`, `results[]` with
`conforms: true | false | null` and a `message`); top-level `conforms` is
`null` for `SKIP`.

## JSON-LD report

`report.jsonld` is self-contained JSON-LD (`@context` inlined) so a web UI can
read it as ordinary JSON. Typical paths:

| JSON path | Meaning |
|---|---|
| `provider` | Registry name (`argo`, `aodn`, …) |
| `metrics.recordCount` | Distinct `schema:Dataset` subjects |
| `metrics.tripleCount` | RDF statements parsed |
| `metrics.fileCount` / `byteCount` | Published RDF files scanned |
| `metrics.namedGraphCount` | Named graphs (N-Quads) |
| `metrics.typeHistogram.bucket` | Counts by `rdf:type` (`curie`, `count`) |
| `metrics.predicateHistogram.bucket` | Top predicates (rest in `otherCount`) |
| `metrics.namespaceHistogram.bucket` | Counts by namespace |
| `metrics.depth.variableNameHistogram` | All `variableMeasured` names |
| `metrics.depth.depthNameHistogram` | Depth-like names only |
| `metrics.depth.depthWithRangeCount` | Depth properties that have min and max |
| `metrics.completeness.*Ratio` | Share of datasets with name / description / url / `DepBelowSurf` / any depth / depth range |
| `parseError` | Files that failed to parse |
| `wasGeneratedBy` | PROV activity (commands, times, exit code) |
| `distribution` | Published output paths |

`@type` is `PipelineReport` + `prov:Entity` + `schema:Dataset`. Vocabulary base:
`https://w3id.org/doos/pipeline#`. Completeness flags follow the OIH depth
profile (`DepBelowSurf`) and Google Dataset Search (name, description, url)
without running SHACL — use `validate` for the shape report.

`--all` also writes a `PipelineReportSet` roll-up with `hasPart` summaries.

PDF rendering is a separate program: [`scripts/reportPdf/`](../../scripts/reportPdf/).
Web dashboards should likewise consume this file and do not belong in `doos_pipeline`.

## Registry

`config.yaml` maps a provider name to:

| Field | Meaning |
|---|---|
| `cwd` / `script` | Existing entry point, same as running the script by hand |
| `default_args` | Used when the user does not pass `-- …` |
| `default_steps` | Subset of `steps` to run (e.g. BODC inventory, not harvest) |
| `outputs` | Published paths `list` / `report` / `validate` read. `load` does **not** use these: it reads `scripts/loadToOxigraph/oxigraph_load.yaml` |
| `run_on_all` | Included in `run --all` |

ERDDAP is listed but `runnable: false` (notes only).

## What this package does not do

- Change how any project generates graphs
- Canonicalize `variableMeasured` names (use `load -- --alias` for that)
- Replace BODC's own SHACL export filter
- Deduplicate RDF export libraries inside the projects
- Render PDF, HTML, or a dashboard (consume `report.jsonld` elsewhere)
