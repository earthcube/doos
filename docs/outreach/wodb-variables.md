# Draft: World Ocean Database records, add `variableMeasured`

**Status:** draft, not sent. **To:** maintainers of the WOD JSON-LD in
`iodepo/odis-arch` (`collection/tempHosting/data-wod/`), cc NOAA NCEI WOD if
appropriate.

---

Hello,

The 534 World Ocean Database records (e.g. `wod_apb_1997.json`, "Multi-cast
file: 1997/wod_apb_1997.nc") reach the Deep Ocean Observation System (DOOS)
graph with `name`, `description`, `url`, `spatialCoverage` and `distribution`.
All 534 meet Google Dataset Search's required fields.

None has `variableMeasured`, so they cannot be found by variable or by depth.
WOD casts are depth profiles by design (`z` in the NetCDF files), so this
would be a large gain for little work.

Suggested addition per record, generated from the NetCDF file:

```json
"variableMeasured": [
  {
    "@type": "PropertyValue",
    "name": "z",
    "alternateName": "depth",
    "propertyID": "http://vocab.nerc.ac.uk/collection/P09/current/DEPH/",
    "minValue": 0,
    "maxValue": 5500,
    "unitText": "m"
  },
  { "@type": "PropertyValue", "name": "Temperature", "unitText": "degree_C" }
]
```

with the real minimum and maximum of `z` across the file's casts, and one
entry per measured variable. A depth entry with a numeric range and unit puts a
record in our top tier (L3).

---

**Evidence**

- Scoreboard baseline: datasets 534; google_required 534; variable_measured 0.
- Property coverage query (2026-12-02): every record has the 12 properties
  listed above; no `variableMeasured`, no `keywords`.
- To do before sending: open one `.nc` and confirm the depth variable name and
  units (`z`, metres is assumed here).
