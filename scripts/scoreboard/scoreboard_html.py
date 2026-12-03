"""Render a scoreboard JSON-LD document as one self-contained static HTML page.

Form (dataviz method): a meter list per provider. Each cell prints the count
and share as text; a thin single-hue meter (blue fill on a lighter blue track)
repeats the share. One hue, so identity never depends on color; the table is
its own accessible table view. Light and dark steps are both selected.
"""

from __future__ import annotations

from html import escape

SAMPLING_COLUMNS = [
    ("variable_measured", "Has variableMeasured"),
    ("l1", "L1 depth variable"),
    ("l2", "L2 depth + range (pass)"),
    ("l3", "L3 range + unit"),
]
SIGNAL_COLUMNS = [
    ("l1_without_range", "L1 without range"),
    ("seafloor", "Seafloor depth"),
    ("sampling_and_seafloor", "Sampling and seafloor told apart"),
    ("pressure_only", "Pressure only (no depth)"),
    ("strict_depbelowsurf", "Strict DepBelowSurf"),
    ("geometry_elevation", "Geometry elevation"),
]

CSS = """
.viz-root {
  color-scheme: light;
  --surface-1: #ffffff; --surface-2: #f6f7f9; --rule: #e3e5e8;
  --text-primary: #191919; --text-secondary: #666666;
  --fill: #257de0; --track: #cce3fd;
  --tip-bg: #191919; --tip-text: #efefef;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .viz-root {
    color-scheme: dark;
    --surface-1: #191919; --surface-2: #222324; --rule: #333436;
    --text-primary: #efefef; --text-secondary: #9c9c9c;
    --fill: #338ced; --track: #0e3d7e;
    --tip-bg: #efefef; --tip-text: #191919;
  }
}
:root[data-theme="dark"] .viz-root {
  color-scheme: dark;
  --surface-1: #191919; --surface-2: #222324; --rule: #333436;
  --text-primary: #efefef; --text-secondary: #9c9c9c;
  --fill: #338ced; --track: #0e3d7e;
  --tip-bg: #efefef; --tip-text: #191919;
}
* { box-sizing: border-box; }
body.viz-root { margin: 0; background: var(--surface-1); color: var(--text-primary);
  font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
.wrap { max-width: 1180px; margin: 0 auto; padding: 32px 24px 64px; }
h1 { font-size: 26px; margin: 0 0 4px; }
h2 { font-size: 18px; margin: 40px 0 4px; }
p.sub, .muted { color: var(--text-secondary); }
p.sub { margin: 0 0 24px; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 12px; margin: 8px 0 8px; }
.tile { background: var(--surface-2); border-radius: 8px; padding: 14px 16px; }
.tile .label { font-size: 13px; color: var(--text-secondary); }
.tile .value { font-size: 28px; font-weight: 600; font-variant-numeric: tabular-nums; }
.tile .delta { font-size: 13px; color: var(--text-secondary); }
.scroll { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }
th, td { text-align: left; padding: 10px 12px 10px 0; border-bottom: 1px solid var(--rule);
  vertical-align: top; }
th { font-size: 13px; font-weight: 600; color: var(--text-secondary); }
th.num, td.num { text-align: right; padding-right: 20px; }
tr.total td { font-weight: 600; border-bottom: none; border-top: 2px solid var(--rule); }
.cell { position: relative; min-width: 120px; outline: none; }
.cell .fig { display: flex; justify-content: space-between; gap: 8px; }
.cell .pct { color: var(--text-secondary); }
.cell .chg { display: block; font-size: 12px; color: var(--text-secondary); }
.meter { height: 8px; border-radius: 4px; background: var(--track); margin-top: 6px;
  overflow: hidden; }
.meter > span { display: block; height: 100%; background: var(--fill); border-radius: 4px; }
.meter > span.zero { display: none; }
.cell[data-tip]:hover::after, .cell[data-tip]:focus-visible::after {
  content: attr(data-tip); position: absolute; left: 0; bottom: calc(100% + 6px);
  z-index: 2; white-space: pre; background: var(--tip-bg); color: var(--tip-text);
  font-size: 12px; font-weight: 400; line-height: 1.4; padding: 6px 8px; border-radius: 6px;
  pointer-events: none; }
.cell:focus-visible { box-shadow: 0 0 0 2px var(--fill); border-radius: 4px; }
dl.defs { display: grid; grid-template-columns: max-content 1fr; gap: 6px 16px; margin: 8px 0; }
dl.defs dt { font-weight: 600; }
dl.defs dd { margin: 0; color: var(--text-secondary); }
ul { margin: 6px 0; padding-left: 20px; }
code { font-size: 13px; }
footer { margin-top: 48px; font-size: 13px; color: var(--text-secondary); }
"""


