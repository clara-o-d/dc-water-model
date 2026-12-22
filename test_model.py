"""Plain-assert checks. Run: python test_model.py"""

import numpy as np
import psychrolib as psy

import model as m

psy.SetUnitSystem(psy.SI)
P_1600_PA = m.pressure_from_elevation_m(1600.0)


def test_isa_pressure():
    assert abs(P_1600_PA - 83.5e3) < 100, P_1600_PA
    # ASHRAE 2017 HoF ch. 1 Table 1 (standard atmosphere), as quoted in psychrolib's tests
    for z_m, p_pa in [(-500, 107478), (0, 101325), (500, 95461), (1000, 89875), (4000, 61640)]:
        assert abs(m.pressure_from_elevation_m(z_m) - p_pa) < 5, (z_m, m.pressure_from_elevation_m(z_m))


def test_sat_vap_pres_vs_ashrae_table3():
    # ASHRAE 2017 HoF ch. 1 Table 3; ASHRAE states the formula is within 300 ppm
    for t_c, p_pa in [(-20, 103.24), (-5, 401.74), (5, 872.6), (25, 3169.7), (50, 12351.3)]:
        assert abs(m.sat_vap_pres_pa(t_c) / p_pa - 1) < 3e-4, t_c


def test_sea_level_textbook_state():
    # ASHRAE 2017 HoF ch. 1 Example 1: 40 C db, 20 C wb, 101.325 kPa ->
    # W = 0.0065 kg/kg, RH = 14 %, v = 0.896 m3/kg
    w = m.hum_ratio_from_t_wb(40.0, 20.0, 101325.0)
    assert abs(w - 0.0065) < 1e-4, w
    assert abs(w * 101325 / (0.621945 + w) / m.sat_vap_pres_pa(40.0) - 0.14) < 0.01
    v_m3_per_kg_da = (1 + w) / m.moist_air_density_kg_m3(40.0, w, 101325.0)
    assert abs(v_m3_per_kg_da / 0.896 - 1) < 0.01, v_m3_per_kg_da
    assert abs(m.t_wb_from_hum_ratio(40.0, w, 101325.0) - 20.0) < 1e-3


def test_1600m_state():
    # No published numeric textbook state point at altitude was found, so the check is built
    # from the ASHRAE Table 3 saturation pressure at 25 C (3169.7 Pa) and eq. 22/20:
    # W_s = 0.621945 p_ws / (p - p_ws). Saturated air has t_wb = t_db at any pressure.
    w_s = 0.621945 * 3169.7 / (P_1600_PA - 3169.7)
    assert abs(m.hum_ratio_from_rh(25.0, 1.0, P_1600_PA) / w_s - 1) < 3e-4
    assert abs(m.t_wb_from_rh(25.0, 1.0, P_1600_PA) - 25.0) < 1e-3
    # Same T and RH -> more water per kg dry air at altitude (lower total pressure)
    assert m.hum_ratio_from_rh(25.0, 0.5, P_1600_PA) > 1.2 * m.hum_ratio_from_rh(25.0, 0.5, 101325.0)


# --- Independent check: IAPWS steam properties + adiabatic-saturation energy balance ---------
# IAPWS SR1-86(1992), "Revised Supplementary Release on Saturation Properties of Ordinary Water
# Substance", https://iapws.org/technical-guidance/release/Supp-sat : constants p. 3 (sec. 2),
# eq. (1) vapor pressure p. 3, eqs. (2)-(3) densities pp. 3-4, eqs. (4), (6), (7) enthalpies pp. 4-5.
# Shares nothing with ASHRAE/psychrolib's Hyland-Wexler fit or its linearized enthalpies.
_TC_K, _PC_PA, _RHOC_KG_M3 = 647.096, 22.064e6, 322.0
_A = [(-7.85951783, 1), (1.84408259, 1.5), (-11.7866497, 3), (22.6807411, 3.5), (-15.9618719, 4), (1.80122502, 7.5)]
_B = [(1.99274064, 1/3), (1.09965342, 2/3), (-0.510839303, 5/3), (-1.75493479, 16/3), (-45.5170352, 43/3),
      (-6.74694450e5, 110/3)]
