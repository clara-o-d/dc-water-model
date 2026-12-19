# Data center cooling water model

Cooling-water withdrawal, consumption, WUE, elevation penalty and replenishment for a nominal
30 MW (IT) data center. **All outputs are nominal estimates from public data, not AWS internal numbers.**

Status: milestones 1–5 (weather and psychrometrics; Designs A, B, C at detailed sites and globally; COC from cited water quality; elevation penalty; AWS replenishment and a VWBA leak-reduction example).

## Run

```bash
pip install numpy pandas matplotlib scipy cartopy shapely requests psychrolib
python test_model.py      # plain-assert checks
python weather.py         # fetch detailed sites (2020-2024); scan SAWH cache if the npz is missing
python model.py           # Designs A-C at detailed sites -> results/summary.csv, sites_detail.csv, elevation_sites.csv
python maps.py            # global maps from results/global_sites_2024.csv (--refresh rebuilds it from the npz)
```

## Data and caches

| What | Where | Needs SAWH_TEAs? |
|---|---|---|
| Detailed sites, hourly 2020–2024 | Open-Meteo archive API → `.weather_cache/<site>_<start>_<end>.json` (gitignored) | No |
| Global hourly 2024, ~14.7k sites | `.weather_cache/global_2024_hourly.npz` (gitignored, 236 MB) | Only to build it once |
| Global per-site summary | `results/global_sites_2024.csv` (committed) | No |
| Aqueduct 4.0 + HydroBASINS L6 (water stress) | `.data_cache/` (gitignored, ~360 MB): [Aqueduct zip](https://files.wri.org/aqueduct/aqueduct-4-0-water-risk-data.zip), [HydroBASINS](https://www.hydrosheds.org/products/hydrobasins) `hybas_<region>_lev06_v1c` | No (needed only to re-join stress; site values are in `assumptions.py`) |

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
| Data-hall fan power | 0.5 W/cfm | 0.25–1.0 | LBNL-3393E (2009) metric A4, 'threshold of better practice'; range ASSUMPTION |
| Coolant supply (C) | 32 °C | 30–45 °C | ASHRAE TC 9.9 (2021) liquid cooling classes (W32) |
| Dry-cooler approach | 5.6 K | 3–8 K | CTI ATC-106 rating 105 °F water / 95 °F air (WSEC Table C403.3.2(7)) |
| Dry-cooler air ΔT | 10 K | 6–15 K | ASSUMPTION |

Outputs: `results/summary.csv` (2024, defaults, site × design × supply) and `results/sites_detail.csv` (all years and
one-at-a-time sweeps).

## Elevation penalty
This tests the claim "AWS avoids building at altitude because cooling is harder". It does so for the same 30 MW,
the same ducting and the same air mass flow (set by the server ΔT).

- **Fans.** Volume flow V̇ = ṁ/ρ rises, the pressure drop ΔP ∝ ρV̇² ∝ ṁ²/ρ, so P_fan = ΔP·V̇ ∝ ṁ³/ρ². At fixed
  temperature ρ ∝ p, so P_fan = P_sea·(p_sea/p)². The sea-level fan power is 0.5 W/cfm (LBNL "better practice"),
  about 7.5% of IT at ΔT 12 K. Fan heat goes into the cooling load: in Design A the economizer/DEC must deliver
  supply air below t_lim by ΔT_fan = P_fan/(ṁc_p); in Design B it adds to the chilled-water load.
- **Derate.** ASHRAE's 1 K/300 m derate above 900 m applies to the 32 °C *allowable* limit. Lost economizer hours
  are counted against the same weather with the derate switched off.
- **Pressure vs. climate.** Each detailed site is also run on its own weather at 101.325 kPa (`elevation_sites.csv`,
  case `sea_level`). That isolates what pressure does from what the cooler, drier climate does.

Results for 2024 (`results/elevation_sites.csv`):

| | Denver, 1613 m | Cheyenne, 1841 m |
|---|---|---|
| Fan power vs. sea level | +47% | +56% |
| Mechanical PUE (fans + compressors), Design A | 1.109 (+0.035 from pressure) | 1.116 (+0.041) |
| Design A water from pressure alone (fan heat), 27 °C setpoint | +10% | +18% |
| Design A economizer hours lost to the derate: 27 °C / 32 °C setpoint | 0 / 326 | 0 / 303 |
| Design B water from pressure alone | +3.1% | +3.7% |
| Design B free-cooling hours from pressure alone | +305 | +287 |

Does the cooler, drier climate offset this with water savings? Only partly, and it depends on the design
(consumption in L/kWh, 2024):
- **Design A: no.** Denver (0.067) is second only to Umatilla (0.095), and Cheyenne (0.029) is above Austin (0.019).
  Dry summer air makes evaporative cooling effective, so it gets used, and humid sites hit the dew-point limit instead.
- **Design B: slightly.** Denver and Cheyenne (1.425–1.427) are below Austin (1.444), from more free-cooling hours.
  The spread across all sites is only 3%.
- **Design C: yes at Cheyenne** (0.026, against Austin 0.166). Denver (0.067) is mid-range.

### Altitude effects not modeled (qualitative only)
| Effect | What the source says |
|---|---|
| Diesel generator derating | Cummins QSK23 G-drive datasheet: "derate by an additional 3.4% per 300 m (1000 ft)" (5.0% for another rating) above the rated altitude ([datasheet, third-party host](https://plantaselectricasdemexico.com/pdf/cummins/QSK23G3.pdf)) |
| Transformer derating | ABB application note (2022): dry-type transformers "should be de-rated 0.3 per cent for each 100 meters" above 1000 m ([ABB](https://library.e.abb.com/public/8e9939af7be040169659cd305b40af40/ABB%20LVDTT%20Altitude%20Derating%2020220719.pdf)) |
| Lower dielectric strength of air | ABB low-voltage products at high altitude: IEC 60947 covers equipment up to 2000 m; above that, reduced air pressure lowers breakdown voltage and heat dissipation, and correction factors apply (IEC 60664-1) ([ABB](https://library.e.abb.com/public/5bd0c77145964840a20f59ebb8ad14bf/1SAC200234W0001_G_Application_Note_Low-voltage-high_altitudes.pdf)) |
| Hard-drive altitude limit | Seagate Exos X24 product manual: operating altitude −304.8 m to 3,048 m ([Seagate](https://www.seagate.com/content/dam/seagate/assets/support/internal-hard-drive/enterprise-hard-drives/exos-x24/_shared/files/Seagate_EXOS24_CMR_ISE_SED(10-12-16-20-24TB).pdf)) |
| Cooling tower capacity at low density | Mitchell & Braun, Purdue ME 418 ch. SM 3: at 3000 m the air density is about 30% lower, but the enthalpy potential rises about 40%; volumetric capacity falls about 2% in the worked example and up to 10% for high-Ntu, low-wet-bulb towers ([Purdue](https://www.purdue.edu/freeform/me418/wp-content/uploads/sites/30/2024/09/Chapter-SM-3-Cooling_towers.pdf)) |

Figures: `results/scatter_elevation_2024.png` (WUE A/B and fan penalty vs. elevation, colored by mean wet bulb),
`map_fan_penalty_2024.png`, `map_derate_lost_hours_32c_2024.png`.

Also not modeled: dry-cooler and cooling-tower fan power (the same (p_sea/p)² law applies), and pump power.

## Replenishment (AWS Water Positive Methodology, March 2026)
Source: [Amazon, Water Positive Methodology](https://sustainability.aboutamazon.com/water-positive-methodology.pdf).
Page numbers are the printed numbers.

- **Formula (p. 3):** Water Positive % = (Reused Water + Water from Replenishment) /
  (Total Water Withdrawal − Water from Sustainable Sources) × 100.
- **Sustainable sources (p. 4):** recycled water and on-site rainwater. So the replenishment needed for
  100% is V_rep = W_total − W_sustainable − V_reused. Reused water (blowdown sent to third parties) is assumed to be 0.
- **Scope (p. 4):** water positive globally, and within every water-scarce basin where AWS withdraws more than
  25 million gallons a year (94,635 m³). Water-scarce is based on the WRI Aqueduct Water Stress score at
  HydroBASINS level 6.
- **Projects (p. 4):** VWBA guide; prioritize HydroBASINS level 7 around the facility or its water source
  (level 5 if needed); at least 10-year benefits; third-party-validated volumes.

The methodology does not say which Aqueduct category counts as "water-scarce". `summary.csv` reports the basin
requirement both ways: High (40–80%) and above, and Extremely High (>80%) only. The model treats this one 30 MW
facility as AWS's only withdrawal in its basin (`ASSUMPTION`); AWS applies the 25 Mgal threshold to its basin total.
Stress is looked up at the facility's basin, not the basin of its water source (e.g. Hayward's Tuolumne supply); the
methodology allows either (p. 4).

Water stress at the facility basin (Aqueduct 4.0): Umatilla, Denver and Cheyenne are Extremely High; New Carlisle
is High; Austin is Medium–High; Hayward is Low–Medium; Herndon is Low.

Requirement per facility (2024, m³/yr):
- **Design B** exceeds the 25 Mgal threshold everywhere (about 0.4–0.67 million m³), so it triggers a basin-level
  requirement at Umatilla, Denver and Cheyenne, and also at New Carlisle under the ≥ High reading.
- **Designs A and C** stay below the threshold at every site. They count only toward the global goal.
- **Recycled water:** Hayward on recycled water needs **zero** replenishment, even though Design B withdraws about
  1.5× more water than on potable (COC 2.5 vs. 10). The formula rewards switching source, not using less.

Figures: `map_water_stress_2024.png`, `map_design_a_wue_x_stress_2024.png`.

## Replenishment project example (VWBA): Austin Water leak reduction
Method: WRI *Volumetric Water Benefit Accounting* 1.0 (Reig et al. 2019), p. 31, eq. (9), for leak repair:
**VWB = W_baseline − W_with-project**, i.e. the cut in real losses. Real losses are water that physically leaks out of
the distribution network. VWBA 2.0 (2025, p. 44) uses the same form for utility leaks, framed as reduced non-revenue
water (water produced but not billed).

Inputs (Austin Water is the only candidate utility with a public AWWA M36 water audit; `assumptions.py`):

| Input | Value | Source |
|---|---|---|
| Real losses, 2023 | 7,094,324,187 gal (26.9 million m³) | Austin Water 2023 TWDB Water Audit, line 30, p. 2 |
| UARL, 2023 | 1,698,470,378 gal (6.4 million m³) | same audit, line 35, p. 3 (ILI 4.18, line 36) |
| Recoverable by proactive leak detection | 4,431.7 MG/yr (16.8 million m³) | Black & Veatch Water Loss Program Review (2024), p. 5-11 (2022 data) |
| Share of benefit claimed | 1.0 (0.5–1.0) | `ASSUMPTION` |

UARL (unavoidable annual real losses) is the AWWA estimate of the leakage floor for a system's main length,
connections and pressure. ILI (infrastructure leakage index) = real losses / UARL, so 1.0 means at the floor.

Result (`results/vwba_austin_leak.csv`, nominal estimate from public data): offsetting the Austin Design B
requirement (483,280 m³/yr) means cutting real losses by **1.8%**. That is 2.9% of what B&V rates as recoverable,
and it moves the ILI from 4.18 to 4.10. Designs A (6,437 m³/yr) and C (55,731 m³/yr) need well under 1%.
The leak program could, in principle, cover about 35 such facilities.

Caveats:
- The audit (2023) and the recoverable estimate (2022) come from different years.
- Austin is Medium–High stress, so this project counts toward the global goal, not a scarce-basin requirement.
  Umatilla, Denver and Cheyenne have no public M36 audit.
- AWS requires at least 10 years of benefit (p. 4) and third-party validation. Leaks come back unless the program
  keeps running, so the annual VWB is only claimable while the program is funded.
- Additionality (whether Austin would have fixed the leaks anyway) is not assessed.
