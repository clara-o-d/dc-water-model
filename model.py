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


def _air_state(t_db_c, rh_pct, elevation_m):
    p_pa = pressure_from_elevation_m(elevation_m)
    t_db_c = np.asarray(t_db_c, dtype=float)
    w_in = hum_ratio_from_rh(t_db_c, np.asarray(rh_pct) / 100.0, p_pa)
    return p_pa, t_db_c, w_in, t_wb_from_hum_ratio(t_db_c, w_in, p_pa)


def _dec(t_db_c, t_wb_c, w_in, t_lim_c, eps_dec, w_max, p_pa):
    """Direct evaporative cooling along the constant-wet-bulb line, only enough to reach t_lim.
    Limited by effectiveness (t_db - eps (t_db - t_wb)) and humidity ratio w_max. Returns on, w_out, t_out, trim_k."""
    on = t_db_c > t_lim_c
    t_target_c = np.maximum(t_lim_c, t_db_c - eps_dec * (t_db_c - t_wb_c))
    w_out = np.minimum(hum_ratio_from_t_wb(t_target_c, t_wb_c, p_pa), np.maximum(w_in, w_max))
    w_out = np.where(on, np.maximum(w_out, w_in), w_in)
    t_out_c = np.where(on, t_db_from_t_wb_and_w(t_wb_c, w_out, p_pa), t_lim_c)
    trim_k = np.where(on, np.maximum(t_out_c - t_lim_c, 0.0), 0.0)
    return on, w_out, t_out_c, trim_k


CFM_PER_M3_S = 2118.88  # 1 m3/s in ft3/min
GPM_M3_S = 6.309020e-5   # 1 US gpm in m3/s
HP_KW = 0.745700         # 1 hp in kW
RHO_WATER_KG_M3 = 998.0  # liquid water near 20 C


def fan_kw(m_da_kg_s, t_sup_c, p_pa, w_per_cfm):
    """Data-hall fan power for a fixed dry-air mass flow (same ducting at every site).
    Sea-level power = w_per_cfm x volumetric flow at sea-level density (dry air at t_sup). Fan laws at fixed m:
    V ~ 1/rho, dP ~ rho V^2 ~ m^2/rho, so P = dP V ~ m^3/rho^2. At fixed temperature rho ~ p, hence
    P = P_sea (p_sea / p)^2."""
    rho_sea = P_SEA_LEVEL_PA / (R_DA_J_KG_K * (t_sup_c + 273.15))  # ponytail: dry air; humidity changes rho <1%
    return w_per_cfm * CFM_PER_M3_S / 1e3 * m_da_kg_s / rho_sea * (P_SEA_LEVEL_PA / p_pa) ** 2


def design_a(t_db_c, rh_pct, elevation_m, *, q_it_kw, t_sup_c, t_allow_sea_c, derate_k_per_m, derate_above_m,
             dt_server_k, eps_dec, dp_max_c, cop_trim, coc, w_per_cfm):
    """Hourly Design A. Inputs broadcast: (hours,) with scalar elevation, or (sites, hours) with (sites, 1).

    Each hour:
      t_lim = min(t_sup, derated allowable max).
      t_db <= t_lim: economizer (mix with return air), no water.
      t_db >  t_lim: DEC along the constant-wet-bulb line; evaporate just enough to reach t_lim, at most
        to t_db - eps (t_db - t_wb), and never past the dew-point limit dp_max (ASHRAE A1 allowable).
        Whatever cooling is left is mechanical trim (sensible only, COP cop_trim).
      Air flow: m_da = Q_IT / (c_p dT_server). Evaporation = m_da (w_out - w_in). Bleed = E / (COC - 1).
      Fans: power from fan_kw (rises as (p_sea/p)^2). Fan heat warms the supply air by dT_fan = P_fan/(m c_p),
        so the economizer/DEC must deliver t_lim - dT_fan.
    Not modeled: winter humidification, latent (dehumidification) trim.
    """
    p_pa, t_db_c, w_in, t_wb_c = _air_state(t_db_c, rh_pct, elevation_m)
    t_lim_c = np.minimum(t_sup_c, t_allow_max_c(elevation_m, t_allow_sea_c, derate_k_per_m, derate_above_m))
    cp = cp_moist_j_kg_k(w_in)
    m_da_kg_s = q_it_kw * 1e3 / (cp * dt_server_k)
    fan_kw_e = fan_kw(m_da_kg_s, t_lim_c, p_pa, w_per_cfm)
    t_ctrl_c = t_lim_c - fan_kw_e * 1e3 / (m_da_kg_s * cp)   # air leaving economizer/DEC, before fan heat

    w_max = hum_ratio_from_vap_pres(sat_vap_pres_pa(dp_max_c), p_pa) if np.isfinite(dp_max_c) else np.inf
    dec_on, w_out, t_out_c, trim_k = _dec(t_db_c, t_wb_c, w_in, t_ctrl_c, eps_dec, w_max, p_pa)

    evap_kg_s = m_da_kg_s * (w_out - w_in)
    bleed_kg_s = evap_kg_s / (coc - 1.0)
    return {
        "evap_kg_s": evap_kg_s, "bleed_kg_s": bleed_kg_s, "withdrawal_kg_s": evap_kg_s + bleed_kg_s,
        "consumption_kg_s": evap_kg_s, "trim_kw_e": m_da_kg_s * cp * trim_k / 1e3 / cop_trim,
        "fan_kw_e": fan_kw_e * np.ones_like(t_db_c), "econ_on": ~dec_on,
        "pump_kw_e": np.zeros_like(t_db_c), "hr_fan_kw_e": np.zeros_like(t_db_c),  # DEC pad pump not modeled
        "water_on": evap_kg_s > 1e-9, "trim_on": trim_k > 0.05,
        "humid_on": w_in > w_max,  # outdoor air above the dew-point limit (would need dehumidification)
        "t_lim_c": t_lim_c * np.ones_like(t_db_c), "t_out_c": t_out_c, "t_wb_c": t_wb_c,
        "m_da_kg_s": m_da_kg_s, "w_in": w_in, "w_out": w_out,
    }