def _fmt(n: int) -> str:
    return f"{n:,}"


def _pct(part: int, whole: int) -> str:
    if not whole:
        return "0%"
    share = 100 * part / whole
    if 0 < share < 1:
        return "<1%"
    return f"{share:.0f}%"


def _delta(cur: int, prev: int | None) -> str:
    if prev is None or cur == prev:
        return ""
    return f"{cur - prev:+,} since last run"


def _prev_counts(prev: dict | None) -> tuple[dict, dict]:
    if not prev:
        return {}, {}
    by_provider = {r["provider"]: r["counts"] for r in prev.get("providers", [])}
    return by_provider, prev.get("total", {}).get("counts", {})


def _cell(key: str, label: str, counts: dict, prev: dict | None, who: str) -> str:
    n, whole = counts.get(key, 0), counts.get("datasets", 0)
    share = (100 * n / whole) if whole else 0
    chg = _delta(n, prev.get(key) if prev else None)
    tip = f"{who}\n{label}: {_fmt(n)} of {_fmt(whole)} datasets ({_pct(n, whole)})"
    if chg:
        tip += f"\n{chg}"
    zero = ' class="zero"' if n == 0 else ""
    return (
        f'<td><div class="cell" tabindex="0" data-tip="{escape(tip)}" '
        f'aria-label="{escape(tip)}">'
        f'<div class="fig"><span>{_fmt(n)}</span><span class="pct">{_pct(n, whole)}</span></div>'
        f'<div class="meter" aria-hidden="true"><span{zero} style="width:{share:.2f}%"></span></div>'
        f'{f"<span class=chg>{escape(chg)}</span>" if chg else ""}</div></td>'
    )


