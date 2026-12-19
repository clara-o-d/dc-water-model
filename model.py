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