# --- Design B: chilled water + open cooling tower + waterside economizer -----------------------

def enthalpy_j_kg(t_db_c, w):
    """Moist air enthalpy per kg dry air, ASHRAE 2017 ch. 1 eq. 32 (J/kg)."""
    return 1006.0 * t_db_c + w * (2501e3 + 1860.0 * t_db_c)


def tower_evap_per_heat_kg_j(t_db_c, t_wb_c, p_pa, *, l_over_g, range_k, cp_water_j_kg_k, t_makeup_c, t_min_c,
                             n_iter=30):
    """Water evaporated per joule rejected, Leung & Moore heat balance as used by USGS (Diehl et al. 2013,
    SIR 2013-5188, p. 24 eq. 8): L_mu = Q / [(H_a2 - H_a1)/(w2 - w1) - h_mu], exit air saturated.
    Per kg dry air the air gains Q/G = (L/G) c_p range (+ the makeup water's enthalpy), so the saturated exit
    temperature t2 solves  H_sat(t2) - H_a1 - h_mu (w_sat(t2) - w1) = (L/G) c_p range.
    Winter: wet and dry bulb floored at t_min (USGS p. 25: 35 F, tower fill kept above freezing).
    Returns kg/J; f_latent equivalent = this x h_fg."""
    t_db_c = np.maximum(t_db_c, t_min_c)
    t_wb_c = np.minimum(np.maximum(t_wb_c, t_min_c), t_db_c)
    w1 = hum_ratio_from_t_wb(t_db_c, t_wb_c, p_pa)
    h1 = enthalpy_j_kg(t_db_c, w1)
    h_mu = cp_water_j_kg_k * t_makeup_c
    q_per_g = l_over_g * cp_water_j_kg_k * range_k
    lo, hi = np.array(t_wb_c, dtype=float), t_wb_c + 40.0  # saturated exit lies above inlet wet bulb
    for _ in range(n_iter):  # bisection: residual rises monotonically with t2
        mid = 0.5 * (lo + hi)
        w2 = hum_ratio_from_vap_pres(sat_vap_pres_pa(mid), p_pa)
        too_hot = enthalpy_j_kg(mid, w2) - h1 - h_mu * (w2 - w1) > q_per_g
        hi, lo = np.where(too_hot, mid, hi), np.where(too_hot, lo, mid)
    w2 = hum_ratio_from_vap_pres(sat_vap_pres_pa(0.5 * (lo + hi)), p_pa)
    return np.maximum(w2 - w1, 0.0) / q_per_g


def yorkcalc_approach_k(t_wb_c, range_k, lg_ratio, c):
    """EnergyPlus YorkCalc tower approach (outlet water - inlet wet bulb, K), 27-term polynomial in Twb, Tr, LGratio.
    Coefficient order: for LG^0, LG^1, LG^2: for Tr^0, Tr^1, Tr^2: for Twb^0, Twb^1, Twb^2. Twb held to the valid range."""
    t = np.clip(t_wb_c, -34.4, 26.7)
    out = 0.0
    for k in range(3):
        for j in range(3):
            for i in range(3):
                out = out + c[9 * k + 3 * j + i] * t**i * range_k**j * lg_ratio**k
    return out


def tower_design_water_ratio(c, t_wb_design_c, range_k, approach_k):
    """Water flow ratio at full fan that reproduces the design approach (EnergyPlus reference-flow calibration)."""
    lo, hi = 0.1, 5.0  # approach rises with L/G
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        hi, lo = (mid, lo) if yorkcalc_approach_k(t_wb_design_c, range_k, mid, c) > approach_k else (hi, mid)
    return 0.5 * (lo + hi)


def tower_fan_power_ratio(t_wb_c, range_k, t_target_c, *, c, fr_water, fr_air_min, frac_free_conv, n_iter=30):
    """EnergyPlus CoolingTower:VariableSpeed control: full fan if it cannot reach the setpoint; fan off if free
    convection (frac_free_conv of full-fan cooling) suffices; cycle at minimum speed; otherwise find the air flow
    ratio whose YorkCalc approach meets the setpoint. Fan power ratio = FanPLR x FR_air^3. Returns (fr_air, ratio)."""
    app = lambda fr: yorkcalc_approach_k(t_wb_c, range_k, fr_water / fr, c)
    t_max = t_wb_c + app(1.0)
    full = t_max >= t_target_c
    t_in = np.where(full, t_max, t_target_c) + range_k
    t_off = t_in - frac_free_conv * (t_in - t_max)
    off = ~full & (t_off <= t_target_c)
    t_min = t_wb_c + app(fr_air_min)
    cyc = ~full & ~off & (t_min <= t_target_c)
    plr = np.where(cyc, (t_off - t_target_c) / np.where(cyc, t_off - t_min, 1.0), 0.0)
    lo, hi = np.full_like(t_max, fr_air_min), np.ones_like(t_max)
    for _ in range(n_iter):  # approach falls as air flow rises
        mid = 0.5 * (lo + hi)
        warm = t_wb_c + app(mid) > t_target_c
        lo, hi = np.where(warm, mid, lo), np.where(warm, hi, mid)
    fr_mod = 0.5 * (lo + hi)
    fr = np.where(full, 1.0, np.where(off, frac_free_conv, np.where(cyc, fr_air_min, fr_mod)))
    ratio = np.where(full, 1.0, np.where(off, 0.0, np.where(cyc, plr * fr_air_min**3, fr_mod**3)))
    return fr, ratio