_C = [(-2.03150240, 2/6), (-2.68302940, 4/6), (-5.38626492, 8/6), (-17.2991605, 18/6), (-44.7586581, 37/6),
      (-63.9201063, 71/6)]
_D = (-1135.905627715, -5.65134998e-8, 2690.66631, 127.287297, -135.003439, 0.981825814)  # d_alpha, d1..d5


def iapws_sat(t_k):
    """Saturation p (Pa), dp/dT, rho' and rho'' (kg/m3), h' and h'' (J/kg) at t_k."""
    th = t_k / _TC_K
    tau = 1 - th
    s = sum(a * tau**n for a, n in _A)
    ds_dtau = sum(a * n * tau**(n - 1) for a, n in _A)
    p_pa = _PC_PA * np.exp(s / th)                                  # eq. (1)
    dp_dt = -p_pa * (ds_dtau * th + s) / (_TC_K * th**2)            # d/dT of eq. (1), tau = 1 - T/Tc
    rho_l = _RHOC_KG_M3 * (1 + sum(b * tau**n for b, n in _B))      # eq. (2)
    rho_v = _RHOC_KG_M3 * np.exp(sum(c * tau**n for c, n in _C))    # eq. (3)
    alpha = 1000 * (_D[0] + _D[1] * th**-19 + _D[2] * th + _D[3] * th**4.5 + _D[4] * th**5 + _D[5] * th**54.5)  # eq. (4)
    return {"p_pa": p_pa, "dp_dt": dp_dt, "rho_l": rho_l, "rho_v": rho_v,
            "h_f": alpha + t_k / rho_l * dp_dt, "h_g": alpha + t_k / rho_v * dp_dt}  # eqs. (6), (7)


def test_iapws_matches_release_table1():
    # IAPWS SR1-86(1992) Table 1, p. 7 (computer-program verification values)
    s = iapws_sat(273.16)
    assert abs(s["p_pa"] - 611.657) < 1e-3 and abs(s["dp_dt"] - 44.436693) < 1e-5
    assert abs(s["rho_l"] - 999.789) < 1e-3 and abs(s["rho_v"] - 0.00485426) < 1e-8
    assert abs(s["h_f"] - 0.611786) < 1e-5 and abs(s["h_g"] - 2500.5e3) < 100
    s = iapws_sat(373.1243)
    assert abs(s["p_pa"] - 101325) < 1 and abs(s["h_f"] - 419.05e3) < 10 and abs(s["h_g"] - 2675.7e3) < 100


def hand_hum_ratio_from_t_wb(t_db_c, t_wb_c, p_pa, cp_da_j_kg_k=1006.0):
    """Adiabatic saturator, steady-flow energy balance per kg dry air (no ASHRAE linearization):
        h_da(T1) + W1 h_g(T1) + (W2 - W1) h_f(T2) = h_da(T2) + W2 h_g(T2)
     -> W1 = [cp_da (T2 - T1) + W2 (h_g(T2) - h_f(T2))] / (h_g(T1) - h_f(T2))
    with W2 = saturation humidity ratio at T2 = t_wb. Water vapor is an ideal gas, so h_v(T1) = h_g(T1).
    0.621945 = M_water / M_dry_air and cp_da = 1006 J/kg/K are from ASHRAE 2017 HoF ch. 1; they're
    the dry-air side, not what's under test. The vapor/liquid properties all come from IAPWS."""
    s1, s2 = iapws_sat(t_db_c + 273.15), iapws_sat(t_wb_c + 273.15)
    w2 = 0.621945 * s2["p_pa"] / (p_pa - s2["p_pa"])
    return (cp_da_j_kg_k * (t_wb_c - t_db_c) + w2 * (s2["h_g"] - s2["h_f"])) / (s1["h_g"] - s2["h_f"])