def _table(doc: dict, prev: dict | None, columns: list[tuple[str, str]], caption: str) -> str:
    prev_by, prev_total = _prev_counts(prev)
    head = "".join(f"<th>{escape(label)}</th>" for _, label in columns)
    body = []
    for r in doc["providers"]:
        c = r["counts"]
        p = prev_by.get(r["provider"])
        cells = "".join(_cell(k, lbl, c, p, r["label"]) for k, lbl in columns)
        body.append(
            f'<tr><td><strong>{escape(r["label"])}</strong><br>'
            f'<span class="muted"><code>{escape(r["provider"])}</code></span></td>'
            f'<td class="num">{_fmt(c["datasets"])}</td>{cells}</tr>'
        )
    t = doc["total"]["counts"]
    cells = "".join(
        _cell(k, lbl, t, prev_total or None, "All providers") for k, lbl in columns
    )
    body.append(
        f'<tr class="total"><td>All providers<br><span class="muted">distinct datasets</span></td>'
        f'<td class="num">{_fmt(t["datasets"])}</td>{cells}</tr>'
    )
    return (
        f'<div class="scroll"><table><caption class="muted" style="text-align:left;'
        f'caption-side:bottom;padding-top:8px">{escape(caption)}</caption>'
        f'<thead><tr><th>Provider</th><th class="num">Datasets</th>{head}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )


def _tiles(doc: dict, prev: dict | None) -> str:
    t, total = doc["total"]["counts"], doc["total"]
    _, pt = _prev_counts(prev)

    def tile(label: str, value: str, note: str) -> str:
        return (
            f'<div class="tile"><div class="label">{escape(label)}</div>'
            f'<div class="value">{escape(value)}</div><div class="delta">{escape(note)}</div></div>'
        )

    def note(key: str, base: str) -> str:
        chg = _delta(t[key], pt.get(key)) if pt else ""
        return f"{base} · {chg}" if chg else base

    return '<div class="tiles">' + "".join(
        [
            tile("Datasets in the graph", _fmt(t["datasets"]), f'{total["providers"]} providers'),
            tile(
                "Pass: sampling depth with a range (L2)", _fmt(t["l2"]),
                note("l2", f'{_pct(t["l2"], t["datasets"])} of datasets'),
            ),
            tile(
                "Depth variable identified (L1)", _fmt(t["l1"]),
                note("l1", f'{_pct(t["l1"], t["datasets"])} of datasets'),
            ),
            tile(
                "Strict DepBelowSurf check", _fmt(t["strict_depbelowsurf"]),
                note("strict_depbelowsurf", "SHACL/depth_one.ttl"),
            ),
            tile(
                "Providers with any passing record", f'{total["providersPassing"]} of {total["providers"]}',
                "providers publishing L2 records",
            ),
        ]
    ) + "</div>"


def _verification(doc: dict) -> str:
    v = doc.get("verification")
    if not v:
        return "<p class='muted'>Not run for this snapshot (<code>--verify 0</code>).</p>"
    if "error" in v:
        return f"<p>Verification could not run: <code>{escape(v['error'])}</code></p>"
    line = (
        f"{_fmt(v['agree'])} of {_fmt(v['checked'])} sampled datasets got the same tier "
        f"from these SPARQL counts and from pyshacl with <code>SHACL/depth_profile_l3.ttl</code> "
        f"(seed {v['seed']}, up to {v['perProvider']} per provider)."
    )
    if v.get("mismatches"):
        line += f" <strong>{len(v['mismatches'])} disagreed</strong>; see verification.json."
    if v.get("errors"):
        line += f" {len(v['errors'])} sample chunk(s) could not be fetched."
    return f"<p>{line}</p>"


def render_html(doc: dict, prev: dict | None) -> str:
    """Return the full HTML page for a scoreboard document."""
    created = doc["dateCreated"][:16].replace("T", " ") + " UTC"
    tiers = "".join(
        f"<dt>{k.upper()}</dt><dd>{escape(v.split(': ', 1)[1])}</dd>"
        for k, v in doc["tiers"].items()
    )
    adoption = "".join(f"<li>{escape(m)}</li>" for m in doc["adoption"]["measures"])
    disc = "".join(f"<li>{escape(m)}</li>" for m in doc["discoverabilityNotMeasured"])
    no_vm = [
        r["label"] for r in doc["providers"] if r["counts"]["variable_measured"] == 0
    ]
    no_vm_note = (
        f" {', '.join(no_vm)} publish no <code>variableMeasured</code>, so no variable-based "
        "depth check can score them yet." if no_vm else ""
    )
    prev_note = (
        f"Changes are against the snapshot <code>{escape(prev['@id'])}</code> "
        f"({escape(prev['dateCreated'][:10])})."
        if prev else "This is the first snapshot for this endpoint (the baseline)."
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DOOS depth coverage scoreboard</title>
<style>{CSS}</style>
</head>
<body class="viz-root">
<main class="wrap">
<h1>DOOS depth coverage scoreboard</h1>
<p class="sub">How many datasets in the public DOOS graph describe sampling depth well enough to
search on. Snapshot {escape(created)} · endpoint <code>{escape(doc['endpoint'])}</code></p>

{_tiles(doc, prev)}
<p class="muted">{prev_note}</p>

<h2>Sampling depth by provider</h2>
<p class="muted">Share of each provider's datasets reaching each tier. A dataset passes at L2.{no_vm_note}</p>
{_table(doc, prev, SAMPLING_COLUMNS, "Hover or focus a cell for exact figures. Counts are distinct schema:Dataset subjects in each provider's named graphs.")}

<h2>Other depth signals</h2>
<p class="muted">Reported separately and never counted as sampling depth: seafloor (water) depth,
sea-water pressure without a stated conversion, and the literal <code>DepBelowSurf</code> name
the strict check requires. Depth below the seafloor is out of scope and excluded entirely.</p>
{_table(doc, prev, SIGNAL_COLUMNS, "Geometry elevation is schema:elevation on spatialCoverage/geo; what it denotes (seafloor or deepest sample) is not yet agreed.")}

<h2>How a dataset is scored</h2>
<dl class="defs">{tiers}</dl>
<p class="muted">A variable counts as sampling depth when its curated name or NERC/CF identifier says
so (<code>SHACL/depth_vocab.yaml</code>). L2 and L3 must hold on that same variable. The same
vocabulary generates the SHACL shapes (<code>SHACL/depth_profile.ttl</code>,
<code>depth_profile_l3.ttl</code>), the load-time alias update and these queries
(<code>SPARQL/scoreboard/</code>).</p>
{_verification(doc)}

<h2>Not measured yet</h2>
<p class="muted">The graph cannot show these. They wait on targets from the pilot design group;
page views and crawler totals do not count as adoption.</p>
<p><strong>Discoverability</strong></p><ul>{disc}</ul>
<p><strong>Adoption</strong></p><ul>{adoption}</ul>

<footer>Generated by <code>scripts/scoreboard/scoreboard.py</code> ·
vocabulary sha256 <code>{escape(doc['vocabularySha256'][:12])}</code> ·
<code>{escape(doc['@id'])}</code></footer>
</main>
</body>
</html>
"""