def chiller_cop(t_wb_c, *, t_chws_c, approach_tower_k, range_cond_k, eta_carnot, lift_min_k, lift_max_k):
    """COP = eta T_chws / lift, lift = (t_wb + tower approach + condenser range) - t_chws, clamped to the code range.
    eta is calibrated so the code-minimum centrifugal chiller gives its rated COP at AHRI 550/590 conditions."""
    lift_k = np.clip(t_wb_c + approach_tower_k + range_cond_k - t_chws_c, lift_min_k, lift_max_k)
    return eta_carnot * (t_chws_c + 273.15) / lift_k


def design_b(t_db_c, rh_pct, elevation_m, *, q_it_kw, t_chws_c, approach_tower_k, approach_hx_k, range_cond_k,
             range_tower_k, eta_carnot, lift_min_k, lift_max_k, h_fg_j_kg, cp_water_j_kg_k, drift_frac, coc,
             t_sup_c, dt_server_k, w_per_cfm, l_over_g, t_makeup_c, t_tower_min_c, chw_pump_w_gpm, cw_pump_w_gpm,
             econ_pump_add_w_gpm, dt_chw_k, dt_cw_k, tower_gpm_per_hp, yorkcalc, t_wb_tower_design_c, fr_air_min,
             frac_free_conv, f_latent=None):
    """Hourly Design B. Free cooling when t_wb + YorkCalc full-fan approach + HX approach <= t_chws (all-or-nothing).
    Data-hall (CRAH) fans as in Design A (fan_kw, same air flow); their heat goes to the chilled water.
    Heat rejected Q_rej = (Q_IT + P_fan)(1 + 1/COP) when the chiller runs, else Q_IT + P_fan.
    E = Q_rej x tower_evap_per_heat_kg_j (Leung & Moore, wet bulb and elevation dependent), or Q_rej f_latent / h_fg
    when a fixed f_latent is given (sensitivity / old behavior); drift = drift_frac x circulating flow (Q_rej / (c_p range));
    B = E / (COC - 1) - drift; withdrawal = E + B + drift; consumption = E + drift.
    Pumps (90.1 Appendix G baseline): chilled water W/gpm x flow at dt_chw, condenser water W/gpm x flow at dt_cw,
    +econ_pump_add_w_gpm on both in economizer hours; condenser flow constant at the site's peak-hour design flow.
    Tower fan: design power = code-minimum gpm/hp at design flow, scaled (p_sea/p)^2 at altitude. Chiller hours: full
    speed (lowest condenser water, as the COP model assumes). Economizer hours: variable speed to hold the tower
    outlet at t_chws - HX approach (EnergyPlus YorkCalc model, tower_fan_power_ratio).
    Condenser flow is sized for the peak hour, Q_load (1 + 1/min COP); range then scales with Q_rej. The design tower
    approach (rating point) calibrates YorkCalc's water flow ratio and sets the chiller lift.
    ponytail: evaporation per unit heat stays at the design L/G (slower fans would evaporate a bit less).
    """
    p_pa, t_db_c, w_in, t_wb_c = _air_state(t_db_c, rh_pct, elevation_m)
    cop = chiller_cop(t_wb_c, t_chws_c=t_chws_c, approach_tower_k=approach_tower_k, range_cond_k=range_cond_k,
                      eta_carnot=eta_carnot, lift_min_k=lift_min_k, lift_max_k=lift_max_k)
    fan_kw_e = fan_kw(q_it_kw * 1e3 / (cp_moist_j_kg_k(0.0) * dt_server_k), t_sup_c, p_pa, w_per_cfm)
    q_load_kw = q_it_kw + fan_kw_e
    q_rej_design_w = q_load_kw * 1e3 * (1.0 + 1.0 / np.min(cop, axis=-1, keepdims=True))
    fr_w = tower_design_water_ratio(yorkcalc, t_wb_tower_design_c, range_tower_k, approach_tower_k)
    t_free_c = t_wb_c + yorkcalc_approach_k(t_wb_c, range_tower_k * q_load_kw * 1e3 / q_rej_design_w, fr_w, yorkcalc)
    free = t_free_c + approach_hx_k <= t_chws_c
    chiller_kw_e = np.where(free, 0.0, q_load_kw / cop)
    q_rej_w = (q_load_kw + chiller_kw_e) * 1e3
    if f_latent is None:
        evap_kg_s = q_rej_w * tower_evap_per_heat_kg_j(
            t_db_c, t_wb_c, p_pa, l_over_g=l_over_g, range_k=range_tower_k, cp_water_j_kg_k=cp_water_j_kg_k,
            t_makeup_c=t_makeup_c, t_min_c=t_tower_min_c)
    else:
        evap_kg_s = q_rej_w * f_latent / h_fg_j_kg
    drift_kg_s = drift_frac * q_rej_w / (cp_water_j_kg_k * range_tower_k)
    bleed_kg_s = np.maximum(evap_kg_s / (coc - 1.0) - drift_kg_s, 0.0)
    gpm_chw = q_load_kw * 1e3 / (RHO_WATER_KG_M3 * cp_water_j_kg_k * dt_chw_k) / GPM_M3_S
    gpm_cw = q_rej_design_w / (RHO_WATER_KG_M3 * cp_water_j_kg_k * dt_cw_k) / GPM_M3_S
    add = np.where(free, econ_pump_add_w_gpm, 0.0)
    pump_kw_e = (gpm_chw * (chw_pump_w_gpm + add) + gpm_cw * (cw_pump_w_gpm + add)) / 1e3
    _, fan_ratio = tower_fan_power_ratio(t_wb_c, range_tower_k * q_rej_w / q_rej_design_w,
                                         np.where(free, t_chws_c - approach_hx_k, -np.inf), c=yorkcalc,
                                         fr_water=fr_w, fr_air_min=fr_air_min, frac_free_conv=frac_free_conv)
    hr_fan_kw_e = gpm_cw / tower_gpm_per_hp * HP_KW * (P_SEA_LEVEL_PA / p_pa) ** 2 * fan_ratio
    return {"evap_kg_s": evap_kg_s, "drift_kg_s": drift_kg_s, "bleed_kg_s": bleed_kg_s,
            "pump_kw_e": pump_kw_e, "hr_fan_kw_e": hr_fan_kw_e,
            "withdrawal_kg_s": evap_kg_s + bleed_kg_s + drift_kg_s, "consumption_kg_s": evap_kg_s + drift_kg_s,
            "trim_kw_e": chiller_kw_e, "fan_kw_e": fan_kw_e * np.ones_like(cop), "econ_on": free,
            "water_on": evap_kg_s > 1e-9, "trim_on": ~free,
            "humid_on": np.zeros_like(free), "t_wb_c": t_wb_c, "cop": cop, "q_rej_kw": q_rej_w / 1e3}


