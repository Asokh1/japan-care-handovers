# Data folder

Nothing here is committed except this file.

| Path | Source |
|---|---|
| `raw/nta/<YYYY-MM-DD>/*.zip` | Company register, full file, CSV / Unicode, downloaded by hand |
| `raw/care/<list date>/<service>.csv` | Care lists, downloaded by `jpsucc care` |
| `raw/edinet/` | Annual reports, downloaded by `jpsucc deals` |
| `jpsucc.duckdb` | Database built from the above |
| `predictions/`, `buyers/` | Output |

The register folder is named after the day of the download. Keep old copies: the source only
offers the latest one.