def test_independent_hand_calc_sea_level_and_1600m():
    # Observed agreement: |dW| <= 5.4e-6 kg/kg (<0.06 %), |dT_wb| <= 0.0035 K. Hyland-Wexler vs IAPWS
    # p_ws differ by about 0.02 %; the rest is ASHRAE's linear h_g, h_f in eq. 35.
    for p_pa in (101325.0, P_1600_PA):
        for t_db_c, t_wb_c in [(40.0, 20.0), (30.0, 15.0)]:
            w_hand = hand_hum_ratio_from_t_wb(t_db_c, t_wb_c, p_pa)
            assert abs(m.hum_ratio_from_t_wb(t_db_c, t_wb_c, p_pa) / w_hand - 1) < 1e-3, (p_pa, t_db_c)
            assert abs(m.t_wb_from_hum_ratio(t_db_c, w_hand, p_pa) - t_wb_c) < 0.01, (p_pa, t_db_c)


def _design_a(t_db_c, rh_pct, elevation_m=0.0, **over):
    from assumptions import DESIGN_A_KW
    return m.design_a(np.atleast_1d(np.asarray(t_db_c, float)), np.atleast_1d(np.asarray(rh_pct, float)),
                      elevation_m, **{**DESIGN_A_KW, **over})


def test_constant_wet_bulb_inverse():
    for p_pa in (101325.0, P_1600_PA):
        w = m.hum_ratio_from_t_wb(35.0, 18.0, p_pa)
        assert abs(m.t_db_from_t_wb_and_w(18.0, w, p_pa) - 35.0) < 1e-9


def test_dec_energy_balance():
    # Adiabatic: sensible heat removed from the air = evaporated water x h_fg (IAPWS, at the wet bulb).
    for z_m in (0.0, 1600.0):
        h = _design_a(38.0, 15.0, z_m, dp_max_c=30.0, w_per_cfm=0.0)  # fans off: DEC targets t_lim exactly
        sensible_w = (h["m_da_kg_s"] * m.cp_moist_j_kg_k(h["w_in"]) * (38.0 - h["t_out_c"]))[0]
        s = iapws_sat(h["t_wb_c"][0] + 273.15)
        latent_w = h["evap_kg_s"][0] * (s["h_g"] - s["h_f"])
        assert abs(sensible_w / latent_w - 1) < 0.01, (z_m, sensible_w, latent_w)
        assert abs(h["t_out_c"][0] - 27.0) < 1e-6  # hit the setpoint exactly, no more water than needed


def test_fully_latent_rejection_l_per_kwh():
    # 1 kWh = 3.6 MJ; h_fg ~ 2.43 MJ/kg (IAPWS at ~30 C) -> ~1.48 L per kWh of heat rejected by evaporation
    s = iapws_sat(303.15)
    assert abs(3.6e6 / (s["h_g"] - s["h_f"]) - 1.48) < 0.01


def test_design_a_modes():
    h = _design_a([20.0, 40.0], [50.0, 20.0])
    assert h["evap_kg_s"][0] == 0 and h["evap_kg_s"][1] > 0           # economizer hour uses no water
    h2 = _design_a(40.0, 20.0, coc=2.0)
    assert abs(h2["bleed_kg_s"][0] - h2["evap_kg_s"][0]) < 1e-12       # COC = 2 -> B = E (no drift in DEC)
    h3 = _design_a(45.0, 60.0)                                         # very humid: DEC capped by the dew point
    assert h3["w_out"][0] <= max(h3["w_in"][0], m.hum_ratio_from_vap_pres(m.sat_vap_pres_pa(17.0), 101325.0)) + 1e-12
    assert h3["trim_on"][0]