# --- Design C: closed liquid loop, dry cooler + adiabatic pre-cooling -------------------------

def design_c(t_db_c, rh_pct, elevation_m, *, q_it_kw, t_coolant_c, approach_dry_k, dt_air_k, eps_dec, cop_trim, coc,
             fw_pump_w_gpm, dt_fw_k, dry_gpm_per_hp, cp_water_j_kg_k):
    """Hourly Design C. Dry only when t_db + approach <= t_coolant. Otherwise pre-cool the dry-cooler inlet air with
    adiabatic pads (DEC, as in A, no dew-point limit: this air never reaches the servers) down to t_coolant - approach.
    Air flow m_da = Q_IT / (c_p dT_air). Any shortfall -> mechanical trim at cop_trim (counted as trim hours).
    Facility-water pump: W/gpm x flow at dt_fw. Dry-cooler fans: design power = code-minimum gpm/hp, scaled
    (p_sea/p)^2 at altitude. Single-speed fan cycling (EnergyPlus FluidCooler): with fixed flows and UA the crossflow
    effectiveness is constant, so full-fan capacity = Q_IT (t_w,in - t_db)/(dt_fw + approach) and the run fraction is
    Q_IT / capacity (1 whenever adiabatic assist is on).
    ponytail: 100% of IT heat to liquid (no residual air-cooled load, so no data-hall fans); trim reuses the CRAC COP.
    """
    p_pa, t_db_c, w_in, t_wb_c = _air_state(t_db_c, rh_pct, elevation_m)
    t_air_req_c = t_coolant_c - approach_dry_k
    cp = cp_moist_j_kg_k(w_in)
    m_da_kg_s = q_it_kw * 1e3 / (cp * dt_air_k)
    wet_on, w_out, t_out_c, trim_k = _dec(t_db_c, t_wb_c, w_in, t_air_req_c, eps_dec, np.inf, p_pa)
    evap_kg_s = m_da_kg_s * (w_out - w_in)
    bleed_kg_s = evap_kg_s / (coc - 1.0)
    gpm_fw = q_it_kw * 1e3 / (RHO_WATER_KG_M3 * cp_water_j_kg_k * dt_fw_k) / GPM_M3_S
    ones = np.ones_like(t_out_c)
    eps_req = max(dt_air_k, dt_fw_k) / (dt_fw_k + approach_dry_k)  # the fluid with the larger dT has C_min
    assert eps_req < 1.0, "dry cooler: air cannot leave hotter than the water enters (dT_air < range + approach)"
    run_frac = np.where(wet_on, 1.0,
                        np.clip((dt_fw_k + approach_dry_k) / np.maximum(t_coolant_c + dt_fw_k - t_db_c, 1e-9), 0, 1))
    return {"evap_kg_s": evap_kg_s, "bleed_kg_s": bleed_kg_s, "withdrawal_kg_s": evap_kg_s + bleed_kg_s,
            "consumption_kg_s": evap_kg_s, "trim_kw_e": m_da_kg_s * cp * trim_k / 1e3 / cop_trim,
            "fan_kw_e": np.zeros_like(t_out_c), "econ_on": ~wet_on,
            "pump_kw_e": gpm_fw * fw_pump_w_gpm / 1e3 * ones,
            "hr_fan_kw_e": gpm_fw / dry_gpm_per_hp * HP_KW * (P_SEA_LEVEL_PA / p_pa) ** 2 * run_frac,
            "water_on": evap_kg_s > 1e-9, "trim_on": trim_k > 0.05, "humid_on": np.zeros_like(wet_on),
            "t_wb_c": t_wb_c, "t_out_c": t_out_c, "m_da_kg_s": m_da_kg_s}


# --- Cycles of concentration --------------------------------------------------------------------

