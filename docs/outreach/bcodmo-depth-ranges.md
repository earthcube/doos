# Draft: BCO-DMO, add value ranges to depth variables

**Status:** draft, not sent. **To:** BCO-DMO data management / web team.

---

Hello BCO-DMO team,

We harvest BCO-DMO's schema.org JSON-LD into the Deep Ocean Observation System
(DOOS) graph so researchers can find data by sampling depth. BCO-DMO is the
largest source of depth-described data in it: 2,649 BCO-DMO datasets name a
sampling-depth variable (`depth`, `depth_n`, `sample_depth`, …), most linked to
NERC P09 `DEPH`. That is half of all depth-described datasets in the graph.

None of them yet say *which* depths. The depth `PropertyValue`s have no
`minValue` / `maxValue`, so a search like "data between 200 and 1000 m" cannot
match any BCO-DMO dataset today. In our tiers (definitions below), BCO-DMO has
2,649 datasets at L1 and 0 at L2.

The ranges already exist on your side. ERDDAP holds `actual_range` for each
depth column, and our indexer reads it: in a sample of 76 BCO-DMO datasets from
an ERDDAP depth search, 37 reached L2 and 35 reached L3 from ERDDAP / ISO
metadata alone. What we would like to see on the existing depth variable
(illustrative values):

```json
{
  "@type": "PropertyValue",
  "name": "depth",
  "propertyID": "http://vocab.nerc.ac.uk/collection/P09/current/DEPH/",
  "minValue": 0,
  "maxValue": 250,
  "unitText": "m"
}
```

Numbers should be JSON numbers (or `xsd:decimal`), with the unit in `unitText`
or `unitCode`. Any of metres or feet works.

If adding this to the landing pages is not practical, we can merge ranges that
DOOS derives from ERDDAP into the graph instead. Your dataset IRIs
(`https://www.bco-dmo.org/dataset/<id>`) match what our indexer produces, so the
records join cleanly. We would rather the values come from you, though.

Smaller observations, for information:

- 466 datasets have a seafloor/station depth variable (`btm_depth`,
  `water_depth`, …); 239 have both seafloor and sampling depth. We tell them
  apart by name, because P09 `DEPH` is sometimes attached to the seafloor field.
- `max_depth` is used for both station depth and sample depth, so we leave it
  to its `propertyID`.
- 629 datasets have pressure; 225 of those have pressure but no depth. We do
  not convert pressure to depth.

Tiers we use:

| Tier | Requirement |
|---|---|
| L1 | a sampling-depth variable (curated name or NERC/CF id) |
| L2 | that variable has numeric `minValue` and `maxValue` |
| L3 | and a metres/feet unit |

Seafloor depth, pressure and below-seafloor depth never count.

---

**Evidence**

- Scoreboard baseline: datasets 20,934; variable_measured 7,107; L1 2,649;
  L2 0; seafloor 466; pressure 629; pressure_only 225; sampling_and_seafloor 239.
- Spot check 2026-12-02, dataset 471977: public record has `depth_m` with P09
  `DEPH` and no `maxValue`; our indexer's record has the same `@id`.
- Local indexer: `projects/BCO-DMO/output/output.nt` (76 datasets: L1 61,
  L2 37, L3 35).
