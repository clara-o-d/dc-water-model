# Data center water model: from cooling water to replenishment target

## Who you're working with
Clara is a Stanford mechanical engineering undergrad. She knows thermodynamics, heat transfer, fluids and CFD well. She is newer to HVAC and water-treatment terms (cycles of concentration, blowdown, economizer, and so on). Define each such term in one line the first time you use it. This is a portfolio project for AWS water-team, data center infrastructure and hardware thermal internships, so it must be correct, sourced and easy to explain in an interview.

## Repo setup
This repo (`~/github-repos/dc-water-model`) is standalone. Start sessions with `claude --add-dir ~/github-repos/SAWH_TEAs` so you can read (never write) the SAWH_TEAs repo. All code, results and new caches live here. The five-site analysis must run without SAWH_TEAs, because it fetches its own weather. The global maps need SAWH's weather cache, so save a reduced per-site summary file (CSV/parquet) after the first scan so the maps can be rebuilt without the 22 GB cache. Document this in the README.

## Goal
For a nominal 30 MW (IT load) data center, estimate:
1. hourly and annual cooling water **withdrawal** (water drawn from supply) and **consumption** (water evaporated)
2. **WUE** = annual site water withdrawn (L) / annual IT energy (kWh)
3. the **elevation penalty**: fan energy, server inlet derating and lost economizer hours vs. any water savings
4. **replenishment** needed to be "water positive" under AWS's published methodology
5. for one site, the volumetric benefit of one candidate replenishment project

Run it at the detailed U.S. sites below and at about 14.7k sites globally for maps.

## Hard rules
- **Public data only.** Never present results as AWS internal numbers. Label outputs "nominal estimate from public data."
- **Never invent a number.** Every assumption needs a source (URL + page/table) or must be marked `ASSUMPTION` with a range. If you can't find water quality data or a methodology detail, stop and ask Clara.
- **Read AWS's Water Positive Methodology** (https://sustainability.aboutamazon.com/water-positive-methodology.pdf) before implementing replenishment. Implement its definitions exactly and cite pages.
- Use SI units internally, with units in variable names (`q_it_kw`, `t_db_c`, `p_pa`).
- Keep it small: Python with numpy, pandas, psychrolib, matplotlib, plus scipy, cartopy and shapely for maps only. No frameworks or class hierarchies.
- Keep it to a few files: `model.py`, `assumptions.py` (every input with value, range and source), `weather.py`, `maps.py`, `test_model.py`, `results/`, `memo.md`, `README.md`.

## The SAWH_TEAs repo (`~/github-repos/SAWH_TEAs`): read-only reference
- **Never modify anything in SAWH_TEAs**, and never write to its cache. Open the sqlite read-only (`sqlite3.connect("file:...?mode=ro", uri=True)`).
- Don't copy SAWH results, figures or text into this repo. That research is unpublished. Reuse only its weather access and map code.
- What to read first:
  - `solar_lumped/src/solar_lumped/weather.py`: Open-Meteo archive client (`https://archive-api.open-meteo.com/v1/archive`), the hourly variables it requests, how it caches, and how it records `elevation_m` from each response.
  - `sawh_bayesopt/src/sawh_bayesopt/climate.py`: how to scan the 22 GB requests-cache sqlite (`solar_lumped/.weather_cache/openmeteo_cache.sqlite`) offline and decode responses. Copy its approach, don't reinvent it.
  - `solar_lumped/src/solar_lumped/physics.py` → `pressure_from_elevation_m` (ISA barometric formula).
  - `analysis/global/plot_map.py` (`world_ax`, `interpolate_to_grid`, land mask) and `analysis/performance/physics/weather/plot_weather_maps.py` (an example map from the cache).
- Prefer copying small functions into `weather.py` / `maps.py`, with a comment naming the source file, over importing across repos.

## Weather
- **Global:** use the cached 2024 hourly `temperature_2m` and `relative_humidity_2m` plus elevation for every cached site. That's enough for psychrometrics once pressure comes from elevation.
- **Detailed sites:** fetch from the same Open-Meteo archive endpoint with the same parameters SAWH uses, into `.weather_cache/` inside this repo (gitignored). Fetch 2024 plus a few earlier years so you can show year-to-year spread.

| Site | Coordinates |
|---|---|
| Umatilla, OR | look up and record |
| Hayward, CA | " |
| Austin, TX | " |
| Herndon, VA | " |
| New Carlisle, IN | " |
| a high-elevation comparison, e.g. Denver, CO or Cheyenne, WY | " |

- Note in the README that the data is Open-Meteo reanalysis (ERA5/ERA5-Land best_match), not a typical year.

## Psychrometrics with elevation
- Site pressure p from elevation (ISA). Pass p into every psychrolib call. Never assume 101.325 kPa.
- Compute wet bulb, humidity ratio and moist air density at site pressure.

## Load
Constant IT load of 30 MW (`ASSUMPTION`). Heat to reject = IT load plus mechanical overhead per design. Use PUE as an output and check, not an input.

