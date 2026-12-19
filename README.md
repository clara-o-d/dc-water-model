# Data center cooling water model

Cooling-water withdrawal, consumption, WUE, elevation penalty and replenishment for a nominal
30 MW (IT) data center. **All outputs are nominal estimates from public data, not AWS internal numbers.**

Status: milestone 1 (weather access, psychrometrics with elevation, wet-bulb smoke-test map).

## Run

```bash
pip install numpy pandas matplotlib scipy cartopy shapely requests psychrolib
python test_model.py      # plain-assert checks
python weather.py         # fetch detailed sites (2020-2024); scan SAWH cache if the npz is missing
python maps.py            # global map(s) from results/global_sites_2024.csv
```

## Data and caches

| What | Where | Needs SAWH_TEAs? |
|---|---|---|
| Detailed sites, hourly 2020–2024 | Open-Meteo archive API → `.weather_cache/<site>_<start>_<end>.json` (gitignored) | No |
| Global hourly 2024, ~14.7k sites | `.weather_cache/global_2024_hourly.npz` (gitignored, 236 MB) | Only to build it once |
| Global per-site summary | `results/global_sites_2024.csv` (committed) | No |

- **Five-site analysis runs without SAWH_TEAs.** It fetches its own weather.
- **Global maps** read `results/global_sites_2024.csv`, so they rebuild without the 22 GB cache.
  Recomputing the summary (e.g. a new model column) needs the npz, and building the npz needs
  SAWH_TEAs' cache at `~/github-repos/SAWH_TEAs/solar_lumped/.weather_cache/openmeteo_cache.sqlite`.
  It is opened read-only (`mode=ro`), never written.

### Weather source notes
- Open-Meteo historical reanalysis, **not a typical meteorological year**. Detailed sites use the
  archive API (`https://archive-api.open-meteo.com/v1/archive`, default `best_match` = ERA5/ERA5-Land
  blend), hourly `temperature_2m` and `relative_humidity_2m`, `timezone=auto`. Fetched 2026-12-19.
- The global cache (built by SAWH_TEAs in 2025) holds mostly **historical-forecast API** responses
  (`historical-forecast-api.open-meteo.com`: archived high-resolution weather-model forecasts), not
  ERA5 (13,695 forecast vs 889 archive of 14,584 sites). The `source_api` column records which API each
  site came from; the archive answer wins when both exist. Decision (2026-12-19): keep this data as is rather
  than refetch from ERA5. Global maps are labeled "Open-Meteo 2024 hourly", not "ERA5".
- Known artifact: a few coastal New Guinea cells (e.g. −4°, 137°) have a 2024 mean dry bulb of about 32 °C at a
  median RH of 94 % (annual mean wet bulb 30.9 °C), which isn't physical. They're kept, not filtered; treat the
  top of the global wet-bulb range with care.
- Elevation is Open-Meteo's grid-cell elevation from each response. Site pressure comes from it via the ISA formula.

### Detailed sites
Coordinates are the Census 2024 Gazetteer internal point of each town (`assumptions.py`), not facility
locations: Umatilla OR, Hayward CA, Austin TX, Herndon VA, New Carlisle IN, plus Denver CO and Cheyenne WY
for elevation.

## Psychrometrics
`model.py` uses numpy-vectorized copies of psychrolib's SI equations (ASHRAE Handbook – Fundamentals 2017, ch. 1).
`test_model.py` checks them against psychrolib at sea level and at 1600 m (within 0.002 K for wet bulb), against ASHRAE
Example 1 and Tables 1 and 3. Every call takes site pressure.

At 1600 m no published worked state point was found. Instead there's an independent hand calculation:
an adiabatic-saturation energy balance using IAPWS SR1-86(1992) steam properties, checked against that
release's verification table. It shares no equations with ASHRAE/psychrolib and agrees with the model within
0.004 K in wet bulb at sea level and 1600 m.

## Assumptions
See `assumptions.py`; the full table comes with later milestones.