def test_elevation_derate_ashrae_note_e():
    # Allowable 32 C minus 1 K / 300 m above 900 m: equals the 27 C recommended limit at 2400 m
    assert abs(m.t_allow_max_c(2400.0, 32.0, 1 / 300, 900.0) - 27.0) < 1e-12
    assert m.t_allow_max_c(500.0, 32.0, 1 / 300, 900.0) == 32.0
    assert abs(_design_a(20.0, 50.0, 1841.0)["t_lim_c"][0] - 27.0) < 1e-12                # 27 C setpoint: no bind
    assert abs(_design_a(20.0, 50.0, 1841.0, t_sup_c=32.0)["t_lim_c"][0] - (32 - 941 / 300)) < 1e-12


def test_matches_psychrolib_grid():
    rng = np.random.default_rng(0)
    t_db_c = rng.uniform(-30, 45, 300)
    rh = rng.uniform(0.03, 1.0, 300)
    for p_pa in (101325.0, P_1600_PA):
        t_wb_c = m.t_wb_from_rh(t_db_c, rh, p_pa)
        w = m.hum_ratio_from_rh(t_db_c, rh, p_pa)
        rho = m.moist_air_density_kg_m3(t_db_c, w, p_pa)
        for i in range(len(t_db_c)):
            w_ref = psy.GetHumRatioFromRelHum(t_db_c[i], rh[i], p_pa)
            assert abs(w[i] / w_ref - 1) < 1e-9
            assert abs(t_wb_c[i] - psy.GetTWetBulbFromRelHum(t_db_c[i], rh[i], p_pa)) < 2e-3  # psychrolib tol 1e-3
            assert abs(rho[i] / psy.GetMoistAirDensity(t_db_c[i], w_ref, p_pa) - 1) < 1e-9



def _design_b(t_db_c, rh_pct, z_m=0.0, **over):
    from assumptions import DESIGN_B_KW
    return m.design_b(np.atleast_1d(t_db_c), np.atleast_1d(rh_pct), z_m, **{**DESIGN_B_KW, **over})


def _design_c(t_db_c, rh_pct, z_m=0.0, **over):
    from assumptions import DESIGN_C_KW
    return m.design_c(np.atleast_1d(t_db_c), np.atleast_1d(rh_pct), z_m, **{**DESIGN_C_KW, **over})


def test_chiller_cop_at_rating_point():
    # Carnot-fraction chiller returns the code-minimum COP (0.560 kW/ton) at AHRI 550/590 conditions
    import assumptions as a
    from assumptions import DESIGN_B_KW as kw
    t_wb_c = a.T_COND_LVG_RATED_C["value"] - kw["range_cond_k"] - kw["approach_tower_k"]
    cop = m.chiller_cop(t_wb_c, t_chws_c=a.T_CHWS_RATED_C["value"], approach_tower_k=kw["approach_tower_k"],
                        range_cond_k=kw["range_cond_k"], eta_carnot=kw["eta_carnot"], lift_min_k=kw["lift_min_k"],
                        lift_max_k=kw["lift_max_k"])
    assert abs(cop - 3.517 / 0.560) < 1e-9


def test_design_b_tower_balance():
    from assumptions import DESIGN_B_KW as kw
    h = _design_b([0.0, 35.0], [50.0, 40.0], coc=2.0, w_per_cfm=0.0, f_latent=0.85)
    assert not h["trim_on"][0] and h["trim_on"][1]                         # cold: waterside economizer
    assert abs(h["q_rej_kw"][0] - kw["q_it_kw"]) < 1e-9                    # free cooling rejects Q_IT only
    assert h["q_rej_kw"][1] > kw["q_it_kw"]                                # chiller adds compressor work
    # E = Q_rej f_latent / h_fg; COC = 2 -> B = E - drift; withdrawal = E + B + drift = 2E
    assert np.allclose(h["evap_kg_s"], h["q_rej_kw"] * 1e3 * 0.85 / kw["h_fg_j_kg"])
    assert np.allclose(h["bleed_kg_s"], h["evap_kg_s"] - h["drift_kg_s"])
    assert np.allclose(h["withdrawal_kg_s"], 2 * h["evap_kg_s"])
    assert np.allclose(h["consumption_kg_s"], h["evap_kg_s"] + h["drift_kg_s"])



