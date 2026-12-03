# Draft comment: iodepo/odis-ui#8 (depth in the search index)

**Status:** draft, not posted. Paste as a GitHub comment after review.

---

From the DOOS side, here is a concrete proposal for depth in the index, based on
what is actually in the graph today.

**Proposal:** two numeric index fields per dataset, `depth_min` and
`depth_max` (metres, positive down from the sea surface), plus a `depth_tier`
(0–3) so the UI can say how much to trust them.

**Where the values come from:** a `schema:variableMeasured` `PropertyValue`
classified as *sampling depth*, with its `minValue`/`maxValue`. The
classification is one YAML vocabulary
([`SHACL/depth_vocab.yaml`](https://github.com/earthcube/doos/blob/main/SHACL/depth_vocab.yaml)):
curated names (`depth`, `depth_n`, `sample_depth`, `depsm`, …) and ids
(NERC P09 `DEPH`, P01 `ADEPZZ01`, CF `depth`, OG1 `DEPTH`). Seafloor depth
(`btm_depth`, `water_depth`, CF `sea_floor_depth`, P01 `BATHDPTH`), pressure
and below-seafloor depth never count. Curated names win over ids, because
providers attach P09 `DEPH` to seafloor fields.

| Tier | Requirement | Index |
|---|---|---|
| 0 | no sampling-depth variable | nothing |
| 1 | sampling-depth variable | `depth_tier=1`, "has depth" facet only |
| 2 | same variable has numeric `minValue`/`maxValue` | `depth_min`, `depth_max` |
| 3 | and a metres/feet unit | as 2; feet converted to metres |

Tier 2 without a unit: index the values and flag the unit as assumed (or leave
the range out of filters; your call).

**What the graph has today** (public deepoceans graph, 2026-12-02):

| Provider | Datasets | L1 | L2 | L3 |
|---|---:|---:|---:|---:|
| IODP SSDB | 26,155 | 0 | 0 | 0 |
| BCO-DMO | 20,934 | 2,649 | 0 | 0 |
| OBIS | 5,895 | 28 | 0 | 0 |
| CCHDO | 3,094 | 2,577 | 2,577 | 2,577 |
| WODB | 534 | 0 | 0 | 0 |
| OSMC | 58 | 11 | 10 | 10 |
| **All** | **56,670** | **5,265** | **2,587** | **2,587** |

So a range filter works for about 2,600 datasets now, mostly CCHDO. The
largest gain is BCO-DMO, whose 2,649 depth variables need only ranges
(ERDDAP already has them); we are raising that with them.

**Ready-made pieces** if useful for the indexer:

- SPARQL that assigns the tier per dataset: `SPARQL/scoreboard/l1.rq`,
  `l2.rq`, `l3.rq` (generated from the vocabulary; tested on QLever).
- SHACL shapes for the same tiers: `SHACL/depth_profile.ttl` (pass = L2),
  `SHACL/depth_profile_l3.ttl`.
- Scoreboard page tracking these counts per provider:
  `docs/scoreboard/index.html`.

Happy to adjust the vocabulary if ODIS partners use other depth names.

---

**Notes for review (not part of the comment)**

- Confirm the repo links resolve once this work is committed and pushed;
  until then they point at files that exist only locally.
- Unit handling for tier 2 without units is left open on purpose.
- Before posting, read the current state of odis-ui#8 so the comment fits
  the discussion.
