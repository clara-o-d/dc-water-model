# Data center cooling water model

Cooling-water withdrawal, consumption, WUE, elevation penalty and replenishment for a nominal
30 MW (IT) data center. **All outputs are nominal estimates from public data, not AWS internal numbers.**

Status: milestones 1–6 complete. Full write-up: [report/report.pdf](report/report.pdf) (source `report/report.tex`; rebuild with `cd report && tectonic report.tex`).
One-page business summary with Austin utility costs: [report/business_summary.pdf](report/business_summary.pdf).
Interactive Tableau dashboard: [How much water does it take to cool a data center?](https://public.tableau.com/app/profile/clara.drysdale/viz/cooling_water/Coolingdashboard)

## Run

```bash
pip install numpy pandas matplotlib scipy cartopy shapely requests psychrolib openpyxl
python test_model.py      # plain-assert checks
python weather.py         # fetch detailed sites (2020-2024); scan SAWH cache if the npz is missing
python model.py           # Designs A-C at detailed sites -> results/summary.csv, sites_detail.csv, elevation_sites.csv, austin_monthly.csv
python maps.py            # site figures + tornado, global maps, U.S. groundwater map (--refresh rebuilds summaries)
python maps.py --sites-only   # just the detailed-site figure and tornado (no cartopy maps)
python report_excel.py    # SQL queries -> results/water_report.xlsx (needs openpyxl; no weather cache)
python tableau_export.py  # results -> tableau/cooling_water.twbx (needs tableauhyperapi; no weather cache)
```

## SQL and Excel report
`report_excel.py` loads the committed result files into an in-memory SQLite database, runs the eight queries in
[queries.sql](queries.sql), and writes [results/water_report.xlsx](results/water_report.xlsx). It stops if the result files disagree.

| Query | Question | SQL used |
|---|---|---|
| `scorecard` | Which design uses the least water at each site? | inner join, `CASE`, `RANK` |
| `design_pairs` | Does the design that saves water also save energy? | self-join, CTE |
| `weather_years` | How much does WUE move between years? | `LAG`, window averages |
| `sensitivity` | Which assumption matters most at each site? | pivot by conditional aggregation, `HAVING`, `ROW_NUMBER` |
| `recycled_gap` | Where is there no usable recycled-water data? | cross join, left join |
| `elevation_bands` | How do water and energy change with elevation? | range join, right join, median by window |
| `stress_groups` | Is the low-water design still low where water is scarce? | `GROUP BY`, `HAVING`, percent of total |
| `reconcile` | Do two result files agree? | full outer join |

In the workbook, **Scenario** is a what-if calculator (`VLOOKUP`/`MATCH`, named inputs, drop-downs) for site, supply, IT load,
COC and replenishment target. **Site matrix** compares sites on a chosen metric (`SUMIFS`, `INDEX`/`MATCH`). **Austin cost** prices water, energy and
monthly peak demand at published Austin rates (inputs in yellow). The other sheets hold the monthly data and query results.
[scenario_macro.bas](scenario_macro.bas) is an optional VBA macro that runs the Scenario sheet for every site at COC 2–10.
Import it in the Visual Basic Editor and save the workbook as `.xlsm`.

## Data and caches

| What | Where | Needs SAWH_TEAs? |
|---|---|---|
| Detailed sites, hourly 2020–2024 | Open-Meteo archive API → `.weather_cache/<site>_<start>_<end>.json` (gitignored) | No |
| Global hourly 2024, ~14.7k sites | `.weather_cache/global_2024_hourly.npz` (gitignored, 236 MB) | Only to build it once |
| Global per-site summary | `results/global_sites_2024.csv` (committed) | No |
| USGS groundwater chemistry, CONUS ([Killian et al. 2025](https://doi.org/10.5066/P13RWQZG), ver. 1.1) | `.data_cache/usgs_salinity/CONUS_salinity_data.csv` (gitignored, 313 MB); reduced to `results/groundwater_coc_conus.csv` (committed) | No |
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
Not modeled: winter humidification, dehumidification energy on humid hours (counted as `humid_hours`, deliberately left as a limitation).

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
Free cooling (chiller off) when t_wb + the tower's full-fan approach (EnergyPlus YorkCalc, below) + HX approach ≤
chilled-water supply temperature. Otherwise
the chiller runs with COP = η·T_chws/lift, where lift = (t_wb + tower approach + condenser range) − T_chws. η is
calibrated so the code-minimum centrifugal chiller (0.560 kW/ton, COP 6.28) is reproduced at AHRI 550/590
conditions, and lift is clamped to the code's valid range (11.1–44.4 K).
- Heat rejected: Q_rej = (Q_IT + P_fan)(1 + 1/COP).
- **Evaporation** (water boiled off in the tower): the Leung & Moore heat balance used by USGS
  ([Diehl et al. 2013, SIR 2013-5188](https://pubs.usgs.gov/sir/2013/5188/pdf/sir2013-5188.pdf), p. 24, eq. 8):
  E = Q_rej / [(H_a2 − H_a1)/(ω₂ − ω₁) − h_mu].
  - The exit air is assumed saturated. Per kg of dry air, the air gains (L/G)·c_p·range.
  - L/G (water-to-air mass flow ratio) is 1.5, the middle of USGS's modeled suite (1–2, `ASSUMPTION`).
  - Wet and dry bulb are floored at 1.7 °C to represent winter operation (USGS p. 25).
  - Equivalent evaporated fraction: 0.71–0.83 annually across the detailed sites (2024), vs. the old fixed 0.85.
    Rutberg et al.'s dry-bulb fit (USGS p. 25, eq. 9) gives 0.78–0.84, so the two published methods agree within 8%.
  - Checked against Hensley, *Cooling Tower Fundamentals* (SPX) p. 19: 0.93 vs. the printed 91% (`test_model.py`).
  - In hot, dry hours the fraction exceeds 1, because the air also cools the water sensibly, so more water evaporates
    than Q/h_fg.
  - Known biases, from Rutberg, *Modeling Water Use at Thermoelectric Power Plants*, MIT S.M. thesis (2012),
    [DSpace](https://dspace.mit.edu/server/api/core/bitstreams/48fe421f-7d9e-4c62-bbba-cf691b7cc522/content):
    - p. 49: against the more detailed Poppe model, "At high ambient temperatures, Poppe predicts subsaturated exit
      air, implying lower values of k_lat than Leung, while at low ambient temperatures, Poppe predicts supersaturated
      exit air." So this model likely reads high in summer and low in winter.
    - p. 48: "Leung may not be appropriate for towers operating with short ranges and/or low [water/air] ratios."
      The data center tower's 5.6 K range is half Rutberg's 11 K baseline. That is a stated limitation, and the reason
      the Rutberg fit is kept as a cross-check.
- Drift (droplets carried out of the tower) = 0.002% of the circulating flow.
- Blowdown (water drained to keep dissolved solids in check): B = E/(COC − 1) − drift.
- Withdrawal = E + B + drift = E·COC/(COC − 1). Consumption = E + drift.

Not modeled: partial (integrated) economizer. At low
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
assumed to concentrate in proportion to COC, with no acid feed or softening. These limits assume a normal
scale-inhibitor program (UFM 3-230-13 p. 116: phosphonates raise calcite solubility "by a factor of 3 or more").
A no-inhibitor case, which adds UFM's calcite and calcium sulfate product limits, is under *Treated makeup water* below.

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

The utilities' Consumer Confidence Reports (water quality reports) were checked for Umatilla (2025 sampling) and
New Carlisle (2023). Both list only regulated contaminants (no hardness, alkalinity, silica or sulfate), so the USGS
proxies stay. Umatilla's report does confirm the supply is "four deep basalt wells", which matches the proxy wells.

## Assumptions (Designs B and C; full sources in `assumptions.py`)
| Input | Default | Range | Source |
|---|---|---|---|
| Chiller rated COP | 6.28 (0.560 kW/ton) | 6.01–7.03 | 2021 WA State Energy Code Table C403.3.2(3), centrifugal ≥ 600 t |
| Chilled-water supply | 18 °C | 10–21 °C | ASSUMPTION |
| Tower approach / range | 5.6 K / 5.6 K | approach 3–7 K | CTI rating 95/85/75 °F (WSEC Table C403.3.2(7)); approach range ASSUMPTION |
| HX approach | 1.5 K | 1–3 K | ASSUMPTION |
| Tower L/G | 1.5 | 1–2 | USGS SIR 2013-5188 p. 24 modeled suite; midpoint ASSUMPTION |
| Makeup water temperature | 15 °C | 5–25 °C | ASSUMPTION; USGS p. 24: result not sensitive to it |
| h_fg | 2.43 MJ/kg | 2.418–2.442 | IAPWS SR1-86 at 30 °C |
| Drift | 0.002% of circulating flow | 0.001–0.005% | ASSUMPTION (brief); AP-42 13.4 gives 0.020% for older towers |
| Data-hall fan power | 0.5 W/cfm | 0.25–1.0 | LBNL-3393E (2009) metric A4, 'threshold of better practice'; range ASSUMPTION |
| Coolant supply (C) | 32 °C | 30–45 °C | ASHRAE TC 9.9 (2021) liquid cooling classes (W32) |
| Dry-cooler approach | 5.6 K | 3–8 K | CTI ATC-106 rating 105 °F water / 95 °F air (WSEC Table C403.3.2(7)) |
| Dry-cooler air ΔT | 10 K | 6–10 K | ASSUMPTION (must stay below range + approach, 11.1 K) |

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
| Design B water from pressure alone | +9.2% | +10.8% |
| Design B free-cooling hours from pressure alone | +172 | +191 |
| Design B mechanical PUE (incl. pumps and tower fans) | 1.191 (+0.042) | 1.194 (+0.049) |

Design B's water penalty from pressure has two parts:
- **Fan heat:** about 3%.
- **Evaporation fraction:** about 5% at fixed L/G. Lower pressure raises the saturation humidity ratio, so more of the
  air's enthalpy gain is latent. This is the Leung & Moore balance at fixed air *mass* flow.
- **Caveat:** USGS (SIR 2013-5188, p. 25) reports evaporation ratios that *decrease* with plant elevation. That is
  consistent with towers moving a fixed air *volume*, so L/G rises at altitude. Which way real towers go depends on
  fan control. Treat Design B's altitude water penalty as uncertain in sign beyond the ~3% from fan heat.

Does the cooler, drier climate offset this with water savings? Only partly, and it depends on the design
(consumption in L/kWh, 2024):
- **Design A: no.** Denver (0.067) is second only to Umatilla (0.095), and Cheyenne (0.029) is above Austin (0.019).
  Dry summer air makes evaporative cooling effective, so it gets used, and humid sites hit the dew-point limit instead.
- **Design B: slightly.** Denver and Cheyenne (1.34–1.36) are below Austin (1.41), from more free-cooling hours
  and cooler air (a smaller share of tower heat leaves by evaporation). The spread across all sites is 1.18–1.41.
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
- **Design B** exceeds the 25 Mgal threshold everywhere (about 0.36–0.63 million m³), so it triggers a basin-level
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
requirement (473,163 m³/yr) means cutting real losses by **1.76%**. That is 2.8% of what B&V rates as recoverable,
and it moves the ILI from 4.18 to 4.10. Designs A (6,437 m³/yr) and C (55,731 m³/yr) need well under 1%.
The leak program could, in principle, cover about 35 such facilities.

Caveats:
- The audit (2023) and the recoverable estimate (2022) come from different years.
- Austin is Medium–High stress, so this project counts toward the global goal, not a scarce-basin requirement.
  Umatilla, Denver and Cheyenne have no public M36 audit. Colorado's HB10-1051 public reports (2013–2024) record that
  Denver Water uses the AWWA audit method but do not include its results.
- AWS requires at least 10 years of benefit (p. 4) and third-party validation. Leaks come back unless the program
  keeps running, so the annual VWB is only claimable while the program is funded.
- Additionality (whether Austin would have fixed the leaks anyway) is not assessed.

## Detailed-site comparison and sensitivity
`results/site_comparison_2024.png` shows WUE by site and design. The bar is 2024; the line is the 2020–2024 range
at defaults. Each panel has its own x scale. Dashed lines are the two benchmarks from
[Amazon's AWS Cloud page](https://sustainability.aboutamazon.com/products-services/aws-cloud):
- **AWS fleet, 0.12 L/kWh (2025).** Withdrawal-based.
- **"Industry average", 0.84 L/kWh.** This is Amazon's derived number (consumption WUE 0.56 L/kWh from
  de Vries-Gao 2025, at COC 3), not a measured census.
- **LBNL U.S. average site WUE, 0.36 L/kWh (through 2023).** Consumption-based (Shehabi et al. 2024, p. 48, Fig. 4.7).

Amazon describes its cooling as outside air about 90% of the year plus direct evaporative pads, which is Design A.
Its reported Northern Virginia evaporative hours (5.9% of 2024, 3.3% of 2025) and a press-quoted ~4% for a
Stafford County campus bracket Herndon's modeled 4.4% (3.2–6.4% over 2020–2024). The report's "Comparison with
reported figures" table has the full list; sources are in `assumptions.py` (`AWS_*`, `WUE_LBNL_US_SITE_L_KWH`).

Why sites fall above or below:
- **Design A (0.008–0.17 L/kWh)** is below the AWS fleet value everywhere except Umatilla. Outside air covers most
  hours, and the evaporative pads only run in hot, dry hours. Umatilla has the most of those (1,256 h) and the
  lowest COC (2.2, silica-limited groundwater proxy).
- **Design B (1.37–2.38 L/kWh)** is 1.6–2.8× Amazon's 0.84. The tower evaporates 71–83% of the heat (annual average) every hour of the year
  (consumption 1.18–1.41 L/kWh vs. the 0.56 behind Amazon's benchmark), and COC is 2.2–10.
- **Design C (0.009–0.21 L/kWh)** depends almost entirely on how often the dry bulb exceeds coolant temperature minus
  approach. Austin and Umatilla are hot enough to need adiabatic assist for 1,200–2,500 h/yr at W32.

**Inputs vs. Lei & Masanet (2022)**, the closest published physics model (Appendix B Table B.1, large-scale cases 1–2,
[doi:10.1016/j.resconrec.2022.106323](https://doi.org/10.1016/j.resconrec.2022.106323)):

| Input | This model | Lei & Masanet large-scale range | Comment |
|---|---|---|---|
| UPS efficiency | 96.6% | 90–99% | inside |
| Distribution loss | 2% | 0–2% | top of range |
| Lighting / IT | 0.67% | 0–0.2% | ours higher (code lighting power density); worth < 0.005 PUE |
| Server / CRAH air ΔT | 12 K (10–20) | 13.9–19.4 K | ours lower, so more airflow and fan power |
| Tower range | 5.6 K | 4–6 K | inside |
| Tower approach | 5.6 K | 2.8–6.7 K | inside |
| Economizer HX approach | 1.5 K | 1.7–2.8 K | ours tighter, so more free-cooling hours |
| Tower L/G | 1.5 (1–2) | 0.2–4 | inside |
| Drift ("windage") | 0.002% | 0.005–0.5% | ours lower (modern eliminators, brief); their top end is AP-42-era |
| COC | site water quality, 2.2–10 (1.7 with no inhibitor) | 3–15 | similar |

Their tower model differs in one way that matters: evaporation = all tower heat / h_vap (their Eq. 5, i.e. f_latent = 1),
so it gives 20–40% more evaporation than our Leung & Moore annual fractions (0.71–0.83). They find COC and drift
are the top WUE drivers for tower designs (Sobol indices, Fig. 7). COC also tops our tornado; drift barely registers
here because the top of their range is 100× the top of ours (0.005%).

`results/tornado_wue_austin_2024.png` and `.csv` cover Austin in 2024. Each input is swept one at a time across its
range in `assumptions.py`, with the weather-year spread in grey. The largest swings, as % of base WUE:

| Design | 1st | 2nd | 3rd |
|---|---|---|---|
| A (base 0.024) | supply dew-point limit 15–21 °C: 226% | supply setpoint 24–32 °C: 176% | weather year: 142% |
| B (base 1.80) | COC 3–6: 24% | fan W/cfm: 11% | tower L/G 1–2: 7.5% |
| C (base 0.21) | coolant supply 30–45 °C: 145% | dry cooler approach: 104% | weather year: 83% |

Two inputs have no effect, by construction:
- **DEC effectiveness in Design A.** At Austin the dew-point limit binds before the pad does.
- **Drift.** Withdrawal is E·COC/(COC − 1) either way; drift only moves water between blowdown and drift.

## Which design is best? (`results/map_design_choice_2024.png`)
`maps.design_choice` and `plot_design_choice`, global sites, 2024, COC = 4 for every design.
- **Lowest WUE:** A at 6,901 sites and C at 44. The other 7,639 sites are ties, where the lowest two are within
  0.01 L/kWh (a display threshold, about 2,600 m³/yr at 30 MW). These are mostly cold places where neither A nor C
  needs much water. B never has the lowest WUE.
- **Lowest full PUE:** C at 10,403 sites, A at 4,179 and B at 2. B is effectively dominated, so the real choice is A vs. C.
- **Balancing the two:** a weighting of WUE against PUE would be arbitrary, so the model converts energy to water
  instead. Total consumption per kWh of IT = site consumption + PUE × λ, where λ is the water consumed per kWh the
  grid generates. C beats A when λ > λ* = (cons_C − cons_A) / (PUE_A − PUE_C).
  - **A better on both** at 3,946 sites (27%): mostly hot, dry places where C's dry cooler needs its pads.
  - **C better on both** at 4,233 sites (29%): cold places where neither needs water and C's fans cost less.
  - **Trade-off** at 6,405 sites (44%): A saves water and C saves energy. The median λ* is 0.94 L/kWh
    (interquartile range 0.07–13).
- λ is not set in the model, so the map shows λ* rather than a winner. A sourced grid water intensity
  (e.g. NREL/TP-550-33905, Torcellini et al. 2003) would turn the break-even into a winner. That report could not be
  fetched from this environment.

Detailed sites (nearest global grid point; global weather and COC 4, so the values differ slightly from `summary.csv`):

| Site | Lowest WUE | Lowest PUE | A-vs-C break-even λ* (L/kWh) |
|---|---|---|---|
| Umatilla | A | C | 3.5 |
| Hayward | A | C | 10.9 |
| Austin | A | C | 10.4 |
| Herndon | A | C | 5.4 |
| New Carlisle | tie | C | ≈0 (C wins on any grid) |
| Denver, Cheyenne | tie | C | C better on both |

Caveat: the designs are not interchangeable. C needs liquid-cooled (cold-plate) servers at W32, while A and B serve
air-cooled servers. The map compares the cooling plants and assumes the IT can match.

## U.S. groundwater COC proxy map
`results/map_groundwater_coc_conus.png` applies the same COC limits used at the detailed sites (GSA, cap 10) to USGS
groundwater chemistry ([Killian et al. 2025](https://doi.org/10.5066/P13RWQZG), `CONUS_salinity_data.csv`).

Filters:
- wells only;
- samples from 1990 on (`ASSUMPTION`, range 1970–2010);
- the dataset's own charge-balance flag (within 15%);
- silica, calcium, alkalinity, chloride and sulfate all reported (conductivity is used where reported).

Calcium is converted to CaCO₃ hardness. Each well's samples are reduced to medians, then to a median per 0.5° cell.
Design B WUE uses the nearest global site's 2024 evaporation.

**This is a groundwater proxy, not the utility supply a data center would use**; most utilities blend or treat
surface water. It shows where makeup-water chemistry, rather than climate, would set tower water use.

Result: 605,489 samples → 47,136 wells → 2,560 cells.
- **Median COC** is 2.7; 57% of cells are below 3.
- **15% of cells** have median groundwater that already exceeds a limit untreated (COC ≤ 1, grey). Withdrawal is
  undefined there without treatment.
- **East vs. West:** the median east of 90° W is 4.0; west of 100° W it is 2.4.
- **Limiting constituent** (share of wells): calcium hardness 30%, silica 21%, sulfate 20%, chloride 15%. The map
  shows the top three; the rest are grouped with "cap", per the 3-category palette limit for maps.
- **Consistency check:** the pattern matches the detailed-site proxies. Umatilla's basalt wells are silica-limited;
  New Carlisle's glacial aquifer is limited by calcium hardness.


## Full PUE: pumps, heat-rejection fans, electrical losses
`pue_full` in `summary.csv`:

PUE = [IT/((1 − d)·η_UPS) + data-hall fans + compressors + pumps + heat-rejection fans + lighting] / η_transformer / IT

| Term | Value | Source |
|---|---|---|
| Chilled-water pumps (B) | 22 W/gpm at 12 °F ΔT, +3 W/gpm in economizer hours | PNNL-36136 (90.1-2022 PRM manual), PDF pp. 314, 333 |
| Condenser-water pumps (B) | 19 W/gpm at 10 °F ΔT, +3 in economizer hours | same, PDF pp. 316, 333 |
| Tower fans (B) | design power 40.2 gpm/hp; variable speed (below) | 2021 WSEC Table C403.3.2(7), PDF p. 71 (code minimum) |
| Facility-water pump (C) | 19 W/gpm at 10 °F ΔT | `ASSUMPTION` (condenser value; no code value for cold-plate loops) |
| Dry-cooler fans (C) | design power 4.5 gpm/hp; cycling (below) | 2021 WSEC Table C403.3.2(7), PDF p. 71 (code minimum at 115/105/95 °F) |
| UPS (IT load only) | 96.6% | ENERGY STAR UPS v2.0 Table 2, VFI, 1 MW module (module size `ASSUMPTION`) |
| Distribution (PDU, busway, cable) | 2% (0–4%) | `ASSUMPTION`; Lei & Masanet 2022 Table B.1 use 0–2% (large-scale), 2–5% (midsize) |
| Transformer | 99.41% | 10 CFR 431.196(c)(2) Table 9, MV dry-type 2500 kVA |
| Lighting | 10.1 W/m² at 1.5 kW/m² IT | 2021 WSEC Table C405.4.2(2) (0.94 W/ft²); IT density `ASSUMPTION` |

- **Heat-rejection fans** scale (p_sea/p)² at altitude, like the data-hall fans.
- **Electrical losses** add about 0.07 to PUE at every site.

Results (2024, all sites):

| Design | Full PUE |
|---|---|
| A | 1.14–1.19 |
| B | 1.23–1.27 |
| C | 1.14–1.17 |

### Heat-rejection fan control (EnergyPlus 24.2)
- **Tower (Design B): `CoolingTower:VariableSpeed`.**
  - Approach comes from the YorkCalc correlation (27 coefficients, Engineering Reference Table 1). Water flow is fixed
    at the peak-hour design flow; its flow ratio is calibrated so YorkCalc reproduces the 10 °F rating approach at
    75 °F wet bulb. That needs a ratio of 1.26, just past the 1.25 limit: a 1% extrapolation.
  - Chiller hours run the fan at full speed, as the chiller COP assumes.
  - Economizer hours follow EnergyPlus's sequence. The fan is off if free convection (12.5% of full capacity, the
    default) holds the tower outlet at CHW supply − HX approach. Otherwise it cycles at the minimum air flow (20%,
    the default), or modulates with power = (air flow ratio)³.
  - The free-cooling switch also uses YorkCalc's full-fan approach. Approach widens as wet bulb falls (about 9 K at
    12 °C), so free cooling now runs **1,100–3,000 fewer hours per site** than under the old constant 5.6 K approach.
    The constant approach overstated free cooling, mostly at mild sites (Hayward: 328 free hours a year).
- **Dry cooler (Design C): `FluidCooler:SingleSpeed`.**
  - Crossflow ε-NTU with fixed UA (Incropera Table 11.3 relation, which EnergyPlus uses). With fixed flows,
    effectiveness is constant, so full-fan capacity = Q_IT·(t_w,in − t_db)/(range + approach).
  - The fan cycles at run fraction = load / capacity, and runs full whenever the adiabatic pads are on.
  - The design point needs ε = 0.90 (NTU ≈ 5), which is feasible. Air ΔT above range + approach (11.1 K) is not, so its
    sensitivity range is now 6–10 K.
- **Effect:**
  - Design C's dry-cooler fan energy roughly halves, and its full PUE falls from 1.20–1.26 to 1.14–1.17.
  - Design B's full PUE rises about 0.01 and its WUE 1–2%, because it gets more chiller hours.
- **Still simplified:** tower evaporation per unit heat stays at the design L/G. Per USGS, slower fans evaporate a
  little less, so Design B's water is slightly high.

## Treated makeup water: softening and acid feed
`model.coc_treated`, `results/coc_treatment.csv`.
- **Softening** (sodium ion exchange) lowers makeup calcium hardness to 1 mg/L as CaCO₃ and leaves alkalinity,
  sulfate, chloride and silica unchanged (Alberta Infrastructure, softening process note, Table 1 p. 3 and p. 5).
- **Sulfuric acid** is dosed only enough to keep circulating alkalinity at the GSA limit (1000 mg/L). Each mg/L of
  alkalinity neutralized adds 0.960 mg/L sulfate (96.06/100.09). Dosing down to 100 mg/L would add more sulfate and
  lower COC at every site.
- **Silica** stays at 150 mg/L (UFM 3-230-13, §5-3.5.7 p. 118: maximum at pH ≤ 7.5).

- **No inhibitor** (lower bound): the GSA limits plus UFM 3-230-13's untreated scale limits,
  calcite COC = √(110,000 / (alkalinity × Ca hardness)) (Eq. 5-5, p. 112) and calcium sulfate
  COC = √(1,250,000 / (Ca hardness × sulfate)) (Eq. 5-7, p. 113), all makeup mg/L. The PDF renders the constants as
  garbled glyphs; the values reproduce UFM's Example 5-3 (p. 114: 4.3 and 14.4), which `test_model.py` checks.

COC at the detailed sites (base case = GSA limits with inhibitor, no softening or acid):

| Site | No inhibitor | Base | Softened | Softened + acid | Limit after treatment |
|---|---|---|---|---|---|
| Herndon | 3.7 (calcite) | 5.6 | 6.9 | 6.9 | conductivity |
| New Carlisle (proxy) | 1.7 (calcite) | 2.9 | 4.6 | 4.8 | sulfate |
| Hayward potable | 6.7 (calcite) | 10 (cap) | 10 | 10 | cap |
| Cheyenne | 6.2 (calcite) | 10 (cap) | 10 | 10 | cap |
| Austin, Denver, Umatilla, Hayward recycled | unchanged | 4.7, 4.3, 2.2, 2.5 | unchanged | unchanged | chloride, sulfate, silica, chloride |

- **Without an inhibitor, calcite binds at 4 of 8 supplies.** Design B WUE rises 6–13% at Herndon, Hayward and
  Cheyenne and 58% at New Carlisle (1.79 → 2.83 L/kWh). Calcium sulfate never binds (lowest 13.1, New Carlisle).
  This is why every real tower program feeds an inhibitor; the base case assumes one.

- **Softening helps only where calcium hardness binds.**
- **Acid alone changes nothing under the GSA limits.** Alkalinity never binds in untreated water. Acid's real job is
  preventing calcite scale, i.e. lifting the no-inhibitor calcite limit above; UFM §5-3.5 (p. 116) says acid use
  "is not recommended" because of handling hazards; inhibitors do the same job.
- **Silica, chloride and sulfate** can't be removed by either treatment. That takes reverse osmosis or side-stream
  treatment.
- **Groundwater cells:** softening plus acid raises the median cell COC from 2.7 to 3.3. 44% of cells stay below 3,
  and the 15% of cells already over a limit untreated stay there.
