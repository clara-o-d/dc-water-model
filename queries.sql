-- Business questions asked of the model results, in SQLite (needs >= 3.39 for RIGHT / FULL JOIN).
-- report_excel.py loads the tables, runs each "-- name:" block, and writes one Excel sheet per block.
--
-- Tables (built from results/*.csv and assumptions.py):
--   site(site, site_name, state, lat, lon, bws_raw, bws_cat, bws_label)     1 row per detailed site
--   run(site, design, supply, year, param, value, coc, wue_l_kwh, ...)      sites_detail.csv: every model run
--   summary(site, design, supply, withdrawal_m3, replenish_m3, ...)         summary.csv: 2024 defaults
--   elev(site, design, t_sup_c, case_name, withdrawal_m3, ...)              elevation_sites.csv
--   grid(lat, lon, elevation_m, a_evap_l_kwh, bws_cat, ...)                 global_sites_2024.csv, ~14.6k sites
--   param_range(design, param, param_label, low, high)                      sensitivity ranges
-- Designs: A outside air + evaporative, B chiller + cooling tower, C liquid loop + dry cooler.

-- name: scorecard
-- Which design uses the least water at each site and supply, and what does choosing another one cost?
-- (INNER JOIN, calculated columns, CASE, RANK and MIN window functions)
SELECT s.site_name || '|' || m.design || '|' ||
         CASE WHEN m.supply = 'recycled' THEN 'recycled' ELSE 'potable' END      AS lookup_key,
       s.site_name, m.design,
       CASE WHEN m.supply = 'recycled' THEN 'recycled' ELSE 'potable' END        AS supply_class,
       CASE WHEN m.supply = 'usgs_proxy' THEN 'USGS source-water proxy'
            ELSE 'utility data' END                                              AS water_quality_basis,
       m.coc,
       m.coc_limit,
       m.wue_l_kwh,
       m.wue_l_kwh * (m.coc - 1) / m.coc                                         AS evap_l_kwh,
       m.consumption_l_kwh,
       m.withdrawal_m3,
       m.pue_full,
       m.trim_hours,
       m.replenish_m3,
       s.bws_cat,
       s.bws_label,
       RANK() OVER w                                                             AS water_rank,
       m.withdrawal_m3 - MIN(m.withdrawal_m3) OVER (PARTITION BY m.site, m.supply) AS extra_m3_vs_best
FROM summary m
JOIN site s ON s.site = m.site
WINDOW w AS (PARTITION BY m.site, m.supply ORDER BY m.withdrawal_m3)
ORDER BY s.site_name, supply_class, m.design;

-- name: design_pairs
-- For every pair of designs, does the one that saves water also save energy?
-- break_even = grid water use (L consumed per kWh generated) above which the lower-energy design wins on total water.
-- (self-join, CTE, NULL-safe calculated columns)
WITH m AS (
  SELECT site, supply, design, consumption_l_kwh AS cons, pue_full AS pue, withdrawal_m3 FROM summary
)
SELECT s.site_name, x.supply, x.design || ' vs ' || y.design   AS pair,
       x.withdrawal_m3 - y.withdrawal_m3                       AS withdrawal_diff_m3,
       x.cons - y.cons                                         AS consumption_diff_l_kwh,
       x.pue - y.pue                                           AS pue_diff,
       CASE WHEN x.cons <= y.cons AND x.pue <= y.pue THEN x.design || ' better on both'
            WHEN x.cons >= y.cons AND x.pue >= y.pue THEN y.design || ' better on both'
            ELSE 'trade-off' END                               AS verdict,
       CASE WHEN (x.cons - y.cons) * (x.pue - y.pue) < 0
            THEN (y.cons - x.cons) / (x.pue - y.pue) END       AS break_even_l_per_grid_kwh
FROM m x
JOIN m y    ON y.site = x.site AND y.supply = x.supply AND y.design > x.design
JOIN site s ON s.site = x.site
ORDER BY s.site_name, x.supply, pair;

-- name: weather_years
-- How much does WUE move from one weather year to the next?
-- (LAG and frame-wide window aggregates, chained CTEs)
WITH yearly AS (
  SELECT site, design, year, wue_l_kwh
  FROM run
  WHERE param = 'default' AND supply <> 'recycled'
), stats AS (
  SELECT *,
         LAG(wue_l_kwh) OVER (PARTITION BY site, design ORDER BY year) AS prev_wue,
         AVG(wue_l_kwh) OVER (PARTITION BY site, design)               AS mean_wue,
         MAX(wue_l_kwh) OVER (PARTITION BY site, design)
           - MIN(wue_l_kwh) OVER (PARTITION BY site, design)           AS spread_wue
  FROM yearly
)
SELECT s.site_name, t.design, t.year, t.wue_l_kwh,
       t.wue_l_kwh - t.prev_wue                  AS change_vs_prior_year,
       t.mean_wue                                AS five_year_mean,
       100.0 * t.spread_wue / NULLIF(t.mean_wue, 0) AS spread_pct_of_mean
FROM stats t
JOIN site s ON s.site = t.site
ORDER BY s.site_name, t.design, t.year;

-- name: sensitivity
-- Which assumption moves WUE most at each site? Top three per site and design, one input changed at a time.
-- (conditional aggregation as a pivot, GROUP BY + HAVING, ROW_NUMBER for top-N per group)
WITH ends AS (
  SELECT r.site, r.design, p.param_label, p.low, p.high,
         MAX(CASE WHEN ABS(r.value - p.low)  < 1e-9 THEN r.wue_l_kwh END) AS wue_at_low,
         MAX(CASE WHEN ABS(r.value - p.high) < 1e-9 THEN r.wue_l_kwh END) AS wue_at_high
  FROM run r
  JOIN param_range p ON p.design = r.design AND p.param = r.param
  WHERE r.year = 2024 AND r.supply <> 'recycled'
  GROUP BY r.site, r.design, p.param_label, p.low, p.high
  HAVING wue_at_low IS NOT NULL AND wue_at_high IS NOT NULL
), ranked AS (
  SELECT e.*, b.wue_l_kwh AS wue_base, ABS(e.wue_at_high - e.wue_at_low) AS swing,
         ROW_NUMBER() OVER (PARTITION BY e.site, e.design
                            ORDER BY ABS(e.wue_at_high - e.wue_at_low) DESC, e.param_label) AS sens_rank
  FROM ends e
  JOIN run b ON b.site = e.site AND b.design = e.design
            AND b.year = 2024 AND b.param = 'default' AND b.supply <> 'recycled'
)
SELECT s.site_name, r.design, r.sens_rank, r.param_label, r.low, r.high,
       r.wue_at_low, r.wue_at_high, r.wue_base, r.swing,
       100.0 * r.swing / NULLIF(r.wue_base, 0) AS swing_pct_of_base
FROM ranked r
JOIN site s ON s.site = r.site
WHERE r.sens_rank <= 3
ORDER BY s.site_name, r.design, r.sens_rank;

-- name: recycled_gap
-- Where is recycled water modeled, and what withdrawal has no recycled option because no usable effluent data is published?
-- (CROSS JOIN builds every site x design combination; LEFT JOIN keeps the ones with no recycled run)
SELECT s.site_name, d.design,
       p.withdrawal_m3                                       AS potable_withdrawal_m3,
       r.withdrawal_m3                                       AS recycled_withdrawal_m3,
       CASE WHEN r.site IS NULL THEN 'no usable effluent data' ELSE 'modeled' END AS recycled_status,
       p.replenish_m3 - r.replenish_m3                       AS replenishment_avoided_m3
FROM site s
CROSS JOIN (SELECT DISTINCT design FROM summary) d
JOIN summary p      ON p.site = s.site AND p.design = d.design AND p.supply <> 'recycled'
LEFT JOIN summary r ON r.site = s.site AND r.design = d.design AND r.supply = 'recycled'
ORDER BY recycled_status, s.site_name, d.design;

-- name: elevation_bands
-- Across the global grid, how do water, energy and fan penalty change with elevation?
-- WUE at COC 4 = evaporation x 4/3. Counts are grid sites, not land area or data centers.
-- (range join to a band table, RIGHT JOIN so an empty band would still show, window-function median)
WITH band(band_no, elevation_band, lo_m, hi_m) AS (
  VALUES (1, 'below 300 m', -1000, 300), (2, '300-900 m', 300, 900), (3, '900-1500 m', 900, 1500),
         (4, '1500-2400 m', 1500, 2400), (5, '2400 m and up', 2400, 10000)
), g AS (
  SELECT b.band_no, x.a_evap_l_kwh * 4.0 / 3 AS a_wue, x.b_evap_l_kwh * 4.0 / 3 AS b_wue,
         x.a_pue_full, x.b_pue_full, x.fan_penalty_pct, x.a_lost_econ_hours_32,
         ROW_NUMBER() OVER (PARTITION BY b.band_no ORDER BY x.a_evap_l_kwh) AS rn,
         COUNT(*)     OVER (PARTITION BY b.band_no)                         AS n
  FROM grid x
  JOIN band b ON x.elevation_m >= b.lo_m AND x.elevation_m < b.hi_m
)
SELECT b.band_no, b.elevation_band,
       COUNT(g.band_no)                                             AS grid_sites,
       AVG(g.a_wue)                                                 AS a_wue_mean,
       AVG(CASE WHEN g.rn IN ((g.n + 1) / 2, (g.n + 2) / 2) THEN g.a_wue END) AS a_wue_median,
       AVG(g.b_wue)                                                 AS b_wue_mean,
       AVG(g.a_pue_full)                                            AS a_pue_mean,
       AVG(g.b_pue_full)                                            AS b_pue_mean,
       AVG(g.fan_penalty_pct)                                       AS fan_penalty_pct_mean,
       AVG(g.a_lost_econ_hours_32)                                  AS lost_econ_hours_32c_mean
FROM g
RIGHT JOIN band b ON b.band_no = g.band_no
GROUP BY b.band_no, b.elevation_band
ORDER BY b.band_no;

-- name: stress_groups
-- Is the low-water design also low-water where water is scarce?
-- (COALESCE for missing categories, GROUP BY + HAVING, percent of total with a window over an aggregate)
SELECT COALESCE(bws_label, 'Not joined to a basin')                         AS water_stress,
       COUNT(*)                                                             AS grid_sites,
       100.0 * COUNT(*) / SUM(COUNT(*)) OVER ()                             AS pct_of_sites,
       AVG(a_evap_l_kwh) * 4.0 / 3                                          AS a_wue_mean,
       AVG(b_evap_l_kwh) * 4.0 / 3                                          AS b_wue_mean,
       AVG(c_evap_l_kwh) * 4.0 / 3                                          AS c_wue_mean,
       AVG(a_water_hours)                                                   AS a_water_hours_mean,
       100.0 * AVG(CASE WHEN a_evap_l_kwh <= c_evap_l_kwh THEN 1.0 ELSE 0 END) AS pct_a_no_more_than_c
FROM grid
GROUP BY COALESCE(bws_label, 'Not joined to a basin')
HAVING COUNT(*) >= 30
ORDER BY MAX(COALESCE(bws_cat, -99)) DESC, grid_sites DESC;

-- name: reconcile
-- Data check: do the two result files agree wherever they describe the same case?
-- Rows in only one file are expected: recycled supply (summary) and the 32 C setpoint (elevation study).
-- (FULL OUTER JOIN, COALESCE)
WITH e AS (SELECT * FROM elev WHERE case_name = 'actual'),
     m AS (SELECT *, CASE WHEN design = 'A' THEN 27.0 END AS t_sup_c FROM summary)
SELECT COALESCE(m.site, e.site)       AS site,
       COALESCE(m.design, e.design)   AS design,
       COALESCE(m.t_sup_c, e.t_sup_c) AS setpoint_c,
       COALESCE(m.supply, 'n/a')      AS supply,
       m.withdrawal_m3                AS summary_m3,
       e.withdrawal_m3                AS elevation_m3,
       CASE WHEN m.site IS NULL THEN 'elevation file only'
            WHEN e.site IS NULL THEN 'summary file only'
            WHEN ABS(m.withdrawal_m3 - e.withdrawal_m3) <= 1e-4 * ABS(m.withdrawal_m3) THEN 'match'
            ELSE 'MISMATCH' END       AS status
FROM m
FULL OUTER JOIN e ON e.site = m.site AND e.design = m.design AND e.t_sup_c IS m.t_sup_c AND m.supply <> 'recycled'
ORDER BY status, site, design, setpoint_c;
