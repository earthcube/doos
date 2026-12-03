#!/usr/bin/env python3
"""Transform NetCDF metadata JSON → MLCommons Croissant (or GeoCroissant) JSON-LD via SHACL-AF.

Usage:
    python nc_to_croissant.py [metadata.json] [--shapes SHAPES_TTL] [--output OUT]
    python nc_to_croissant.py [metadata.json] --geo [--geo-crs compound|crs84]

``--geo`` adds a GeoCroissant 1.0 layer (see GEOCROISSANT_APPROACH.md):

- sampling depth computed from CTD pressure with TEOS-10 (``gsw.z_from_p``,
  each cast's latitude), as a ``DepBelowSurf`` ``variableMeasured`` range, next
  to the pressure and seafloor-depth ranges
- a ``MULTILINESTRING Z`` GeoSPARQL geometry, one vertical segment per cast from
  the shallowest to the deepest valid sample. Z is height relative to mean sea
  level in metres (negative below the surface) under the compound CRS
  CRS84 + EPSG:5714 (``--geo-crs compound``, default) or under plain CRS84
- a 2D ``MULTIPOINT`` of cast positions and antimeridian-safe ``box`` shapes

The geometry node is reachable both from ``spatialCoverage/geo`` (ODIS depth
pattern) and from ``geosparql:hasGeometry`` (GeoCroissant use case 4).
Per-cast values come from the metadata JSON's ``summary`` block
(``nc_metadata.py --summary``) or, if absent, are read from the NetCDF file
next to it.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

from pyld import jsonld
from pyshacl import shacl_rules
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, XSD

CCHDO = Namespace("https://cchdo.ucsd.edu/vocab#")
SCHEMA = Namespace("https://schema.org/")  # mlcroissant 1.1 context uses https
CR = Namespace("http://mlcommons.org/croissant/")
DCT = Namespace("http://purl.org/dc/terms/")
GEOCR = Namespace("http://mlcommons.org/croissant/geo/")
GEO = Namespace("http://www.opengis.net/ont/geosparql#")

SCRIPT_DIR = Path(__file__).parent
DEFAULT_SHAPES = SCRIPT_DIR / "SHACL_AF" / "nc_metadata_to_croissant.ttl"
GEO_SHAPES = SCRIPT_DIR / "SHACL_AF" / "nc_metadata_to_geocroissant.ttl"
CCHDO_CRUISE = "https://cchdo.ucsd.edu/cruise/"

CRS84 = "http://www.opengis.net/def/crs/OGC/1.3/CRS84"
CRS_3D = {
    # CRS84 + EPSG:5714 (MSL height, up, metres): resolves at the OGC definitions server
    "compound": "http://www.opengis.net/def/crs-compound?1="
    f"{CRS84}&2=http://www.opengis.net/def/crs/EPSG/0/5714",
    # Z formally undefined under 2D CRS84; meaning carried by the geometry description
    "crs84": CRS84,
}

INCLUDE_NS = {str(SCHEMA), str(CR), str(DCT)}
GEO_NS = {str(GEOCR), str(GEO)}

# mlcroissant 1.1 standard context (mlcroissant._src.core.rdf.make_context), minus
# the 1.1 language containers on name/description, plus the GeoCroissant and
# GeoSPARQL prefixes. "@language": "en" is required by mlcroissant; values inside
# a PropertyValue keep no language tag via a type-scoped context, so depth
# names such as "DepBelowSurf" stay plain literals.
CROISSANT_CONTEXT = {
    "@language": "en",
    "@vocab": "https://schema.org/",
    "arrayShape": "cr:arrayShape",
    "citeAs": "cr:citeAs",
    "column": "cr:column",
    "conformsTo": "dct:conformsTo",
    "containedIn": "cr:containedIn",
    "cr": "http://mlcommons.org/croissant/",
    "rai": "http://mlcommons.org/croissant/RAI/",
    "data": {"@id": "cr:data", "@type": "@json"},
    "dataType": {"@id": "cr:dataType", "@type": "@vocab"},
    "dct": "http://purl.org/dc/terms/",
    "equivalentProperty": "cr:equivalentProperty",
    "examples": {"@id": "cr:examples", "@type": "@json"},
    "extract": "cr:extract",
    "field": "cr:field",
    "fileProperty": "cr:fileProperty",
    "fileObject": "cr:fileObject",
    "fileSet": "cr:fileSet",
    "format": "cr:format",
    "includes": "cr:includes",
    "isArray": "cr:isArray",
    "isLiveDataset": "cr:isLiveDataset",
    "jsonPath": "cr:jsonPath",
    "key": "cr:key",
    "md5": "cr:md5",
    "parentField": "cr:parentField",
    "path": "cr:path",
    "recordSet": "cr:recordSet",
    "references": "cr:references",
    "regex": "cr:regex",
    "repeated": "cr:repeated",
    "replace": "cr:replace",
    "samplingRate": "cr:samplingRate",
    "sc": "https://schema.org/",
    "separator": "cr:separator",
    "source": "cr:source",
    "subField": "cr:subField",
    "transform": "cr:transform",
}
GEO_CONTEXT = {
    "geocr": "http://mlcommons.org/croissant/geo/",
    "geosparql": "http://www.opengis.net/ont/geosparql#",
    "PropertyValue": {"@id": "PropertyValue", "@context": {"@language": None}},
}

# Map NetCDF dtype prefixes to schema.org dataType IRIs
_DTYPE_MAP = [
    ("float", SCHEMA.Float),
    ("int", SCHEMA.Integer),
    ("|S", SCHEMA.Text),
    ("U", SCHEMA.Text),
    ("S", SCHEMA.Text),
]

_KIND_DESCRIPTION = {
    "bottle": "Bottle (discrete sample) data from the hydrographic cruise {expo}",
    "ctd": "CTD data from the hydrographic cruise {expo}",
}


def _dtype_to_iri(dtype: str) -> URIRef:
    for prefix, iri in _DTYPE_MAP:
        if dtype.startswith(prefix):
            return iri
    return SCHEMA.Text


def dataset_identity(source_file: str) -> dict:
    """CCHDO landing-page identity for a file named ``<expocode>_<kind>.nc``.

    Matches the ``@id`` CCHDO publishes on its cruise pages (e.g.
    ``https://cchdo.ucsd.edu/cruise/33RR20220430#bottle``).
    """
    stem = Path(source_file).stem
    expo, _, kind = stem.partition("_")
    kind = kind.lower() or "data"
    landing = f"{CCHDO_CRUISE}{expo}"
    description = _KIND_DESCRIPTION.get(kind, "{kind} data from the hydrographic cruise {expo}")
    return {
        "expocode": expo,
        "kind": kind,
        "id": f"{landing}#{kind}",
        "url": landing,
        "description": description.format(expo=expo, kind=kind),
    }


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_intermediate_graph(
    meta: dict, content_url: str | None = None, sha256: str | None = None
) -> tuple[Graph, URIRef]:
    g = Graph()
    g.bind("cchdo", CCHDO)

    slug = re.sub(r"[^a-zA-Z0-9_\-]", "_", meta["source_file"].replace(".nc", ""))
    ident = dataset_identity(meta["source_file"])
    ds_uri = URIRef(ident["id"])

    g.add((ds_uri, RDF.type, CCHDO.NCDataset))
    g.add((ds_uri, CCHDO.sourceFile, Literal(meta["source_file"])))
    g.add((ds_uri, CCHDO.landingPage, Literal(ident["url"])))  # mlcroissant wants a string url
    g.add((ds_uri, CCHDO.datasetDescription, Literal(ident["description"])))
    g.add((ds_uri, CCHDO.contentUrl, Literal(content_url or meta["source_file"])))
    if sha256:
        g.add((ds_uri, CCHDO.sha256, Literal(sha256)))

    for var_name, var_info in meta["variables"].items():
        safe = re.sub(r"[^a-zA-Z0-9_\-]", "_", var_name)
        var_uri = URIRef(f"urn:cchdo:var:{slug}:{safe}")
        attrs = var_info.get("attributes", {})
        shape = var_info["shape"]

        g.add((ds_uri, CCHDO.hasVariable, var_uri))
        g.add((var_uri, RDF.type, CCHDO.NCVariable))
        g.add((var_uri, CCHDO.varName, Literal(var_name)))
        g.add((var_uri, CCHDO.varSchemaType, _dtype_to_iri(var_info["dtype"])))
        g.add((var_uri, CCHDO.varIsArray, Literal(len(shape) > 0, datatype=XSD.boolean)))
        if shape:
            # mlcroissant parses arrayShape as comma-separated integers, no brackets
            g.add((var_uri, CCHDO.varArrayShape, Literal(",".join(str(d) for d in shape))))

        if std := attrs.get("standard_name"):
            g.add((var_uri, CCHDO.varStdName, Literal(std)))
        if whp := attrs.get("whp_name"):
            g.add((var_uri, CCHDO.varWhpName, Literal(whp)))

    return g, ds_uri


# ── GeoCroissant layer ─────────────────────────────────────────────────────────


def cast_depths(casts: list[dict]) -> list[dict]:
    """Add depth_min / depth_max (m, positive down) to each cast via TEOS-10."""
    import gsw

    out = []
    for cast in casts:
        lat = cast["latitude"]
        zs = gsw.z_from_p([cast["pressure_min"], cast["pressure_max"]], lat)
        out.append({**cast, "depth_min": round(-float(zs[0]), 1), "depth_max": round(-float(zs[1]), 1)})
    return out


def horizontal_boxes(casts: list[dict]) -> list[tuple[float, float, float, float]]:
    """schema.org ``box`` envelopes (south, west, north, east) for the cast positions.

    ``box`` cannot wrap the antimeridian. When the positions are tighter in
    0–360° longitude than in −180–180°, and that span crosses 180°, return two
    boxes split at ±180°.
    """
    lats = [c["latitude"] for c in casts]
    lons = [c["longitude"] for c in casts]
    south, north = min(lats), max(lats)
    lons360 = [lon % 360 for lon in lons]
    west360, east360 = min(lons360), max(lons360)
    if (east360 - west360) < (max(lons) - min(lons)) and west360 < 180 < east360:
        return [(south, west360, north, 180.0), (south, -180.0, north, east360 - 360)]
    return [(south, min(lons), north, max(lons))]


def _fmt(value: float, places: int) -> str:
    text = f"{value:.{places}f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def add_geo_triples(g: Graph, ds_uri: URIRef, summary: dict, crs: str) -> dict:
    """Intermediate cchdo: triples the GeoCroissant rules turn into geometry.

    Returns dataset-level numbers for logging and tests.
    """
    casts = cast_depths(summary["casts"])
    if not casts:
        raise ValueError("no casts with valid pressure; cannot build depth geometry")

    depth_min = min(c["depth_min"] for c in casts)
    depth_max = max(c["depth_max"] for c in casts)
    g.add((ds_uri, CCHDO.crs3d, Literal(CRS_3D[crs])))
    g.add((ds_uri, CCHDO.crs2d, Literal(CRS84)))
    g.add((ds_uri, CCHDO.depthMin, Literal(depth_min, datatype=XSD.double)))
    g.add((ds_uri, CCHDO.depthMax, Literal(depth_max, datatype=XSD.double)))
    g.add((ds_uri, CCHDO.pressureMin, Literal(summary["pressure_min"], datatype=XSD.double)))
    g.add((ds_uri, CCHDO.pressureMax, Literal(summary["pressure_max"], datatype=XSD.double)))
    if "btm_depth_min" in summary:
        g.add((ds_uri, CCHDO.btmMin, Literal(summary["btm_depth_min"], datatype=XSD.double)))
        g.add((ds_uri, CCHDO.btmMax, Literal(summary["btm_depth_max"], datatype=XSD.double)))

    for i, cast in enumerate(casts):
        node = BNode()
        lon, lat = _fmt(cast["longitude"], 4), _fmt(cast["latitude"], 4)
        z_top, z_bottom = _fmt(-cast["depth_min"], 1), _fmt(-cast["depth_max"], 1)
        g.add((ds_uri, CCHDO.hasCast, node))
        g.add((node, CCHDO.castIndex, Literal(i)))
        g.add((node, CCHDO.castSegment, Literal(f"({lon} {lat} {z_top}, {lon} {lat} {z_bottom})")))
        g.add((node, CCHDO.castPoint, Literal(f"({lon} {lat})")))

    for i, (south, west, north, east) in enumerate(horizontal_boxes(casts)):
        node = BNode()
        box = " ".join(_fmt(v, 4) for v in (south, west, north, east))
        g.add((ds_uri, CCHDO.hasBox, node))
        g.add((node, CCHDO.boxIndex, Literal(i)))
        g.add((node, CCHDO.boxValue, Literal(box)))

    return {"casts": len(casts), "depth_min": depth_min, "depth_max": depth_max}


def load_summary(meta: dict, meta_path: Path) -> dict:
    """The metadata ``summary`` block, or one read from the sibling NetCDF file."""
    if "summary" in meta:
        return meta["summary"]
    nc_path = meta_path.with_name(meta["source_file"])
    if not nc_path.is_file():
        raise FileNotFoundError(
            f"{meta_path.name} has no summary and {nc_path} is missing; "
            "run nc_metadata.py --summary first"
        )
    from nc_metadata import extract_summary

    return extract_summary(nc_path)


# ── rules, extraction, JSON-LD ─────────────────────────────────────────────────


def apply_shacl_rules(data_graph: Graph, shapes_paths: list[Path]) -> Graph:
    shapes = Graph()
    for path in shapes_paths:
        shapes.parse(path, format="turtle")
    return shacl_rules(data_graph, shacl_graph=shapes)


def extract_croissant_graph(full_graph: Graph, geo: bool = False) -> Graph:
    namespaces = INCLUDE_NS | (GEO_NS if geo else set())
    out = Graph()
    out.bind("sc", SCHEMA)
    out.bind("cr", CR)
    out.bind("dct", DCT)
    for s, p, o in full_graph:
        p_str = str(p)
        if any(p_str.startswith(ns) for ns in namespaces) or p == RDF.type and any(str(o).startswith(ns) for ns in namespaces):
            out.add((s, p, o))
    return out


def tag_language(graph: Graph) -> Graph:
    """Tag plain string literals ``@en`` (Croissant default language).

    Values of ``schema:PropertyValue`` nodes stay untagged, so names such as
    "DepBelowSurf" and units match exactly in SPARQL / SHACL.
    """
    keep_plain = set(graph.subjects(RDF.type, SCHEMA.PropertyValue))
    out = Graph()
    for prefix, ns in graph.namespaces():
        out.bind(prefix, ns)
    for s, p, o in graph:
        if (
            isinstance(o, Literal)
            and o.language is None
            and o.datatype in (None, XSD.string)
            and s not in keep_plain
        ):
            o = Literal(str(o), lang="en")
        out.add((s, p, o))
    return out


def to_jsonld(croissant_graph: Graph, geo: bool = False) -> dict:
    # pyld from_rdf with native types: xsd:double / integer / boolean → JSON values
    nquads = croissant_graph.serialize(format="nt")  # N-Triples is valid N-Quads
    raw = jsonld.from_rdf(nquads, {"format": "application/n-quads", "useNativeTypes": True})
    context = {**CROISSANT_CONTEXT, **(GEO_CONTEXT if geo else {})}
    frame = {
        "@context": context,
        "@type": "Dataset",
        "distribution": {"@type": "cr:FileObject"},
        "recordSet": {
            "@type": "cr:RecordSet",
            "field": {
                "@type": "cr:Field",
                "source": {
                    "fileObject": {"@embed": "@never"},
                    "extract": {},
                },
            },
        },
    }
    if geo:
        frame["geosparql:hasGeometry"] = {"@embed": "@never"}
    framed = jsonld.frame(raw, frame, {"omitGraph": True})
    return _order_keys(framed)


_KEY_ORDER = ["@context", "@id", "@type", "name", "description", "url", "conformsTo"]


def _order_keys(doc: dict) -> dict:
    head = {k: doc[k] for k in _KEY_ORDER if k in doc}
    return {**head, **{k: v for k, v in doc.items() if k not in head}}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("metadata", nargs="?", default="33RR20220430_bottle.metadata.json",
                        help="Path to metadata JSON file")
    parser.add_argument("--shapes", default=str(DEFAULT_SHAPES),
                        help="Path to the Croissant SHACL-AF shapes Turtle file")
    parser.add_argument("--output", default=None,
                        help="Output path (default: <stem>.croissant.jsonld, "
                             "or <stem>.geocroissant.jsonld with --geo)")
    parser.add_argument("--content-url", default=None,
                        help="FileObject contentUrl (default: the NetCDF file name, "
                             "relative to the JSON-LD)")
    parser.add_argument("--geo", action="store_true",
                        help="Add the GeoCroissant depth layer (WKT geometry, depth ranges)")
    parser.add_argument("--geo-crs", choices=sorted(CRS_3D), default="compound",
                        help="CRS of the 3D WKT: compound = CRS84 + EPSG:5714 MSL height "
                             "(default); crs84 = plain CRS84")
    args = parser.parse_args()

    meta_path = Path(args.metadata)
    shapes_paths = [Path(args.shapes)] + ([GEO_SHAPES] if args.geo else [])
    suffix = ".geocroissant.jsonld" if args.geo else ".croissant.jsonld"
    out_path = Path(args.output) if args.output else meta_path.with_name(
        meta_path.stem.replace(".metadata", "") + suffix
    )

    meta = json.loads(meta_path.read_text())
    nc_path = meta_path.with_name(meta["source_file"])
    sha = sha256_of(nc_path) if nc_path.is_file() else None

    print(f"Building intermediate RDF graph from {meta_path.name} ...")
    data_graph, ds_uri = build_intermediate_graph(meta, args.content_url, sha)
    if args.geo:
        stats = add_geo_triples(data_graph, ds_uri, load_summary(meta, meta_path), args.geo_crs)
        print(f"  geo: {stats['casts']} casts, depth {stats['depth_min']}–{stats['depth_max']} m "
              f"(TEOS-10), CRS {args.geo_crs}")
    print(f"  {len(data_graph)} triples")

    print(f"Applying SHACL-AF rules from {', '.join(p.name for p in shapes_paths)} ...")
    expanded = apply_shacl_rules(data_graph, shapes_paths)
    print(f"  {len(expanded)} triples after expansion")

    croissant_graph = tag_language(extract_croissant_graph(expanded, geo=args.geo))
    print(f"  {len(croissant_graph)} Croissant triples extracted")

    result = to_jsonld(croissant_graph, geo=args.geo)
    out_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")

    rs = result.get("recordSet", {})
    if isinstance(rs, list):
        rs = rs[0] if rs else {}
    n_fields = len(rs.get("field", []))
    print(f"Written: {out_path}  (@id={result.get('@id')!r}, {n_fields} fields)")


if __name__ == "__main__":
    main()