## Cooling designs (hourly, vectorized over all sites)
**A. Outside-air economizer + direct evaporative cooling (DEC)**
- Supply air setpoint `t_sup_c`: default 27 °C (ASHRAE A1 recommended upper limit), sensitivity from 24 to 32 °C.
- **Elevation derate:** reduce the maximum allowable server inlet temperature by 1 °C per 300 m above 900 m. Cite the ASHRAE TC 9.9 thermal guidelines; verify the exact rule and which limits it applies to.
- Server ΔT ≈ 12 K sets the air mass flow: ṁ = Q / (c_p·ΔT).
- If T_db ≤ T_sup: economizer only, no water. Else DEC with effectiveness ε (default 0.85): T_out = T_db − ε(T_db − T_wb). Evaporate only enough to hit the setpoint. Evaporation = ṁ_air·(w_out − w_in).
- Count hours DEC can't reach the setpoint (mechanical trim needed) and estimate trim energy simply.
- Sump bleed-off via the COC logic below.

**B. Chilled water + open cooling tower, with waterside economizer**
- Heat rejected = Q_IT·(1 + 1/COP). Make chiller COP a sourced function of wet bulb. Free cooling when T_wb + tower approach + HX approach ≤ chilled water supply temp.
- Evaporation E = Q_rej·f_latent / h_fg; f_latent default 0.85 (`ASSUMPTION`, range 0.7–1.0, sensitivity required).
- Drift = 0.001–0.005 % of circulating flow. Blowdown B = E/(COC − 1) − drift. Withdrawal = E + B + drift. Consumption = E + drift.

**C. Closed liquid loop with dry cooler + adiabatic assist** (links to a separate cold plate project)
- Input: coolant supply temp `t_coolant_c` (sweep 30–45 °C). Dry-only when T_db + dry cooler approach ≤ t_coolant_c; otherwise adiabatic pre-cooling with evaporation as in A.

## Elevation penalty (tests the claim "AWS avoids building at altitude because cooling is harder")
For the same heat load, versus a sea-level baseline:
- Air density ρ ∝ p, so volumetric airflow V̇ = ṁ/ρ rises.
- Fan power with the same ducting: P_fan ∝ ṁ³/ρ² (fan laws). Report the % increase in fan power and the resulting PUE change. Use a sourced sea-level fan power fraction.
- The derated server inlet limit cuts economizer/DEC hours.
- Possible offset: high sites are often cooler and drier, so water use may fall.
- Report both sides. Don't conclude more than the model shows. List what it doesn't model, as qualitative notes only: generator and transformer derating, reduced dielectric strength of air, hard drive altitude limits, and cooling tower capacity at low density. Cite a source for each.

## Cycles of concentration (COC)
COC = how many times more concentrated the circulating water is than the supply water. Take the minimum over limits:
- silica ≤ 150 mg/L SiO₂ in circulating water
- calcium hardness × alkalinity (simple calcite limit)
- chloride / TDS
- a practical cap (default 10)

Data per scope:
- **Detailed sites:** cited supply water quality, from the utility's Consumer Confidence Report or USGS for drinking water, and the reclamation plant's effluent data for recycled water.
- **Global maps:** there's no global water quality data, so run fixed COC scenarios (e.g. 3 and 6) and say so on the map.

## Replenishment
- Water stress: WRI Aqueduct 4.0 baseline water stress (detailed sites; join globally if the dataset is easy to use).
- Replenishment requirement per the AWS methodology PDF (cite pages).
- For one site, estimate one candidate project's volumetric benefit with WRI VWBA 1.0 (2019), e.g. irrigation efficiency or utility leak reduction. Show the formula, inputs and sources.

## Checks (`test_model.py`, plain asserts)
- psychrolib wet bulb / humidity ratio match a textbook state point at sea level **and** at about 1600 m
- ISA pressure at 1600 m ≈ 83.5 kPa
- energy balance: evaporated water × h_fg ≈ latent heat removed
- fully latent rejection ≈ 1.48 L per kWh of heat (h_fg ≈ 2.43 MJ/kg)
- COC = 2 → B = E (minus drift)
- fan law: at ρ/ρ₀ = 0.83 and the same ṁ, P_fan/P₀ ≈ 1.45
- sanity range: fleet-average WUE is 0.12 L/kWh (AWS 2025, withdrawal-based) vs. an industry value of about 0.84. Explain why sites and designs fall above or below.

## Outputs
1. `results/summary.csv`: site × design × water source → withdrawal, consumption, WUE, water-using hours, trim hours, COC and its limiting constituent, fan power penalty, replenishment requirement
2. **Global maps** (style them like SAWH's, land-masked):
   - WUE for Design A and Design B (at the 27 °C setpoint, COC = 4 or a stated scenario)
   - annual water-using hours
   - elevation fan power penalty (%) and lost economizer hours from the derate
   - WUE × baseline water stress, if Aqueduct is joined
   - mark the detailed sites on each map
3. A scatter of WUE and fan penalty vs. elevation across all global sites, colored by climate (annual mean wet bulb).
4. The detailed-site comparison figure, plus a tornado chart of WUE sensitivity to the top assumptions.
5. `memo.md`: two pages max, plain language. Cover the question, method, assumptions, results, the altitude finding, limitations and next steps.
6. `README.md`: how to run, data sources and dates, assumptions table, and the note that global maps need SAWH's cache or the saved per-site summary.

## Milestones: check in with Clara after each
1. Weather access working (cache read + new fetches); psychrometrics with elevation tested; global map of annual mean wet bulb as a smoke test.
2. Design A at the detailed sites + global map.
3. Designs B and C; COC from real water quality at the detailed sites.
4. Elevation penalty analysis + scatter.
5. Replenishment + VWBA example.
6. Final figures, sensitivity, memo.

At each check-in, say which assumption most changes the answer and whether its source is solid.