def test_tower_evaporation_leung_moore():
    # Hensley, Cooling Tower Fundamentals 2nd ed. (SPX), p. 19: 78 F db / 50% RH, water 85 -> 70 F, L/G = 1:
    # 91% of the heat leaves by evaporation (13.6 of 15 Btu, at h_fg = 1045 Btu/lb = 2.43 MJ/kg).
    f = lambda x: (x - 32) / 1.8
    t_db = np.array([f(78.0)])
    t_wb = m.t_wb_from_rh(t_db, 0.5, m.P_SEA_LEVEL_PA)
    e = m.tower_evap_per_heat_kg_j(t_db, t_wb, m.P_SEA_LEVEL_PA, l_over_g=1.0, range_k=15 / 1.8,
                                   cp_water_j_kg_k=4180.0, t_makeup_c=f(70.0), t_min_c=1.7)
    assert abs(e[0] * 2.43e6 - 0.91) < 0.03
    # Mass/energy consistency: the saturated exit state carries exactly Q/G of enthalpy (incl. makeup water).
    # And evaporation per unit heat rises with wet bulb (more of the heat leaves as latent in warm weather).
    t = np.array([5.0, 15.0, 25.0])
    e = m.tower_evap_per_heat_kg_j(t + 5, t, m.P_SEA_LEVEL_PA, l_over_g=1.5, range_k=5.56, cp_water_j_kg_k=4180.0,
                                   t_makeup_c=15.0, t_min_c=1.7)
    assert np.all(np.diff(e) > 0)



def test_yorkcalc_reference_and_fan_control():
    import assumptions as a
    c = a.YORKCALC_COEFFS["value"]
    # EnergyPlus reference condition: 25.6 C wet bulb, 35 -> 29.4 C water, design flow ratio 1: approach 29.4 - 25.6
    assert abs(m.yorkcalc_approach_k(25.6, 35.0 - 29.4, 1.0, c) - (29.4 - 25.6)) < 0.1
    kw = dict(c=c, fr_water=1.0, fr_air_min=0.2, frac_free_conv=0.125)
    t_wb, tr = np.array([20.0, 20.0, 20.0, 5.0]), np.full(4, 5.0)
    full_app = m.yorkcalc_approach_k(20.0, 5.0, 1.0, c)
    target = np.array([-np.inf, 20.0 + full_app + 1.0, 60.0, 15.0])  # unreachable, modulating, free convection, cold
    fr, ratio = m.tower_fan_power_ratio(t_wb, tr, target, **kw)
    assert ratio[0] == 1.0 and fr[0] == 1.0                      # chiller hours: full speed
    assert 0.2 <= fr[1] < 1.0 and abs(ratio[1] - fr[1] ** 3) < 1e-12  # cube law while modulating
    assert abs(20.0 + m.yorkcalc_approach_k(20.0, 5.0, 1.0 / fr[1], c) - target[1]) < 1e-3
    assert ratio[2] == 0.0                                         # fan off
    assert 0.0 <= ratio[3] <= 1.0


def test_dry_cooler_fan_cycles():
    from assumptions import DESIGN_C_KW as kw
    # dry hours: run fraction = (range + approach) / (t_w,in - t_db); exactly 1 at the design dry bulb
    t_design = kw["t_coolant_c"] - kw["approach_dry_k"]
    h = m.design_c(np.array([t_design, t_design - 10.0]), np.array([30.0, 30.0]), 0.0, **kw)
    full = h["hr_fan_kw_e"][0]
    rf = (kw["dt_fw_k"] + kw["approach_dry_k"]) / (kw["dt_fw_k"] + kw["approach_dry_k"] + 10.0)
    assert abs(h["hr_fan_kw_e"][1] / full - rf) < 1e-9


