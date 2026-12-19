# Data center cooling water model

Cooling-water withdrawal, consumption, WUE, elevation penalty and replenishment for a nominal
30 MW (IT) data center. **All outputs are nominal estimates from public data, not AWS internal numbers.**

Status: milestones 1–2 (weather and psychrometrics; Design A at detailed sites and globally).

## Run

```bash
pip install numpy pandas matplotlib scipy cartopy shapely requests psychrolib
python test_model.py      # plain-assert checks
python weather.py         # fetch detailed sites (2020-2024); scan SAWH cache if the npz is missing
python model.py           # Design A at detailed sites -> results/design_a_sites.csv
python maps.py            # global maps from results/global_sites_2024.csv (--refresh rebuilds it from the npz)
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

## Design A: outside air + direct evaporative cooling (DEC)
Hourly, per site. Supply limit t_lim = min(setpoint, ASHRAE allowable max derated for elevation).
Outdoor air at or below t_lim: economizer, no water. Above t_lim: DEC along the constant-wet-bulb line, using only
enough water to reach t_lim, limited by DEC effectiveness and the supply dew-point limit. Anything left over is
sensible mechanical trim. Air flow is m = Q_IT/(c_p ΔT_server). Bleed = E/(COC − 1); no drift.
Not modeled: winter humidification, dehumidification energy on humid hours (counted as `humid_hours`, deliberately left as a limitation), fan heat (milestone 4).

## Assumptions (Design A; full sources in `assumptions.py`)
| Input | Default | Range | Source |
|---|---|---|---|
| IT load | 30 MW | n/a | ASSUMPTION |
| Supply setpoint | 27 °C | 24–32 °C | ASHRAE TC 9.9 (2015) Table 2.1, recommended upper limit |
| Elevation derate | 32 °C − 1 K/300 m above 900 m, applied to the *allowable* max | n/a | ASHRAE (2015) Table 2.1 note e |
| Supply dew-point limit | 17 °C | 15–24 °C | ASHRAE (2015) Table 2.1, A1 allowable |
| DEC effectiveness | 0.85 | 0.75–0.93 | EnergyPlus CelDek media correlation, 0.2–0.3 m pad, 1–3 m/s |
| Server ΔT | 12 K | 10–20 K | ASSUMPTION |
| Trim cooling COP | 2.36 | 2.36–4 | 10 CFR 431.97(f)(2) Table 13 (federal CRAC minimum) |
| COC | 4 | 3–6 | ASSUMPTION scenario (milestone 3 adds site water quality) |
