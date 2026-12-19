"""Data center cooling water model.

Psychrometrics: numpy-vectorized copies of psychrolib's SI equations (ASHRAE Handbook -
Fundamentals 2017, ch. 1). psychrolib itself is scalar-only, too slow for 14.7k sites x 8784 h,
so test_model.py checks these against psychrolib, which serves as the reference, at sea
level and at 1600 m. Pressure always comes from site elevation; nothing assumes 101.325 kPa.
"""

import numpy as np

P_SEA_LEVEL_PA = 101325.0
R_DA_J_KG_K = 287.042        # psychrolib R_DA_SI (ASHRAE 2017 ch. 1)
MIN_HUM_RATIO = 1e-7         # psychrolib clamp


def pressure_from_elevation_m(elevation_m):
    """ISA troposphere barometric pressure (Pa). Copied from SAWH_TEAs
    solar_lumped/src/solar_lumped/physics.py::pressure_from_elevation_m (same constants as
    ASHRAE 2017 ch. 1 eq. 3 and psychrolib GetStandardAtmPressure), minus SAWH's clamp at
    0 m: 53 global cells sit below sea level (Qattara, Lake Eyre) and need p > 101325 Pa."""
    return P_SEA_LEVEL_PA * (1.0 - 2.25577e-5 * np.asarray(elevation_m, dtype=float)) ** 5.25588


def sat_vap_pres_pa(t_c):
    """Hyland-Wexler saturation vapor pressure, ASHRAE 2017 ch. 1 eqs. 5-6 (psychrolib
    GetSatVapPres: ice branch at or below the 0.01 C triple point)."""
    t_k = np.asarray(t_c, dtype=float) + 273.15
    ln_ice = (-5.6745359e3 / t_k + 6.3925247 - 9.677843e-3 * t_k + 6.2215701e-7 * t_k**2
              + 2.0747825e-9 * t_k**3 - 9.484024e-13 * t_k**4 + 4.1635019 * np.log(t_k))
    ln_liq = (-5.8002206e3 / t_k + 1.3914993 - 4.8640239e-2 * t_k + 4.1764768e-5 * t_k**2
              - 1.4452093e-8 * t_k**3 + 6.5459673 * np.log(t_k))
    return np.exp(np.where(t_k - 273.15 <= 0.01, ln_ice, ln_liq))


def hum_ratio_from_vap_pres(p_v_pa, p_pa):
    """ASHRAE 2017 ch. 1 eq. 20. kg water / kg dry air."""
    return np.maximum(0.621945 * p_v_pa / (p_pa - p_v_pa), MIN_HUM_RATIO)


def hum_ratio_from_rh(t_db_c, rh_frac, p_pa):
    return hum_ratio_from_vap_pres(rh_frac * sat_vap_pres_pa(t_db_c), p_pa)


def hum_ratio_from_t_wb(t_db_c, t_wb_c, p_pa):
    """ASHRAE 2017 ch. 1 eqs. 33/35 (psychrolib GetHumRatioFromTWetBulb)."""
    w_s = hum_ratio_from_vap_pres(sat_vap_pres_pa(t_wb_c), p_pa)
    w_liq = ((2501.0 - 2.326 * t_wb_c) * w_s - 1.006 * (t_db_c - t_wb_c)) / (2501.0 + 1.86 * t_db_c - 4.186 * t_wb_c)
    w_ice = ((2830.0 - 0.24 * t_wb_c) * w_s - 1.006 * (t_db_c - t_wb_c)) / (2830.0 + 1.86 * t_db_c - 2.1 * t_wb_c)
    return np.maximum(np.where(t_wb_c >= 0.0, w_liq, w_ice), MIN_HUM_RATIO)


def t_wb_from_hum_ratio(t_db_c, w, p_pa, n_iter=24):
    """Thermodynamic wet bulb by bisection, like psychrolib GetTWetBulbFromHumRatio.
    Bracket [t_db - 60, t_db] (W(t_wb) is monotonic) -> width 60/2^24 = 4e-6 K."""
    t_db_c = np.asarray(t_db_c, dtype=float)
    w = np.maximum(w, MIN_HUM_RATIO)
    lo, hi = t_db_c - 60.0, t_db_c.copy()
    for _ in range(n_iter):
        mid = 0.5 * (lo + hi)
        too_wet = hum_ratio_from_t_wb(t_db_c, mid, p_pa) > w
        hi = np.where(too_wet, mid, hi)
        lo = np.where(too_wet, lo, mid)
    return 0.5 * (lo + hi)