def test_design_c_modes_and_energy_balance():
    h = _design_c([20.0, 38.0], [50.0, 15.0])
    assert h["evap_kg_s"][0] == 0                                          # dry cooler alone
    t_req_c = 32.0 - 10 / 1.8
    assert abs(h["t_out_c"][1] - t_req_c) < 1e-6                           # pre-cooled exactly to t_coolant - approach
    w_in = m.hum_ratio_from_rh(38.0, 0.15, 101325.0)
    sensible_w = h["m_da_kg_s"][1] * m.cp_moist_j_kg_k(w_in) * (38.0 - h["t_out_c"][1])
    s = iapws_sat(h["t_wb_c"][1] + 273.15)
    assert abs(sensible_w / (h["evap_kg_s"][1] * (s["h_g"] - s["h_f"])) - 1) < 0.01
    assert _design_c(40.0, 60.0)["trim_on"][0]                             # humid: pads cannot reach t_req



def test_coc_min_over_limits():
    lim = {"silica_mg_l": 150.0, "chloride_mg_l": 250.0}
    assert m.coc_from_quality({"silica_mg_l": 30.0, "chloride_mg_l": 10.0}, lim, 10.0) == (5.0, "silica_mg_l")
    assert m.coc_from_quality({"silica_mg_l": 5.0, "chloride_mg_l": 5.0}, lim, 10.0) == (10.0, "cap")
    assert m.coc_from_quality({"silica_mg_l": 5.0, "chloride_mg_l": 125.0, "iron": 1.0}, lim, 10.0) == (2.0, "chloride_mg_l")



def test_fan_law_density_ratio():
    # Same mass flow and ducting: P ~ m^3 / rho^2. At rho/rho0 = 0.83, P/P0 = 1/0.83^2 = 1.45
    r = m.fan_kw(100.0, 27.0, 0.83 * 101325.0, 0.5) / m.fan_kw(100.0, 27.0, 101325.0, 0.5)
    assert abs(r - 1.45) < 0.005, r
    # Sea level, 0.5 W/cfm, dT 12 K: fan power ~7.5% of IT (1 kW IT -> m = 1/(1.006*12) kg/s -> ~149 cfm)
    frac = m.fan_kw(1.0 / (1.006 * 12.0), 27.0, 101325.0, 0.5)
    assert abs(frac - 0.0746) < 0.001, frac


def test_fan_heat_lowers_dec_target():
    h = _design_a(38.0, 15.0, 0.0, dp_max_c=30.0)
    dt_fan = h["fan_kw_e"][0] * 1e3 / (h["m_da_kg_s"][0] * m.cp_moist_j_kg_k(h["w_in"][0]))
    assert abs(h["t_out_c"][0] - (27.0 - dt_fan)) < 1e-6 and 0.8 < dt_fan < 1.0
    hb = _design_b(0.0, 50.0)
    assert abs(hb["q_rej_kw"][0] - (30000.0 + hb["fan_kw_e"][0])) < 1e-9  # free cooling: fan heat still rejected



def test_replenishment_aws_formula():
    # WPM p. 3: V_rep = W - W_sustainable - V_reused; recycled supply is sustainable. p. 4: basin rule > 25 Mgal/yr
    r = m.replenishment(500000.0, "potable", "denver_co")
    assert r["replenish_m3"] == 500000.0 and r["basin_rep_m3_if_scarce_extreme"] == 500000.0
    assert m.replenishment(500000.0, "recycled", "denver_co")["replenish_m3"] == 0.0
    small = m.replenishment(90000.0, "potable", "denver_co")             # 90,000 m3 < 25 Mgal = 94,635 m3
    assert not small["above_25mgal"] and small["basin_rep_m3_if_scarce_extreme"] == 0.0
    assert m.replenishment(500000.0, "potable", "new_carlisle_in")["basin_rep_m3_if_scarce_extreme"] == 0.0  # High only



