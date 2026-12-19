# Data center cooling water model

Cooling-water withdrawal, consumption, WUE, elevation penalty and replenishment for a nominal
30 MW (IT) data center. **All outputs are nominal estimates from public data, not AWS internal numbers.**

Status: milestones 1–3 (weather and psychrometrics; Designs A, B, C at detailed sites and globally; COC from cited water quality).

## Run

```bash
pip install numpy pandas matplotlib scipy cartopy shapely requests psychrolib
python test_model.py      # plain-assert checks
python weather.py         # fetch detailed sites (2020-2024); scan SAWH cache if the npz is missing
python model.py           # Designs A-C at detailed sites -> results/summary.csv, results/sites_detail.csv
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
| COC | from site water quality (below); 4 for global maps | 3–6 | GSA limits + utility data; map value ASSUMPTION |

## Design B: chilled water + open cooling tower + waterside economizer
Free cooling (chiller off) when t_wb + tower approach + HX approach ≤ chilled-water supply temperature. Otherwise
the chiller runs with COP = η·T_chws/lift, where lift = (t_wb + tower approach + condenser range) − T_chws. η is
calibrated so the code-minimum centrifugal chiller (0.560 kW/ton, COP 6.28) is reproduced at AHRI 550/590
conditions, and lift is clamped to the code's valid range (11.1–44.4 K).
- Heat rejected: Q_rej = Q_IT (1 + 1/COP).
- Evaporation (water boiled off in the tower): E = Q_rej·f_latent/h_fg.
- Drift (droplets carried out of the tower) = 0.002% of the circulating flow.
- Blowdown (water drained to keep dissolved solids in check): B = E/(COC − 1) − drift.
- Withdrawal = E + B + drift = E·COC/(COC − 1). Consumption = E + drift.

Not modeled: partial (integrated) economizer, pump and fan heat, and the drop in f_latent in cold weather. At low
lift the Carnot-fraction COP is optimistic (about 16 at the lift floor), which changes B's water by only about 6%.

## Design C: closed liquid loop, dry cooler + adiabatic assist
Dry cooler only when t_db + dry-cooler approach ≤ coolant supply temperature (default 32 °C, the ASHRAE W32 class).
Otherwise the dry cooler's inlet air is pre-cooled with evaporative pads, as in Design A but with no dew-point
limit, down to (t_coolant − approach). Air flow is Q_IT/(c_p ΔT_air). Assumes 100% of IT heat goes to liquid.

## Cycles of concentration (COC) from supply water quality
COC = how many times more concentrated the circulating water is than the supply. For each constituent,
COC = (circulating limit) / (supply concentration). The model takes the minimum, capped at 10. Limits are the
GSA acceptable ranges (NREL / DOE Better Buildings, 2018, slide 15): silica 150, calcium hardness 500 (as CaCO₃),
alkalinity 1000 (as CaCO₃), chloride 250, sulfate 250 mg/L, and conductivity 2400 µS/cm. Each constituent is
assumed to concentrate in proportion to COC, with no acid feed or softening. A product limit on calcium ×
alkalinity was not used, because no public source for its value was found.

Recycled water is modeled only where the utility publishes effluent chemistry (Hayward). Austin Water, Loudoun Water
(Broad Run, which supplies Ashburn data centers) and Denver Water publish none usable against these limits.
Loudoun publishes only TDS, about 410 mg/L, against about 200 mg/L for local potable water. So those sites are not modeled for recycled water.

| Site | Supply | Data | COC | Limited by |
|---|---|---|---|---|
| Austin | potable | Austin Water 2025 quarterly tap summaries | 4.7 | chloride |
| Herndon | potable | Fairfax Water Corbalis finished water 2025 | 5.6 | calcium hardness |
| Hayward | potable | City of Hayward 2025 CCR (SFPUC Hetch Hetchy) | 10 | cap |
| Hayward | recycled | Hayward WPCF recycled water, 4 samples 2025 | 2.5 | chloride |
| Denver | potable | Denver Water 2026 CCR (2025 data); silica from 2015 summary | 4.3 | sulfate |
| Umatilla | USGS proxy | median of 6 deep basalt wells near town, 1971–2016 (**source water, not finished**) | 2.2 | silica |
| New Carlisle | USGS proxy | 2 nearest wells, 1956–57 (**source water, not finished**) | 2.9 | calcium hardness |
| Cheyenne | potable | BOPU Finished Water Quality page (samples after 2023); no silica published | 10 | cap |

## Assumptions (Designs B and C; full sources in `assumptions.py`)
| Input | Default | Range | Source |
|---|---|---|---|
| Chiller rated COP | 6.28 (0.560 kW/ton) | 6.01–7.03 | 2021 WA State Energy Code Table C403.3.2(3), centrifugal ≥ 600 t |
| Chilled-water supply | 18 °C | 10–21 °C | ASSUMPTION |
| Tower approach / range | 5.6 K / 5.6 K | approach 3–7 K | CTI rating 95/85/75 °F (WSEC Table C403.3.2(7)); approach range ASSUMPTION |
| HX approach | 1.5 K | 1–3 K | ASSUMPTION |
| f_latent | 0.85 | 0.7–1.0 | ASSUMPTION (brief) |
| h_fg | 2.43 MJ/kg | 2.418–2.442 | IAPWS SR1-86 at 30 °C |
| Drift | 0.002% of circulating flow | 0.001–0.005% | ASSUMPTION (brief); AP-42 13.4 gives 0.020% for older towers |
| Coolant supply (C) | 32 °C | 30–45 °C | ASHRAE TC 9.9 (2021) liquid cooling classes (W32) |
| Dry-cooler approach | 5.6 K | 3–8 K | CTI ATC-106 rating 105 °F water / 95 °F air (WSEC Table C403.3.2(7)) |
| Dry-cooler air ΔT | 10 K | 6–15 K | ASSUMPTION |

Outputs: `results/summary.csv` (2024, defaults, site × design × supply) and `results/sites_detail.csv` (all years and
one-at-a-time sweeps).