def t_wb_from_rh(t_db_c, rh_frac, p_pa):
    return t_wb_from_hum_ratio(t_db_c, hum_ratio_from_rh(t_db_c, rh_frac, p_pa), p_pa)


def moist_air_density_kg_m3(t_db_c, w, p_pa):
    """ASHRAE 2017 ch. 1 eqs. 26 and 11 (psychrolib GetMoistAirDensity): (1 + W) / v."""
    v_m3_kg = R_DA_J_KG_K * (np.asarray(t_db_c) + 273.15) * (1 + 1.607858 * w) / p_pa
    return (1 + w) / v_m3_kg


def t_db_from_t_wb_and_w(t_wb_c, w, p_pa):
    """Dry bulb on a constant-wet-bulb line at humidity ratio w: ASHRAE 2017 ch. 1 eq. 35 (liquid
    water, t_wb >= 0) solved for t_db. Used for the adiabatic (DEC) process."""
    w_s = hum_ratio_from_vap_pres(sat_vap_pres_pa(t_wb_c), p_pa)
    return ((2501.0 - 2.326 * t_wb_c) * w_s + 1.006 * t_wb_c - w * (2501.0 - 4.186 * t_wb_c)) / (1.006 + 1.86 * w)


def cp_moist_j_kg_k(w):
    """Moist air c_p per kg dry air, from ASHRAE 2017 ch. 1 eq. 32 (h = 1.006 t + W (2501 + 1.86 t))."""
    return 1006.0 + 1860.0 * w


# --- Design A: outside-air economizer + direct evaporative cooling ----------------------------

def t_allow_max_c(elevation_m, t_allow_sea_c, derate_k_per_m, derate_above_m):
    """ASHRAE 2015 Table 2.1 note e: maximum allowable inlet dry bulb, derated with elevation."""
    return t_allow_sea_c - np.maximum(np.asarray(elevation_m, dtype=float) - derate_above_m, 0.0) * derate_k_per_m


def design_a(t_db_c, rh_pct, elevation_m, *, q_it_kw, t_sup_c, t_allow_sea_c, derate_k_per_m, derate_above_m,
             dt_server_k, eps_dec, dp_max_c, cop_trim, coc):
    """Hourly Design A. Inputs broadcast: (hours,) with scalar elevation, or (sites, hours) with (sites, 1).

    Each hour:
      t_lim = min(t_sup, derated allowable max).
      t_db <= t_lim: economizer (mix with return air), no water.
      t_db >  t_lim: DEC along the constant-wet-bulb line; evaporate just enough to reach t_lim, at most
        to t_db - eps (t_db - t_wb), and never past the dew-point limit dp_max (ASHRAE A1 allowable).
        Whatever cooling is left is mechanical trim (sensible only, COP cop_trim).
      Air flow: m_da = Q_IT / (c_p dT_server). Evaporation = m_da (w_out - w_in). Bleed = E / (COC - 1).
    Not modeled: winter humidification, latent (dehumidification) trim, fan heat (fans are milestone 4).
    """
    p_pa = pressure_from_elevation_m(elevation_m)
    t_db_c = np.asarray(t_db_c, dtype=float)
    w_in = hum_ratio_from_rh(t_db_c, np.asarray(rh_pct) / 100.0, p_pa)
    t_wb_c = t_wb_from_hum_ratio(t_db_c, w_in, p_pa)
    t_lim_c = np.minimum(t_sup_c, t_allow_max_c(elevation_m, t_allow_sea_c, derate_k_per_m, derate_above_m))
    cp = cp_moist_j_kg_k(w_in)
    m_da_kg_s = q_it_kw * 1e3 / (cp * dt_server_k)

    dec_on = t_db_c > t_lim_c
    t_target_c = np.maximum(t_lim_c, t_db_c - eps_dec * (t_db_c - t_wb_c))
    w_max = hum_ratio_from_vap_pres(sat_vap_pres_pa(dp_max_c), p_pa) if np.isfinite(dp_max_c) else np.inf
    w_out = np.minimum(hum_ratio_from_t_wb(t_target_c, t_wb_c, p_pa), np.maximum(w_in, w_max))
    w_out = np.where(dec_on, np.maximum(w_out, w_in), w_in)
    t_out_c = np.where(dec_on, t_db_from_t_wb_and_w(t_wb_c, w_out, p_pa), t_lim_c)
    trim_k = np.where(dec_on, np.maximum(t_out_c - t_lim_c, 0.0), 0.0)

    evap_kg_s = m_da_kg_s * (w_out - w_in)
    bleed_kg_s = evap_kg_s / (coc - 1.0)
    return {
        "evap_kg_s": evap_kg_s, "bleed_kg_s": bleed_kg_s, "withdrawal_kg_s": evap_kg_s + bleed_kg_s,
        "trim_kw_e": m_da_kg_s * cp * trim_k / 1e3 / cop_trim,
        "water_on": evap_kg_s > 1e-9, "trim_on": trim_k > 0.05,
        "humid_on": w_in > w_max,  # outdoor air above the dew-point limit (would need dehumidification)
        "t_lim_c": t_lim_c * np.ones_like(t_db_c), "t_out_c": t_out_c, "t_wb_c": t_wb_c,
        "m_da_kg_s": m_da_kg_s, "w_in": w_in, "w_out": w_out,
    }