def test_vwba_leak_eq9():
    # VWBA 2019 eq. (9): VWB = W_baseline - W_with-project. Utility loses 1000, UARL 250 -> ILI 4.
    v = m.vwba_leak_project(100.0, 1000.0, 250.0, 400.0, 1.0)
    assert v["real_loss_reduction_m3_yr"] == 100.0 and abs(v["pct_of_real_losses"] - 10.0) < 1e-12
    assert v["ili_before"] == 4.0 and abs(v["ili_after"] - 3.6) < 1e-12 and v["feasible"]
    assert m.vwba_leak_project(100.0, 1000.0, 250.0, 400.0, 0.5)["real_loss_reduction_m3_yr"] == 200.0



def test_groundwater_coc_matches_scalar():
    # Vectorized COC used for the U.S. groundwater map == model.coc_from_quality used at the detailed sites.
    import pandas as pd

    import assumptions as a
    from maps import gw_coc

    limits = {k: v["value"] for k, v in a.COC_LIMITS.items()}
    rows = [{"silica_mg_l": 60.0, "ca_hardness_mg_l_caco3": 120.0, "alkalinity_mg_l_caco3": 200.0,
             "chloride_mg_l": 20.0, "sulfate_mg_l": 30.0, "conductivity_us_cm": np.nan},  # silica-limited, 2.5
            {"silica_mg_l": 5.0, "ca_hardness_mg_l_caco3": 20.0, "alkalinity_mg_l_caco3": 30.0,
             "chloride_mg_l": 5.0, "sulfate_mg_l": 5.0, "conductivity_us_cm": 100.0}]  # cap
    coc, lim = gw_coc(pd.DataFrame(rows), limits, a.COC_CAP["value"])
    for r, c, l in zip(rows, coc, lim):
        ref = m.coc_from_quality({k: v for k, v in r.items() if v == v}, limits, a.COC_CAP["value"])
        assert abs(c - ref[0]) < 1e-12 and l == ref[1]
    assert abs(coc[0] - 2.5) < 1e-12 and lim[0] == "silica_mg_l" and lim[1] == "cap"



def test_treated_coc():
    limits = {"silica_mg_l": 150.0, "ca_hardness_mg_l_caco3": 500.0, "alkalinity_mg_l_caco3": 1000.0,
              "sulfate_mg_l": 250.0}
    kw = dict(soft_residual=1.0, alk_target=1000.0, so4_per_alk=0.96, silica_limit=150.0)
    q = {"silica_mg_l": 10.0, "ca_hardness_mg_l_caco3": 200.0, "alkalinity_mg_l_caco3": 250.0, "sulfate_mg_l": 20.0}
    assert m.coc_treated(q, limits, 10.0, soften=False, acid=False, **kw) == (2.5, "ca_hardness_mg_l_caco3")
    # softened: hardness gone, alkalinity binds at 1000/250 = 4
    assert m.coc_treated(q, limits, 10.0, soften=True, acid=False, **kw) == (4.0, "alkalinity_mg_l_caco3")
    # + acid held at 1000: n*20 + 0.96 (n*250 - 1000) = 250 -> n = (250 + 960)/(20 + 240) = 4.654
    c, lim = m.coc_treated(q, limits, 10.0, soften=True, acid=True, **kw)
    assert lim == "sulfate_mg_l" and abs(c - 1210.0 / 260.0) < 1e-12
    # acid never lowers COC when dosed only to the alkalinity limit
    assert m.coc_treated(q, limits, 10.0, soften=False, acid=True, **kw)[0] == 2.5


