# Draft: IODP Site Survey Data Bank (SSDB)

**Status:** draft, not sent; **decide first whether to send at all.**
**To:** IODP SSDB maintainers.

## Why this one is different

The 26,155 SSDB records are individual site-survey files (PDF maps, SEG-Y
seismic lines), e.g. `AND_02F_H_sitemap.pdf`,
`NBP0301-25A-SCS-Filt-SEGY.sgy`, described as "Files from the Site Survey
Data Bank". They are not water-column measurements, and their depth interest
is mostly below the seafloor, which is out of scope for DOOS. **We should not
ask SSDB for a sampling-depth variable.** They will stay at 0 in the depth
tiers, and the scoreboard should probably show them as "not applicable".

Two generic fixes are still worth passing on.

---

Hello SSDB team,

We harvest SSDB's schema.org JSON-LD into the Deep Ocean Observation System
(DOOS) graph. Two small fixes would help any schema.org harvester:

1. **`url`**: none of the 26,155 records has one. They all have `name` and
   `description`, so `url` is the only missing Google Dataset Search required
   field. The `@id` is already a resolvable link
   (`https://ssdb.iodp.org/secureGetObj.php?id=100001`); a landing page URL,
   if there is one, would be better.
2. **`ssdb` term**: every record carries a property that resolves to
   `https://schema.org/ssdb`, which is not a schema.org term. It probably comes
   from an `@vocab` in the JSON-LD context; giving it its own namespace (or
   dropping it) avoids minting fake schema.org IRIs.

---

**Evidence**

- Scoreboard baseline: datasets 26,155; google_required 0; variable_measured 0.
- Property coverage query (2026-12-02): `name`, `description`, `creator`,
  `datePublished`, `distribution`, `license`, `spatialCoverage`, `schema:ssdb`
  on all 26,155; no `url`, no `keywords`.