def coc_from_quality(supply, limits, cap):
    """COC = min(cap, limit_i / supply_i) over constituents present in both dicts (mg/L or uS/cm).
    Returns (coc, limiting constituent name)."""
    ratios = {k: limits[k] / v for k, v in supply.items() if k in limits and v and v > 0}
    k_min = min(ratios, key=ratios.get)
    return (cap, "cap") if ratios[k_min] >= cap else (ratios[k_min], k_min)


def coc_treated(supply, limits, cap, *, soften, acid, soft_residual, alk_target, so4_per_alk, silica_limit):
    """COC with treated makeup. Softening: Ca hardness -> soft_residual (mg/L as CaCO3); nothing else changes.
    Sulfuric acid: holds circulating alkalinity at alk_target, so alkalinity stops limiting, but every mg/L of
    alkalinity neutralized adds so4_per_alk mg/L sulfate. Circulating sulfate at COC n:
      n SO4 + so4_per_alk max(n Alk - alk_target, 0) <= limit  ->  n <= min(L/SO4, (L + k At)/(SO4 + k Alk)).
    Silica limit may be changed (stays 150 below pH 7.5). Returns (coc, limiting constituent)."""
    q = dict(supply)
    lim = {**limits, "silica_mg_l": silica_limit}
    if soften and "ca_hardness_mg_l_caco3" in q:
        q["ca_hardness_mg_l_caco3"] = soft_residual
    ratios = {k: lim[k] / v for k, v in q.items() if k in lim and v and v > 0}
    if acid and "alkalinity_mg_l_caco3" in q:
        alk = q["alkalinity_mg_l_caco3"]
        ratios.pop("alkalinity_mg_l_caco3", None)
        if "sulfate_mg_l" in q:
            l_so4, so4 = lim["sulfate_mg_l"], q["sulfate_mg_l"]
            ratios["sulfate_mg_l"] = min(l_so4 / so4, (l_so4 + so4_per_alk * alk_target) / (so4 + so4_per_alk * alk))
    k_min = min(ratios, key=ratios.get)
    return (cap, "cap") if ratios[k_min] >= cap else (ratios[k_min], k_min)


def coc_scale_untreated(supply, k_caco3, k_caso4):
    """UFM 3-230-13 untreated scale limits (Eqs. 5-5, 5-7): COC = sqrt(K / (makeup_1 makeup_2)).
    supply needs ca_hardness_mg_l_caco3 plus alkalinity_mg_l_caco3 and/or sulfate_mg_l. Returns {name: coc}."""
    ca = supply["ca_hardness_mg_l_caco3"]
    out = {}
    if "alkalinity_mg_l_caco3" in supply:
        out["calcite_ufm"] = (k_caco3 / (supply["alkalinity_mg_l_caco3"] * ca)) ** 0.5
    if "sulfate_mg_l" in supply:
        out["caso4_ufm"] = (k_caso4 / (supply["sulfate_mg_l"] * ca)) ** 0.5
    return out


def run_treatment(out_csv="results/coc_treatment.csv"):
    """COC and Design B withdrawal per site and supply for untreated, softened, acid-fed and both (2024 defaults).
    Tower evaporation does not depend on COC, so withdrawal = E COC/(COC - 1) with E from summary.csv."""
    import pandas as pd

    import assumptions as a

    limits = {k: v["value"] for k, v in a.COC_LIMITS.items()}
    tkw = dict(soft_residual=a.SOFT_RESIDUAL_MG_L_CACO3["value"], alk_target=a.ACID_ALK_TARGET_MG_L["value"],
               so4_per_alk=a.SO4_PER_ALK["value"], silica_limit=a.SILICA_TREATED_MG_L["value"])
    summ = pd.read_csv("results/summary.csv")
    rows = []
    for site, supplies in a.WATER_QUALITY.items():
        for sup, d in supplies.items():
            q = {k: v["value"] for k, v in d["quality"].items()}
            if "ca_hardness_mg_l_caco3" not in q and "calcium_mg_l" in q:
                q["ca_hardness_mg_l_caco3"] = q["calcium_mg_l"] * a.CA_TO_CACO3
            r = summ[(summ.site == site) & (summ.supply == sup)].set_index("design")
            for name, soften, acid in (("no_inhibitor", False, False), ("none", False, False),
                                       ("soften", True, False), ("acid", False, True), ("soften+acid", True, True)):
                coc, limit = coc_treated(q, limits, a.COC_CAP["value"], soften=soften, acid=acid, **tkw)
                if name == "no_inhibitor":  # GSA limits plus UFM untreated calcite and CaSO4 limits
                    ufm = coc_scale_untreated(q, a.UFM_CACO3_K["value"], a.UFM_CASO4_K["value"])
                    k = min(ufm, key=ufm.get)
                    if ufm[k] < coc:
                        coc, limit = ufm[k], k
                row = {"site": site, "supply": sup, "treatment": name, "coc": coc, "coc_limit": limit}
                for des in "ABC":
                    evap_m3 = r.loc[des, "withdrawal_m3"] * (r.loc[des, "coc"] - 1) / r.loc[des, "coc"]
                    row[f"{des.lower()}_withdrawal_m3"] = evap_m3 * coc / (coc - 1)
                    row[f"{des.lower()}_wue_l_kwh"] = row[f"{des.lower()}_withdrawal_m3"] * 1e3 / (
                        a.Q_IT_KW["value"] * 8784)
                rows.append(row)
    out = pd.DataFrame(rows)
    out.insert(0, "label", "nominal estimate from public data")
    out.to_csv(out_csv, index=False, float_format="%.6g")
    print(f"Wrote {out_csv}")
    return out


