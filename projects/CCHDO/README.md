# CCHDO NetCDF → JSON-LD Pipelines

Extracts metadata from CCHDO [NetCDF](https://www.unidata.ucar.edu/software/netcdf/) bottle files and transforms it into JSON-LD using [SHACL Advanced Features (SHACL-AF)](https://www.w3.org/TR/shacl-af/) SPARQL rules. Two output formats are supported:

- **schema.org Dataset** — `variableMeasured` as `PropertyValue` nodes with units, CF names, WHP codes, and reference scales
- **MLCommons Croissant 1.1** — `cr:RecordSet` / `cr:Field` structure for ML dataset cataloguing

## Overview

Both pipelines share the same first step:

```
33RR20220430_bottle.nc
        │
        │ nc_metadata.py
        │
        ▼
33RR20220430_bottle.metadata.json
        │
        ├─ nc_to_jsonld.py  +  SHACL_AF/nc_metadata_to_schema.ttl
        │         ▼
        │  33RR20220430_bottle.schema.shacl.jsonld
        │
        └─ nc_to_croissant.py  +  SHACL_AF/nc_metadata_to_croissant.ttl
                  ▼
         33RR20220430_bottle.croissant.jsonld
```

**Step 1 — Extract metadata** (`nc_metadata.py`): reads a `.nc` file and writes a structured JSON file containing the file's global attributes, dimensions, and all variable descriptors (name, shape, dtype, variable-level attributes).

**Step 2 — Transform to JSON-LD** (`nc_to_jsonld.py`): loads the metadata JSON, converts it to an intermediate RDF graph, applies SHACL-AF SPARQL rules to generate schema.org triples, then frames and serializes to JSON-LD.

## Requirements

Python 3.13+ with the project virtual environment:

```bash
uv sync   # from /home/fils/src/Projects/earthcube/doos/
```

Key packages: `netCDF4`, `rdflib`, `pyshacl`, `pyld`.

## Usage

### Step 1 — Extract NetCDF metadata

```bash
.venv/bin/python nc_metadata.py [path/to/file.nc]
```

Defaults to `33RR20220430_bottle.nc` in the current directory. Writes `<stem>.metadata.json`.

**Output structure:**

```json
{
  "source_file": "33RR20220430_bottle.nc",
  "global_attributes": {
    "Conventions": "CF-1.8 CCHDO-1.0",
    "featureType": "profile",
    ...
  },
  "dimensions": {
    "N_PROF": 149,
    "N_LEVELS": 36,
    ...
  },
  "variables": {
    "temperature": {
      "dimensions": ["N_PROF", "N_LEVELS"],
      "shape": [149, 36],
      "dtype": "float64",
      "attributes": { "whp_name": "CTDTMP", "standard_name": "sea_water_temperature", ... }
    },
    ...
  }
}
```

### Step 2 — Transform to schema.org JSON-LD

```bash
.venv/bin/python nc_to_jsonld.py [metadata.json] [--shapes SHAPES_TTL] [--output OUT]
```

| Argument | Default |
|---|---|
| `metadata.json` | `33RR20220430_bottle.metadata.json` |
| `--shapes` | `SHACL_AF/nc_metadata_to_schema.ttl` |
| `--output` | `<stem>.schema.shacl.jsonld` |

**Output structure:**

```json
{
  "@context": { "@vocab": "https://schema.org/" },
  "@id": "urn:cchdo:dataset:33RR20220430_bottle",
  "@type": "Dataset",
  "name": "33RR20220430_bottle.nc",
  "variableMeasured": [
    {
      "@id": "urn:cchdo:var:33RR20220430_bottle:time_pv",
      "@type": "PropertyValue",
      "name": "time",
      "additionalType": "float64"
    },
    ...
  ]
}
```

## SHACL-AF Shapes — schema.org (`SHACL_AF/nc_metadata_to_schema.ttl`)

The shapes file defines two `sh:SPARQLRule` rules that operate on an intermediate RDF graph built from the metadata JSON.

### Intermediate vocabulary

A temporary `cchdo:` namespace (`https://cchdo.ucsd.edu/vocab#`) is used to represent the JSON structure as RDF before the rules fire. These triples are ephemeral — they do not appear in the output.

| Intermediate term | Source JSON field |
|---|---|
| `cchdo:NCDataset` | top-level object |
| `cchdo:sourceFile` | `source_file` |
| `cchdo:hasVariable` | link from dataset to each variable |
| `cchdo:NCVariable` | each entry in `variables` |
| `cchdo:varName` | variable key name |
| `cchdo:varDtype` | `variables[name].dtype` |

### Rule 1 — Dataset shape (`sh:order 1`)

Targets `cchdo:NCDataset`. Generates:

```sparql
CONSTRUCT {
    $this a schema:Dataset .
    $this schema:name ?srcFile .
}
```

### Rule 2 — Variable shape (`sh:order 2`)

Targets `cchdo:NCVariable`. Generates a `schema:PropertyValue` node for each variable and links it to the parent dataset:

```sparql
CONSTRUCT {
    ?pvNode a schema:PropertyValue .
    ?pvNode schema:name ?vname .
    ?pvNode schema:additionalType ?vdtype .
    ?ds schema:variableMeasured ?pvNode .
}
```

`PropertyValue` IRIs are minted deterministically as `{variable_IRI}_pv`.

---

## Step 2b — Transform to MLCommons Croissant / GeoCroissant JSON-LD

```bash
.venv/bin/python nc_to_croissant.py [metadata.json] [--output OUT] [--content-url URL]
.venv/bin/python nc_to_croissant.py [metadata.json] --geo [--geo-crs compound|crs84]
```

| Argument | Default |
|---|---|
| `metadata.json` | `33RR20220430_bottle.metadata.json` |
| `--shapes` | `SHACL_AF/nc_metadata_to_croissant.ttl` |
| `--output` | `<stem>.croissant.jsonld`, or `<stem>.geocroissant.jsonld` with `--geo` |
| `--content-url` | the NetCDF file name, relative to the JSON-LD (its sha256 is computed from the local file) |
| `--geo` | add the GeoCroissant 1.0 depth layer (also applies `SHACL_AF/nc_metadata_to_geocroissant.ttl`) |
| `--geo-crs` | `compound` = CRS84 + EPSG:5714 mean-sea-level height (default); `crs84` = plain CRS84 |

Both outputs pass `mlcroissant validate` (Croissant 1.1), with four "recommended"
warnings: `citeAs`, `datePublished`, `license`, `version`.

- **Identity:** `@id` is the CCHDO landing page plus `#bottle`/`#ctd`
  (`https://cchdo.ucsd.edu/cruise/33RR20220430#bottle`), the same `@id` CCHDO
  publishes, plus `url` and `description`.
- **Context:** the mlcroissant 1.1 standard context, `@vocab` `https://schema.org/`
  and `"@language": "en"`. mlcroissant rejects `http://schema.org/Dataset` and
  crashes without `@language`. Values inside a `PropertyValue` stay untagged
  (type-scoped context), so `"DepBelowSurf"` matches exactly in SPARQL/SHACL.
- **Fields:** `arrayShape` is `"149,36"`, the comma-separated form mlcroissant
  parses; scalars have none. The `FileObject` has `contentUrl`, `sha256` and
  `application/x-netcdf`.

### GeoCroissant depth layer (`--geo`)

Design and decisions: [GEOCROISSANT_APPROACH.md](GEOCROISSANT_APPROACH.md).
Per-cast values come from the metadata `summary` block (`nc_metadata.py
--summary`) or, if absent, straight from the sibling `.nc`. Pressures flagged bad,
not reported or not sampled in `pressure_qc` are ignored.

- `conformsTo`: `http://mlcommons.org/croissant/1.1` and
  `http://mlcommons.org/croissant/geo/1.0`; `geocr:coordinateReferenceSystem`
  `"EPSG:4326"` (horizontal).
- `variableMeasured`:
  - `DepBelowSurf` (P01 `ADEPZZ01`, `m`): depth computed from CTD pressure with
    TEOS-10 `gsw.z_from_p` at each cast's latitude, and labelled as derived
  - `pressure` (P01 `PRESPR01`, `dbar`)
  - `btm_depth` (seafloor; not counted as sampling depth)
- `spatialCoverage/geo` and `geosparql:hasGeometry` point at the **same** two
  geometry nodes:
  - `…/geometry/casts-3d`: `MULTILINESTRING Z`, one vertical segment per cast from
    the shallowest to the deepest valid sample. Z is height relative to mean sea
    level in metres, **negative below the surface**, under
    `<http://www.opengis.net/def/crs-compound?1=…/OGC/1.3/CRS84&2=…/EPSG/0/5714>`.
  - `…/geometry/casts-2d`: `MULTIPOINT` of cast positions (CRS84), for 2D-only engines
- `box` envelopes: two when the casts cross the antimeridian (this cruise:
  133°E → 161°W).

```json
"spatialCoverage": { "@type": "Place", "geo": [
  { "@id": ".../geometry/casts-3d", "@type": ["geosparql:Geometry", "GeoShape"],
    "geosparql:asWKT": { "@type": "geosparql:wktLiteral",
      "@value": "<http://www.opengis.net/def/crs-compound?1=http://www.opengis.net/def/crs/OGC/1.3/CRS84&2=http://www.opengis.net/def/crs/EPSG/0/5714> MULTILINESTRING Z ((140.0502 20.9996 -12.6, 140.0502 20.9996 -13.3), ...)" } },
  { "@type": "GeoShape", "box": "20.9996 133.0289 32.507 180" },
  { "@type": "GeoShape", "box": "20.9996 -180 32.507 -161.2131" } ] }
```

Checks (`pytest tests/test_cchdo_geocroissant.py`):
- JSON-LD round trip loses nothing
- WKT parses with Z ≤ 0 and one segment per cast
- DOOS `SHACL/depth_profile_l3.ttl` gives L3
- both GeoSPARQL query paths return the same geometry
- mlcroissant validates

The strict `SHACL/depth_one.ttl` fails only because it requires `xsd:string`
name/description, and Croissant's `@language` makes them `@en`.

## SHACL-AF Shapes — Croissant (`SHACL_AF/nc_metadata_to_croissant.ttl`)

### Intermediate vocabulary (Croissant-specific predicates)

The Croissant pipeline extends the shared `cchdo:` intermediate vocabulary with three additional predicates pre-computed in Python before the rules fire:

| Intermediate term | Source | Notes |
|---|---|---|
| `cchdo:varSchemaType` | `variables[name].dtype` | Mapped to `sc:Float`, `sc:Integer`, or `sc:Text` IRI |
| `cchdo:varIsArray` | `len(variables[name].shape) > 0` | `xsd:boolean` |
| `cchdo:varArrayShape` | `variables[name].shape` | Comma-separated, e.g. `"149,36"` (arrays only) |

**dtype → `cr:dataType` mapping:**

| NetCDF dtype | Croissant `cr:dataType` |
|---|---|
| `float64`, `float32` | `sc:Float` |
| `int32`, `int8`, `int16` | `sc:Integer` |
| `\|S1`, `\|S2`, `U*` | `sc:Text` |

### Rule 1 — Dataset shape (`sh:order 1`)

Targets `cchdo:NCDataset`. Generates the dataset wrapper, a `cr:FileObject` node linked via `sc:distribution`, and a `cr:RecordSet` node linked via `cr:recordSet`.

### Rule 2 — Variable shape (`sh:order 2`)

Targets `cchdo:NCVariable`. For each variable generates a `cr:Field` and a two-node extraction chain:

```sparql
CONSTRUCT {
    ?fieldNode a cr:Field .
    ?fieldNode cr:dataType ?dataTypeIRI .
    ?fieldNode cr:isArray ?isArr .
    ?fieldNode cr:arrayShape ?arrShape .
    ?fieldNode cr:source ?sourceNode .
    ?sourceNode cr:fileObject ?foNode .
    ?sourceNode cr:extract ?extractNode .
    ?extractNode cr:column ?colName .
    ?rsNode cr:field ?fieldNode .
}
```

`source`, `extract`, and `field` IRIs are minted deterministically as `{variable_IRI}_source`, `_extract`, and `_field`. The `cr:column` value is `whp_name` when present, otherwise the variable key name.

## File Reference

```
CCHDO/
├── nc_metadata.py                           # Step 1: .nc → metadata JSON (--summary: per-cast values)
├── nc_to_jsonld.py                          # Step 2a: metadata JSON → schema.org JSON-LD
├── nc_to_croissant.py                       # Step 2b: metadata JSON → Croissant / GeoCroissant (--geo)
├── GEOCROISSANT_APPROACH.md                 # GeoCroissant depth design and decisions
├── SHACL_AF/
│   ├── nc_metadata_to_schema.ttl            # SHACL-AF shapes for schema.org output
│   ├── nc_metadata_to_croissant.ttl         # SHACL-AF shapes for Croissant output
│   └── nc_metadata_to_geocroissant.ttl      # GeoCroissant depth layer (WKT, depth ranges)
├── 33RR20220430_bottle.nc                   # Sample NetCDF file
├── 33RR20220430_bottle.metadata.json        # Extracted metadata (Step 1 output)
├── 33RR20220430_bottle.schema.shacl.jsonld  # schema.org JSON-LD (Step 2a output)
├── 33RR20220430_bottle.croissant.jsonld     # Croissant JSON-LD (Step 2b output)
└── 33RR20220430_bottle.geocroissant.jsonld  # GeoCroissant JSON-LD (Step 2b --geo output)
```
