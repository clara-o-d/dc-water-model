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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