def annual(h, q_it_kw, axis=-1):
    """Annual totals from hourly design output (1 h steps; 1 kg water = 1 L)."""
    n_h = h["evap_kg_s"].shape[axis]
    it_kwh = q_it_kw * n_h
    withdrawal_l = h["withdrawal_kg_s"].sum(axis) * 3600.0
    return {"withdrawal_m3": withdrawal_l / 1e3, "consumption_m3": h["evap_kg_s"].sum(axis) * 3.6,
            "wue_l_kwh": withdrawal_l / it_kwh, "water_hours": h["water_on"].sum(axis),
            "trim_hours": h["trim_on"].sum(axis), "humid_hours": h["humid_on"].sum(axis),
            "trim_mwh_e": h["trim_kw_e"].sum(axis) / 1e3}


def run_sites_design_a(out_csv="results/design_a_sites.csv"):
    """Design A at the detailed sites: every year at defaults, plus one-at-a-time sweeps on 2024."""
    import pandas as pd

    import weather
    from assumptions import DESIGN_A_KW, DP_MAX_C, DT_SERVER_K, EPS_DEC, T_SUP_C

    sweeps = {"t_sup_c": np.arange(T_SUP_C["range"][0], T_SUP_C["range"][1] + 0.5, 1.0),
              "dp_max_c": [15.0, 17.0, 21.0, 24.0, np.inf],  # 15 recommended, 17 A1, 21 A2, 24 A3/A4, inf = no limit
              "eps_dec": list(EPS_DEC["range"]), "dt_server_k": list(DT_SERVER_K["range"])}
    rows = []
    for name, df in weather.detailed_sites().items():
        z_m = df.attrs["elevation_m"]
        cases = [(str(y), "default", np.nan, {}) for y in sorted(set(df.index.year))]
        cases += [("2024", k, v, {k: v}) for k, vals in sweeps.items() for v in vals]
        for year, param, value, over in cases:
            d = df.loc[year]
            h = design_a(d.t_db_c.to_numpy(), d.rh_pct.to_numpy(), z_m, **{**DESIGN_A_KW, **over})
            a = annual(h, DESIGN_A_KW["q_it_kw"])
            rows.append({"site": name, "elevation_m": z_m, "year": int(year), "param": param, "value": value,
                         "t_lim_c": float(h["t_lim_c"].flat[0]), **{k: float(v) for k, v in a.items()}})
    out = pd.DataFrame(rows)
    out.to_csv(out_csv, index=False, float_format="%.6g")
    print(f"Wrote {out_csv}")
    return out


if __name__ == "__main__":
    run_sites_design_a()