def annual(h, q_it_kw, axis=-1):
    """Annual totals from hourly design output (1 h steps; 1 kg water = 1 L)."""
    import assumptions as a

    n_h = h["evap_kg_s"].shape[axis]
    it_kwh = q_it_kw * n_h
    withdrawal_l = h["withdrawal_kg_s"].sum(axis) * 3600.0
    mech_kwh = sum(h[k].sum(axis) for k in ("fan_kw_e", "trim_kw_e", "pump_kw_e", "hr_fan_kw_e"))
    return {"withdrawal_m3": withdrawal_l / 1e3, "consumption_m3": h["consumption_kg_s"].sum(axis) * 3.6,
            "wue_l_kwh": withdrawal_l / it_kwh, "water_hours": h["water_on"].sum(axis),
            "trim_hours": h["trim_on"].sum(axis), "humid_hours": h["humid_on"].sum(axis),
            "trim_mwh_e": h["trim_kw_e"].sum(axis) / 1e3, "fan_mwh_e": h["fan_kw_e"].sum(axis) / 1e3,
            "econ_hours": h["econ_on"].sum(axis),
            "pump_mwh_e": h["pump_kw_e"].sum(axis) / 1e3, "hr_fan_mwh_e": h["hr_fan_kw_e"].sum(axis) / 1e3,
            # mechanical PUE: data-hall fans, compressors, pumps, heat-rejection fans
            "pue_mech": 1.0 + mech_kwh / it_kwh,
            # full PUE: + UPS and distribution losses on the IT path, lighting, one transformer for everything
            "pue_full": (it_kwh / ((1.0 - a.DIST_LOSS_FRAC["value"]) * a.UPS_EFF["value"]) + mech_kwh
                         + it_kwh * a.LIGHT_W_M2["value"] / a.IT_DENSITY_W_M2["value"]) / a.XFMR_EFF["value"] / it_kwh}


def site_supplies():
    """{site: {supply: (coc, limiting constituent, kind)}} from the cited water quality in assumptions.py."""
    from assumptions import CA_TO_CACO3, COC_CAP, COC_LIMITS, WATER_QUALITY

    limits = {k: v["value"] for k, v in COC_LIMITS.items()}
    out = {}
    for site, supplies in WATER_QUALITY.items():
        for name, sup in supplies.items():
            q = {k: v["value"] for k, v in sup["quality"].items()}
            if "ca_hardness_mg_l_caco3" not in q and "calcium_mg_l" in q:
                q["ca_hardness_mg_l_caco3"] = q["calcium_mg_l"] * CA_TO_CACO3
            out.setdefault(site, {})[name] = (*coc_from_quality(q, limits, COC_CAP["value"]), sup["kind"])
    return out


def replenishment(withdrawal_m3, supply_kind, site):
    """AWS Water Positive Methodology (March 2026). Volume of replenishment for Water Positive % = 100:
    V_rep = W_total - W_sustainable - V_reused (p. 3). Recycled supply counts as sustainable (p. 4).
    Basin rule (p. 4): required within the basin if it is water-scarce and withdrawal > 25 Mgal/yr.
    ASSUMPTION: this one facility is AWS's only withdrawal in its basin (AWS applies the threshold to the total)."""
    import assumptions as a

    st = a.SITE_STRESS[site]
    sustainable_m3 = withdrawal_m3 if supply_kind == "recycled" else 0.0
    rep_m3 = max(withdrawal_m3 - sustainable_m3 - a.REUSED_FRAC["value"] * withdrawal_m3, 0.0)
    big = withdrawal_m3 > a.BASIN_THRESHOLD_M3["value"]
    return {"bws_raw": st["bws_raw"], "bws_label": st["label"], "replenish_m3": rep_m3,
            "above_25mgal": big,
            "basin_rep_m3_if_scarce_ge_high": rep_m3 if (big and st["bws_cat"] >= 3) else 0.0,
            "basin_rep_m3_if_scarce_extreme": rep_m3 if (big and st["bws_cat"] == 4) else 0.0}


def vwba_leak_project(target_m3, real_loss_m3, uarl_m3, recoverable_m3, share):
    """Size a utility leak-reduction project to deliver target_m3/yr of volumetric benefit (VWBA 2019 eq. 9:
    VWB = W_baseline - W_with-project = reduction in real losses), and check it against what is recoverable."""
    reduction_m3 = target_m3 / share
    return {"vwb_m3_yr": target_m3, "real_loss_reduction_m3_yr": reduction_m3,
            "pct_of_real_losses": 100.0 * reduction_m3 / real_loss_m3,
            "pct_of_recoverable": 100.0 * reduction_m3 / recoverable_m3,
            "pct_of_technical_max": 100.0 * reduction_m3 / (real_loss_m3 - uarl_m3),  # RL - UARL
            "ili_before": real_loss_m3 / uarl_m3, "ili_after": (real_loss_m3 - reduction_m3) / uarl_m3,
            "feasible": reduction_m3 <= recoverable_m3}


def run_vwba(out_csv="results/vwba_austin_leak.csv"):
    """VWBA example: Austin Water leak reduction sized to each Austin design's AWS replenishment requirement."""
    import pandas as pd

    import assumptions as a

    summ = pd.read_csv("results/summary.csv")
    rows = []
    for r in summ[summ.site == "austin_tx"].itertuples():
        v = vwba_leak_project(r.replenish_m3, a.AUSTIN_REAL_LOSS_M3["value"], a.AUSTIN_UARL_M3["value"],
                              a.AUSTIN_RECOVERABLE_M3["value"], a.VWBA_SHARE["value"])
        rows.append({"site": r.site, "design": r.design, "supply": r.supply, "replenish_m3": r.replenish_m3, **v})
    out = pd.DataFrame(rows)
    out.insert(0, "label", "nominal estimate from public data")
    out.to_csv(out_csv, index=False, float_format="%.6g")
    print(f"Wrote {out_csv}")
    return out


