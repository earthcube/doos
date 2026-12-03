# Draft: CCHDO, add `url` to Dataset JSON-LD

**Status:** draft, not sent. **To:** CCHDO web team.

---

Hello CCHDO team,

We harvest CCHDO's schema.org JSON-LD into the Deep Ocean Observation System
(DOOS) graph, alongside BCO-DMO, OBIS and others. CCHDO has the most
search-ready depth description in the graph: all 2,577 CCHDO datasets that list
variables give sampling depth with a numeric range and units. That is every
dataset in the graph that reaches our top tier, apart from 10 others.

One small gap: none of the 3,094 CCHDO `Dataset` records has a `url`. Every
one has `name` and `description`, so `url` is the only one of Google Dataset
Search's three required fields that is missing. Today 0 of 3,094 meet the
requirement. Adding `url` would make it 3,094 of 3,094.

The `@id` values already point at the landing page with a fragment, e.g.

```
https://cchdo.ucsd.edu/cruise/06AQ19831122#ctd
https://cchdo.ucsd.edu/cruise/06AQ19840719#bottle
```

so the fix could be as simple as

```json
"url": "https://cchdo.ucsd.edu/cruise/06AQ19831122"
```

on each Dataset (the cruise page, without the fragment).

Two smaller things, only if convenient:

- 517 Datasets have no `variableMeasured`. If those are the CTD/bottle datasets
  of cruises without parameter metadata, nothing to do; if they are
  oversights, the same depth `PropertyValue` would carry them to the top tier.
- Depth also appears as geometry elevation. We report that separately and do
  not count it, so no change needed.

Thanks for publishing such complete records.

---

**Evidence**

- Scoreboard baseline: datasets 3,094; google_required 0; variable_measured
  2,577; L1 = L2 = L3 = 2,577.
- Property coverage query (2026-12-02): `name` 3,094, `description` 3,094,
  `url` 0.
- The landing page JSON-LD (`/cruise/06AQ19860627`) is a `DataCatalog` whose
  `@id` is the page URL, also without `url`.
