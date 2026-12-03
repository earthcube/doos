# Provider outreach drafts (not sent)

Drafts for review. **Nothing here has been posted or emailed.** Edit, then send
through whatever channel suits each provider.

Evidence: scoreboard baseline `runs/scoreboard/20261202T204753Z/` against the
public deepoceans graph
(`https://qlever.geocodes-aws-dev.earthcube.org/graphspace/deepoceans`), plus
spot queries run on 2026-12-02. Tier definitions: `scripts/scoreboard/README.md`.

| Draft | To | Ask |
|---|---|---|
| [cchdo-url.md](cchdo-url.md) | CCHDO | add `url` to each Dataset (one property fixes Google-required for 3,094) |
| [bcodmo-depth-ranges.md](bcodmo-depth-ranges.md) | BCO-DMO | add `minValue`/`maxValue`/`unitText` to depth variables (2,649 at L1, 0 at L2) |
| [wodb-variables.md](wodb-variables.md) | WOD / ODIS hosting | add `variableMeasured` with a depth range (534 files, none) |
| [iodp-ssdb.md](iodp-ssdb.md) | IODP SSDB | `url` and context fix only; depth ask likely out of scope |
| [odis-ui-8-comment.md](odis-ui-8-comment.md) | iodepo/odis-ui#8 | `depth_min`/`depth_max` index fields, using the tiers |

Before sending, rerun `python scripts/scoreboard/scoreboard.py` so the numbers
are current.