def fan_penalty_pct(elevation_m):
    """% increase in fan power vs. sea level for the same mass flow and ducting: (p_sea/p)^2 - 1."""
    return ((P_SEA_LEVEL_PA / pressure_from_elevation_m(elevation_m)) ** 2 - 1.0) * 100.0


def run_elevation(out_csv="results/elevation_sites.csv"):
    """Elevation penalty at the detailed sites, 2024. Separates pressure from climate:
      actual      = site weather at site pressure (what the site gets)
      sea_level   = same weather at 101.325 kPa (pressure effect removed)
      no_derate   = site pressure, ASHRAE altitude derate switched off (Design A only)
    Design A at the 27 C default and at the 32 C allowable setpoint (where the derate can bind)."""
    import pandas as pd

    import assumptions as a
    import weather

    supplies = site_supplies()
    rows = []
    for site, df in weather.detailed_sites().items():
        z_m = df.attrs["elevation_m"]
        yr = df.loc["2024"]
        t, rh = yr.t_db_c.to_numpy(), yr.rh_pct.to_numpy()
        coc = next(iter(supplies[site].values()))[0]
        cases = []
        for t_sup in (a.T_SUP_C["value"], a.T_ALLOW_MAX_SEA_C["value"]):
            kw = {**a.DESIGN_A_KW, "t_sup_c": t_sup, "coc": coc}
            cases += [("A", t_sup, "actual", design_a, z_m, kw), ("A", t_sup, "sea_level", design_a, 0.0, kw),
                      ("A", t_sup, "no_derate", design_a, z_m, {**kw, "derate_k_per_m": 0.0})]
        for d, fn, kw in (("B", design_b, a.DESIGN_B_KW), ("C", design_c, a.DESIGN_C_KW)):
            kw = {**kw, "coc": coc}
            cases += [(d, np.nan, "actual", fn, z_m, kw), (d, np.nan, "sea_level", fn, 0.0, kw)]
        for d, t_sup, case, fn, z, kw in cases:
            h = fn(t, rh, z, **kw)
            ann = annual(h, kw["q_it_kw"])
            rows.append({"site": site, "elevation_m": z_m, "p_kpa": pressure_from_elevation_m(z_m) / 1e3,
                         "design": d, "t_sup_c": t_sup, "case": case, "coc": coc,
                         **{k: float(v) for k, v in ann.items()}})
    out = pd.DataFrame(rows)
    out.to_csv(out_csv, index=False, float_format="%.6g")
    print(f"Wrote {out_csv}")
    return out


def run_sites(detail_csv="results/sites_detail.csv", summary_csv="results/summary.csv"):
    """Designs A-C at the detailed sites, for every cited water supply.
    Every weather year at defaults, plus one-at-a-time sweeps on 2024. summary.csv = 2024 defaults."""
    import pandas as pd

    import assumptions as a
    import weather

    designs = {"A": (design_a, a.DESIGN_A_KW), "B": (design_b, a.DESIGN_B_KW), "C": (design_c, a.DESIGN_C_KW)}
    sweeps = {
        "A": {"t_sup_c": np.arange(a.T_SUP_C["range"][0], a.T_SUP_C["range"][1] + 0.5, 1.0),
              "dp_max_c": [15.0, 17.0, 21.0, 24.0, np.inf],  # 15 recommended, 17 A1, 21 A2, 24 A3/A4, inf = none
              "eps_dec": list(a.EPS_DEC["range"]), "dt_server_k": list(a.DT_SERVER_K["range"]),
              "w_per_cfm": list(a.FAN_W_PER_CFM["range"])},
        "B": {"t_chws_c": list(a.T_CHWS_C["range"]), "l_over_g": list(a.L_OVER_G["range"]),
              "f_latent": [a.F_LATENT["value"]],
              "approach_tower_k": list(a.APPROACH_TOWER_K["range"]), "approach_hx_k": list(a.APPROACH_HX_K["range"]),
              "drift_frac": list(a.DRIFT_FRAC["range"]), "w_per_cfm": list(a.FAN_W_PER_CFM["range"])},
        "C": {"t_coolant_c": [30.0, 32.0, 35.0, 40.0, 45.0], "dt_air_k": list(a.DT_AIR_DRY_K["range"]),
              "approach_dry_k": list(a.APPROACH_DRY_K["range"]), "eps_dec": list(a.EPS_DEC["range"])},
    }
    supplies = site_supplies()
    rows = []
    for site, df in weather.detailed_sites().items():
        z_m = df.attrs["elevation_m"]
        for d, (fn, kw) in designs.items():
            cases = [(str(y), "default", np.nan, {}) for y in sorted(set(df.index.year))]
            cases += [("2024", k, v, {k: v}) for k, vals in sweeps[d].items() for v in vals]
            cases += [("2024", "coc", c, {"coc": c}) for c in a.COC_SCENARIO["range"]]
            for year, param, value, over in cases:
                yr = df.loc[year]
                h = fn(yr.t_db_c.to_numpy(), yr.rh_pct.to_numpy(), z_m, **{**kw, **over})
                # Water scales with COC only through bleed, so evaluate each supply from one hourly run.
                evap_m3 = h["evap_kg_s"].sum() * 3.6
                extra_m3 = (h["consumption_kg_s"] - h["evap_kg_s"]).sum() * 3.6  # drift (B only)
                ann = annual(h, kw["q_it_kw"])
                it_kwh = kw["q_it_kw"] * len(yr)
                sup_cases = ({"scenario": (over["coc"], "scenario", "scenario")} if param == "coc" else
                             supplies.get(site) or {"no_cited_data": (a.COC_SCENARIO["value"], "scenario", "scenario")})
                for sup, (coc, limit, kind) in sup_cases.items():
                    withdrawal_m3 = evap_m3 * coc / (coc - 1.0)  # E + B (+ drift, B: blowdown = E/(COC-1) - drift)
                    rows.append({"site": site, "elevation_m": z_m, "design": d, "supply": sup, "supply_kind": kind,
                                 "coc": coc, "coc_limit": limit, "year": int(year), "param": param, "value": value,
                                 "withdrawal_m3": withdrawal_m3, "consumption_m3": evap_m3 + extra_m3,
                                 "wue_l_kwh": withdrawal_m3 * 1e3 / it_kwh,
                                 "consumption_l_kwh": (evap_m3 + extra_m3) * 1e3 / it_kwh,
                                 "water_hours": int(ann["water_hours"]), "trim_hours": int(ann["trim_hours"]),
                                 "humid_hours": int(ann["humid_hours"]), "trim_mwh_e": ann["trim_mwh_e"],
                                 "fan_mwh_e": ann["fan_mwh_e"], "pump_mwh_e": ann["pump_mwh_e"],
                                 "hr_fan_mwh_e": ann["hr_fan_mwh_e"], "pue_mech": ann["pue_mech"],
                                 "pue_full": ann["pue_full"],
                                 "fan_penalty_pct": fan_penalty_pct(z_m) if d != "C" else np.nan})
    out = pd.DataFrame(rows)
    out.to_csv(detail_csv, index=False, float_format="%.6g")
    summ = out[(out.year == 2024) & (out.param == "default")].drop(columns=["year", "param", "value"])
    rep = pd.DataFrame([replenishment(r.withdrawal_m3, r.supply_kind, r.site) for r in summ.itertuples()],
                       index=summ.index)
    summ = pd.concat([summ, rep], axis=1)
    summ.insert(0, "label", "nominal estimate from public data")
    summ.to_csv(summary_csv, index=False, float_format="%.6g")
    print(f"Wrote {detail_csv} and {summary_csv}")
    return out