def test_ufm_example_5_3():
    """UFM 3-230-13 Example 5-3 (p. 114): Ca hardness 100, alkalinity 60, sulfate 60 -> calcite 4.3, CaSO4 14.4."""
    q = {"ca_hardness_mg_l_caco3": 100.0, "alkalinity_mg_l_caco3": 60.0, "sulfate_mg_l": 60.0}
    import assumptions as a
    r = m.coc_scale_untreated(q, a.UFM_CACO3_K["value"], a.UFM_CASO4_K["value"])
    assert round(r["calcite_ufm"], 1) == 4.3 and round(r["caso4_ufm"], 1) == 14.4


def test_design_choice():
    """Break-even grid water intensity: C wins overall when lam > (cons_C - cons_A) / (PUE_A - PUE_C)."""
    import pandas as pd

    import maps
    df = pd.DataFrame({"a_evap_l_kwh": [0.0, 0.10, 0.20], "c_evap_l_kwh": [0.0, 0.30, 0.10],
                       "a_pue_full": [1.10, 1.20, 1.15], "c_pue_full": [1.10, 1.10, 1.12],
                       "b_wue_l_kwh": [2.0, 2.0, 2.0], "b_pue_full": [1.3, 1.3, 1.3]})
    df["a_wue_l_kwh"], df["c_wue_l_kwh"] = df.a_evap_l_kwh * 4 / 3, df.c_evap_l_kwh * 4 / 3
    ch = maps.design_choice(df)
    assert list(ch.best_wue) == ["tie", "A", "C"] and list(ch.dominant) == ["A", "", "C"]
    assert abs(ch.lam_star_l_kwh[1] - 2.0) < 1e-12 and ch.lam_star_l_kwh.isna().tolist() == [True, False, True]


def test_sql_queries():
    """queries.sql against independent pandas results: tornado ranking, elevation-band median, file reconciliation."""
    import pandas as pd

    import report_excel as rx
    res = {k: df for k, (_, df) in rx.run_queries(rx.load_db()).items()}
    t = pd.read_csv("results/tornado_wue_austin_2024.csv")
    t = t[~t.param.str.startswith("Weather")].groupby("design").head(3)
    s = res["sensitivity"].query("site_name == 'Austin, TX'")
    assert list(s.param_label) == list(t.param) and np.allclose(s.swing, t.swing, atol=1e-6)
    g = pd.read_csv("results/global_sites_2024.csv")
    low = g[g.elevation_m < 300].a_evap_l_kwh * 4 / 3
    b = res["elevation_bands"]
    assert b.grid_sites.sum() == len(g) and abs(b.a_wue_median[0] - low.median()) < 1e-12
    assert res["stress_groups"].grid_sites.sum() == len(g)
    assert (res["reconcile"].status == "match").sum() == 21 and "MISMATCH" not in set(res["reconcile"].status)
    assert len(res["scorecard"]) == 24 and res["scorecard"].lookup_key.is_unique


def test_austin_bill():
    """One month by hand, and the monthly file adds up to the annual results it was split from."""
    import pandas as pd

    r = m.austin_bill(pd.DataFrame({"month": [7, 1], "withdrawal_m3": [3785.411784] * 2, "consumption_m3": [0.0, 3785.411784],
                                    "energy_mwh": [1.0, 1.0], "peak_kw": [100.0, 100.0]}))
    assert np.allclose(r.water_usd, [7370, 6530]) and np.allclose(r.wastewater_usd, [12870, 0])
    assert np.allclose(r.energy_usd, 48.14) and np.allclose(r.demand_usd, 2196)
    g = pd.read_csv("results/austin_monthly.csv").query("year == 2024").groupby("design").sum(numeric_only=True)
    s = pd.read_csv("results/summary.csv").query("site == 'austin_tx'").set_index("design")
    assert np.allclose(g.withdrawal_m3, s.withdrawal_m3, rtol=1e-4)
    assert np.allclose(g.energy_mwh, s.pue_full * 30 * 8784, rtol=1e-4)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