def austin_bill(m):
    """Add monthly utility cost columns (USD) at Austin's published rates. Fixed monthly charges are left out."""
    import assumptions as a

    r = {k: v["value"] for k, v in a.AUSTIN_RATES.items()}
    kgal = 1.0 / (a.GAL_M3 * 1e3)  # 1,000 gal per m3
    water = np.where(m.month.between(7, 10), r["water_peak_usd_kgal"], r["water_offpeak_usd_kgal"]) + r["water_fees_usd_kgal"]
    return m.assign(water_usd=m.withdrawal_m3 * kgal * water,
                    wastewater_usd=(m.withdrawal_m3 - m.consumption_m3) * kgal * r["wastewater_usd_kgal"],
                    energy_usd=m.energy_mwh * 1e3 * r["energy_usd_kwh"], demand_usd=m.peak_kw * r["demand_usd_kw_month"])


def run_austin_monthly(out_csv="results/austin_monthly.csv"):
    """Monthly water, facility energy and peak facility demand at Austin (potable, defaults, every weather year).
    Utility bills need the month (seasonal water rate) and the peak hour (demand charge), which annual totals hide."""
    import pandas as pd

    import assumptions as a
    import weather

    df = weather.detailed_sites()["austin_tx"]
    coc = site_supplies()["austin_tx"]["potable"][0]
    parts = []
    for d, fn, kw in (("A", design_a, a.DESIGN_A_KW), ("B", design_b, a.DESIGN_B_KW), ("C", design_c, a.DESIGN_C_KW)):
        for year, yr in df.groupby(df.index.year):  # year by year, as in run_sites
            h = fn(yr.t_db_c.to_numpy(), yr.rh_pct.to_numpy(), df.attrs["elevation_m"], **{**kw, "coc": coc})
            q = kw["q_it_kw"]
            # same full-PUE chain as annual(), hour by hour
            site_kw = (q / ((1.0 - a.DIST_LOSS_FRAC["value"]) * a.UPS_EFF["value"])
                       + sum(h[k] for k in ("fan_kw_e", "trim_kw_e", "pump_kw_e", "hr_fan_kw_e"))
                       + q * a.LIGHT_W_M2["value"] / a.IT_DENSITY_W_M2["value"]) / a.XFMR_EFF["value"]
            m = pd.DataFrame({"withdrawal_m3": h["withdrawal_kg_s"] * 3.6, "consumption_m3": h["consumption_kg_s"] * 3.6,
                              "energy_mwh": site_kw / 1e3, "peak_kw": site_kw}, index=yr.index.month)
            g = m.groupby(level=0).agg({"withdrawal_m3": "sum", "consumption_m3": "sum", "energy_mwh": "sum",
                                        "peak_kw": "max"}).rename_axis("month").reset_index()
            g.insert(0, "year", year)
            g.insert(0, "design", d)
            parts.append(g)
    out = austin_bill(pd.concat(parts, ignore_index=True))
    out.insert(0, "label", "nominal estimate from public data")
    out.to_csv(out_csv, index=False, float_format="%.8g")
    print(f"Wrote {out_csv}")
    return out


if __name__ == "__main__":
    run_sites()
    run_elevation()
    run_vwba()
    run_treatment()
    run_austin_monthly()
