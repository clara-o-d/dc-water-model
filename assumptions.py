"""Every model input: value, range, source. Values marked ASSUMPTION have no external source."""

# Detailed sites. Coordinates are the Census "internal point" of each incorporated place, not
# facility locations (AWS does not publish those). ASSUMPTION: town-scale weather stands in for
# the facility. At ERA5's ~9-25 km grid a few km does not matter.
# Source: U.S. Census Bureau, 2024 Gazetteer Files, Places (national), columns INTPTLAT/INTPTLONG,
# https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_place_national.zip
SITES = {
    "umatilla_or":     {"lat": 45.917612, "lon": -119.331979},  # Umatilla city, OR  (GEOID 4175650)
    "hayward_ca":      {"lat": 37.626826, "lon": -122.104015},  # Hayward city, CA   (GEOID 0633000)
    "austin_tx":       {"lat": 30.298622, "lon": -97.754134},   # Austin city, TX    (GEOID 4805000)
    "herndon_va":      {"lat": 38.970412, "lon": -77.387073},   # Herndon town, VA   (GEOID 5136648)
    "new_carlisle_in": {"lat": 41.706572, "lon": -86.507154},   # New Carlisle town, IN (GEOID 1852704)
    # High-elevation comparisons (both cheap to run; Cheyenne is an existing data center market).
    "denver_co":       {"lat": 39.761850, "lon": -104.881105},  # Denver city, CO    (GEOID 0820000)
    "cheyenne_wy":     {"lat": 41.128702, "lon": -104.790778},  # Cheyenne city, WY  (GEOID 5613900)
}

# Weather years for the detailed sites: 2024 (matches the global cache) plus four earlier
# years for year-to-year spread. Open-Meteo archive reanalysis, not a typical meteorological year.
WEATHER_YEARS = range(2020, 2025)

# --- Load ------------------------------------------------------------------------------------
Q_IT_KW = {"value": 30_000.0, "range": None, "source": "ASSUMPTION: nominal 30 MW constant IT load (project brief)"}

# --- Design A: outside-air economizer + direct evaporative cooling (DEC) --------------------
ASHRAE_2015 = ("ASHRAE TC 9.9, Thermal Guidelines for Data Processing Environments 4th ed. (2015), "
               "Table 2.1 and notes, reference card https://xp20.ashrae.org/datacom1_4th/ReferenceCard.pdf")
T_SUP_C = {"value": 27.0, "range": (24.0, 32.0),
           "source": ASHRAE_2015 + ": A1-A4 recommended dry bulb 18-27 C (upper limit used)"}
# Elevation derate: note e applies it to the maximum *allowable* dry bulb (A1: 32 C), not the 27 C
# recommended limit; "above 2400 m the derated dry-bulb temperature takes precedence over the
# recommended temperature" (32 - 1500/300 = 27 C at 2400 m). Model: t_lim = min(t_sup, t_allow_max(z)).
T_ALLOW_MAX_SEA_C = {"value": 32.0, "range": None, "source": ASHRAE_2015 + ": A1 allowable 15-32 C"}
DERATE_K_PER_M = {"value": 1.0 / 300.0, "range": None, "source": ASHRAE_2015 + ", note e (classes A1, A2, B, C)"}
DERATE_ABOVE_M = {"value": 900.0, "range": None, "source": ASHRAE_2015 + ", note e"}
DP_MAX_C = {"value": 17.0, "range": (15.0, 21.0),
            "source": ASHRAE_2015 + ": A1 allowable max dew point 17 C (recommended 15 C; A2 21 C)"}
EPS_DEC = {"value": 0.85, "range": (0.75, 0.93),
           "source": "EnergyPlus Engineering Reference 24.2, Evaporative Coolers > Curve Fitting Evaporative "
                     "Media (CelDek rigid media correlation), "
                     "https://bigladdersoftware.com/epx/docs/24-2/engineering-reference/evaporative-coolers.html ; "
                     "range = correlation at 0.2-0.3 m pad depth and 1-3 m/s face velocity (ASSUMPTION: pad geometry)"}
DT_SERVER_K = {"value": 12.0, "range": (10.0, 20.0),
               "source": "ASSUMPTION: server air temperature rise (project brief); ASHRAE gives no standard value. "
                         "Water use in Design A scales as 1/dT, so this is a top sensitivity."}
COP_TRIM = {"value": 2.36, "range": (2.36, 4.0),
            "source": "10 CFR 431.97(f)(2) Table 13: min NSenCOP, floor-mounted air-cooled downflow CRAC "
                      ">=295,000 and <930,000 Btu/h = 2.36 (federal minimum at AHRI 1360 rating conditions); "
                      "upper end ASSUMPTION. https://www.ecfr.gov/current/title-10/part-431/section-431.97"}
COC_SCENARIO = {"value": 4.0, "range": (3.0, 6.0),
                "source": "ASSUMPTION: fixed COC scenario for the global maps (no global water quality data); "
                          "detailed sites use COC from cited supply water quality (WATER_QUALITY below)"}

# Data-hall fan power at sea level. Total supply + return fan power per unit airflow.
FAN_W_PER_CFM = {"value": 0.5, "range": (0.25, 1.0),
                 "source": "LBNL-3393E, Mathew et al., Self-benchmarking Guide for Data Centers (2009), metric A4 "
                           "Airflow Efficiency, PDF p. 17: 'the LBNL database suggest that 0.5 W/cfm might be considered "
                           "a threshold of better practice'. https://eta-publications.lbl.gov/sites/default/files/"
                           "lbnl-3393e.pdf ; range ASSUMPTION. At dT_server 12 K this is ~7.5% of IT load at sea level"}

# Keyword arguments for model.design_a at the default values (COC replaced per site/supply).
DESIGN_A_KW = {"q_it_kw": Q_IT_KW["value"], "t_sup_c": T_SUP_C["value"], "t_allow_sea_c": T_ALLOW_MAX_SEA_C["value"],
               "derate_k_per_m": DERATE_K_PER_M["value"], "derate_above_m": DERATE_ABOVE_M["value"],
               "dt_server_k": DT_SERVER_K["value"], "eps_dec": EPS_DEC["value"], "dp_max_c": DP_MAX_C["value"],
               "cop_trim": COP_TRIM["value"], "coc": COC_SCENARIO["value"],
               "w_per_cfm": FAN_W_PER_CFM["value"]}


# --- Shared water / evaporation constants -----------------------------------------------------
H_FG_J_KG = {"value": 2.43e6, "range": (2.418e6, 2.442e6),
             "source": "IAPWS SR1-86(1992) saturation properties (test_model.iapws_sat): h'' - h' = 2.430 MJ/kg "
                       "at 30 C; range = 35 C to 25 C. https://iapws.org/technical-guidance/release/Supp-sat"}
CP_WATER_J_KG_K = {"value": 4180.0, "range": None, "source": "IAPWS-95 liquid water c_p ~4.18 kJ/kg K at 20-35 C "
                   "(https://iapws.org/technical-guidance/release/IAPWS-95); used only for tower circulating flow"}

# --- Design B: chilled water + open cooling tower + waterside economizer ----------------------
WSEC_2021 = ("2021 Washington State Energy Code - Commercial, 2nd ed. (2024), "
             "https://sbcc.wa.gov/sites/default/files/2024-01/2021_WSEC_C_2ndEd_012824.pdf")
# Chiller: Carnot fraction calibrated to the code-minimum centrifugal chiller at AHRI 550/590 conditions.
#   COP = eta * T_chws[K] / lift,  lift = T_cond,leaving - T_chws  (the code's LIFT definition).
#   Rated: 0.560 kW/ton -> COP 3.517/0.560 = 6.28 at 44 F CHWS (6.67 C) and 94.3 F leaving condenser (34.61 C).
COP_RATED = {"value": 3.517 / 0.560, "range": (3.517 / 0.585, 3.517 / 0.500),
             "source": WSEC_2021 + ", Table C403.3.2(3) p. CE-60 (PDF p. 66): water-cooled centrifugal >= 600 tons, "
                       "Path A full load <= 0.560 kW/ton (range: Path B FL 0.585 to Path A IPLV 0.500)"}
T_CHWS_RATED_C = {"value": (44.0 - 32) / 1.8, "range": None,
                  "source": WSEC_2021 + ", C403.3.2.4 (AHRI 550/590: 44 F leaving chilled water)"}
T_COND_LVG_RATED_C = {"value": (94.3 - 32) / 1.8, "range": None,
                      "source": WSEC_2021 + ", C403.3.2.4 (AHRI 550/590: 85 F entering, 94.3 F leaving condenser)"}
RANGE_COND_K = {"value": (94.3 - 85.0) / 1.8, "range": None,
                "source": WSEC_2021 + ", C403.3.2.4 (85 -> 94.3 F condenser water)"}
LIFT_MIN_K = {"value": 20.0 / 1.8, "range": None,
              "source": WSEC_2021 + ", C403.3.2.4: centrifugal adjustment valid for 20 F <= LIFT <= 80 F; "
                        "lift clamped to this range so the Carnot fraction is not extrapolated"}
LIFT_MAX_K = {"value": 80.0 / 1.8, "range": None, "source": WSEC_2021 + ", C403.3.2.4"}
T_CHWS_C = {"value": 18.0, "range": (10.0, 21.0),
            "source": "ASSUMPTION: elevated chilled-water supply for 27 C supply air; "
                      "sets waterside-economizer hours"}
APPROACH_TOWER_K = {"value": 10.0 / 1.8, "range": (3.0, 7.0),
                    "source": WSEC_2021 + ", Table C403.3.2(7) p. CE-65 (PDF p. 71): open tower rating 95 F in / "
                              "85 F out / 75 F wet bulb (CTI STD-201) -> 10 F approach; range ASSUMPTION. "
                              "Sets chiller lift and calibrates YorkCalc; the free-cooling test uses YorkCalc's approach"}
RANGE_TOWER_K = {"value": 10.0 / 1.8, "range": None,
                 "source": WSEC_2021 + ", Table C403.3.2(7): 95 -> 85 F tower rating range"}
APPROACH_HX_K = {"value": 1.5, "range": (1.0, 3.0),
                 "source": "ASSUMPTION: plate heat exchanger approach for the waterside economizer"}
_USGS_TOWER = ("Diehl, T.H., Harris, M.A., Murphy, J.C., Hutson, S.S., and Ladd, D.E., 2013, Methods for estimating "
               "water consumption for thermoelectric power plants in the United States, USGS SIR 2013-5188, "
               "https://pubs.usgs.gov/sir/2013/5188/pdf/sir2013-5188.pdf")
# Tower evaporation: Leung & Moore saturated-exhaust heat balance (USGS p. 24 eq. 8), see model.tower_evap_per_heat_kg_j.
# Check: Hensley (ed.), Cooling Tower Fundamentals 2nd ed., SPX, p. 19: 78 F / 50% RH air, 85 -> 70 F water, L/G 1:
# "13.6 ... of the 15 Btu removed from the water (91% of the total) happened by virtue of evaporation" (test_model).
L_OVER_G = {"value": 1.5, "range": (1.0, 2.0),
            "source": _USGS_TOWER + ", p. 24: tower suite modeled with 'an L/G of 1 to 2'; ASSUMPTION: midpoint"}
T_MAKEUP_C = {"value": 15.0, "range": (5.0, 25.0),
              "source": "ASSUMPTION: makeup water temperature; " + _USGS_TOWER + ", p. 24: results 'not [sensitive] "
                        "to the temperature of water added to the tower to replace evaporated water (makeup water)'"}
T_TOWER_MIN_C = {"value": (35.0 - 32) / 1.8, "range": None,
                 "source": _USGS_TOWER + ", p. 25: winter operation simulated by limiting 'both wet bulb and dry "
                           "bulb temperatures to a minimum of 35 F (1.7 C)'"}
F_LATENT = {"value": 0.85, "range": (0.7, 1.0),
            "source": "ASSUMPTION (project brief), superseded: fixed fraction of tower heat rejected by evaporation. "
                      "Kept only as a comparison case; Design B now uses L_OVER_G with the Leung & Moore balance. "
                      "Alternative published fit (upper bound in USGS): Rutberg et al. 2011, " + _USGS_TOWER +
                      ", p. 25 eq. 9, ER = 1 - (-0.000279 T^3 + 0.00109 T^2 - 0.345 T + 26.7)/100, T = monthly dry bulb C"}
DRIFT_FRAC = {"value": 0.002e-2, "range": (0.001e-2, 0.005e-2),
              "source": "ASSUMPTION (project brief range 0.001-0.005% of circulating flow, modern eliminators). "
                        "EPA AP-42 Sec. 13.4 (1/95) Table 13.4-1 p. 13.4-4 gives 0.020% for induced draft from "
                        "older tests. https://www.epa.gov/sites/default/files/2020-10/documents/13.4_wet_cooling_towers.pdf"}

# --- Design C: closed liquid loop, dry cooler + adiabatic pre-cooling -------------------------
ASHRAE_LC_2021 = ("ASHRAE TC 9.9, Emergence and Expansion of Liquid Cooling in Mainstream Data Centers (2021), "
                  "https://www.ashrae.org/file%20library/technical%20resources/bookstore/"
                  "emergence-and-expansion-of-liquid-cooling-in-mainstream-data-centers_wp.pdf")
T_COOLANT_C = {"value": 32.0, "range": (30.0, 45.0),
               "source": ASHRAE_LC_2021 + ", PDF p. 8 (classes W17, W27, W32, W40, W45 = facility water upper "
                         "limit) and p. 18 ('Most cold plate solutions today can live easily on W32 water')"}
APPROACH_DRY_K = {"value": 10.0 / 1.8, "range": (3.0, 8.0),
                  "source": WSEC_2021 + ", Table C403.3.2(7): dry cooler rating 105 F leaving water at 95 F "
                            "entering dry bulb (CTI ATC-106) -> 10 F approach; range ASSUMPTION"}
DT_AIR_DRY_K = {"value": 10.0, "range": (6.0, 10.0),
                "source": "ASSUMPTION: dry cooler air-side temperature rise; sets air flow, so adiabatic water "
                          "scales as 1/dT. Upper end must stay below approach + water range (5.6 + 5.6 = 11.1 K): "
                          "air cannot leave hotter than the water enters (crossflow eps <= 1)"}

_ETA_CARNOT = COP_RATED["value"] * (T_COND_LVG_RATED_C["value"] - T_CHWS_RATED_C["value"]) / (T_CHWS_RATED_C["value"] + 273.15)
DESIGN_B_KW = {"q_it_kw": Q_IT_KW["value"], "t_chws_c": T_CHWS_C["value"], "approach_tower_k": APPROACH_TOWER_K["value"],
               "approach_hx_k": APPROACH_HX_K["value"], "range_cond_k": RANGE_COND_K["value"],
               "range_tower_k": RANGE_TOWER_K["value"], "eta_carnot": _ETA_CARNOT, "lift_min_k": LIFT_MIN_K["value"],
               "lift_max_k": LIFT_MAX_K["value"], "h_fg_j_kg": H_FG_J_KG["value"],
               "l_over_g": L_OVER_G["value"], "t_makeup_c": T_MAKEUP_C["value"], "t_tower_min_c": T_TOWER_MIN_C["value"],
               "cp_water_j_kg_k": CP_WATER_J_KG_K["value"], "drift_frac": DRIFT_FRAC["value"],
               "coc": COC_SCENARIO["value"], "t_sup_c": T_SUP_C["value"], "dt_server_k": DT_SERVER_K["value"],
               "w_per_cfm": FAN_W_PER_CFM["value"]}
DESIGN_C_KW = {"q_it_kw": Q_IT_KW["value"], "t_coolant_c": T_COOLANT_C["value"], "approach_dry_k": APPROACH_DRY_K["value"],
               "dt_air_k": DT_AIR_DRY_K["value"], "eps_dec": EPS_DEC["value"], "cop_trim": COP_TRIM["value"],
               "coc": COC_SCENARIO["value"]}

# --- Cycles of concentration: circulating-water limits --------------------------------------
# COC = min over constituents of (limit in circulating water / concentration in supply), and a practical cap.
# Each constituent is assumed to concentrate in proportion to COC (no acid feed, softening or CO2 stripping).
GSA_LIMITS = ("GSA required cooling tower water quality ('Acceptable Ranges'), in NREL, Cooling Tower Water "
              "Management Best Practices, DOE Better Buildings Summit (Aug 2018), slide 15, "
              "https://betterbuildingssolutioncenter.energy.gov/sites/default/files/Cooling-Towers-Water-Management.pdf")
COC_LIMITS = {
    "silica_mg_l":           {"value": 150.0, "source": GSA_LIMITS + ": Silica < 150 ppm"},
    "ca_hardness_mg_l_caco3": {"value": 500.0, "source": GSA_LIMITS + ": Calcium Hardness < 500 ppm"},
    "alkalinity_mg_l_caco3": {"value": 1000.0, "source": GSA_LIMITS + ": T alkalinity 100-1000 ppm (upper end)"},
    "chloride_mg_l":         {"value": 250.0, "source": GSA_LIMITS + ": Chlorides < 250 ppm"},
    "sulfate_mg_l":          {"value": 250.0, "source": GSA_LIMITS + ": Sulfates < 250 ppm"},
    "conductivity_us_cm":    {"value": 2400.0, "source": GSA_LIMITS + ": Conductivity < 2400 (umho/cm)"},
}
COC_CAP = {"value": 10.0, "range": (6.0, 10.0), "source": "ASSUMPTION (project brief): practical cap on COC"}
CA_TO_CACO3 = 100.087 / 40.078  # mg/L as Ca -> mg/L as CaCO3 (molar masses)
SI_TO_SIO2 = 60.084 / 28.086    # mg/L as Si -> mg/L as SiO2 (molar masses)

# --- Supply water quality at the detailed sites (finished water / recycled effluent) ----------
# Annual averages from the utility's own published tables, values copied as printed (mg/L unless noted).
# A site with no entry runs on COC_SCENARIO and is labeled "scenario" in results (no cited data found).
_AW = "Austin Water, City of Austin Water Quality Summary 2025 Q1-Q4 (tap water, Davis/Ullrich/Handcox WTPs), " \
      "https://www.austintexas.gov/water/water-quality-summaries (e.g. Q4: https://austin.widen.net/s/rlmx9nvhf7/wqs-2025)"
_FW = "Fairfax Water IMAR, Corbalis Treatment Plant Finished Water 01/01/2025-12/31/2025, " \
      "https://www.fairfaxwater.org/sites/default/files/imar/fairfax_water/corbalis/imar_fairfaxwater_corbalis_2025.pdf"
_HW = "City of Hayward 2025 Water Quality Report (SFPUC Hetch Hetchy supply), p. 9, " \
      "https://www.hayward-ca.gov/sites/default/files/2026-07/PWUES-2025-CCR-Water-Quality-Report-Accessible.pdf"
_HR = "City of Hayward WPCF Recycled Water Quality 2025 summary (4 samples: 1/29, 4/30, 8/13, 10/7), " \
      "https://www.hayward-ca.gov/sites/default/files/2026-06/PWUES-RWWQ-2025-Summary-260202.pdf"
_DW = "Denver Water 2026 Water Quality Report (2025 data), 'Additional water quality parameters sampled in the " \
      "distribution system' and secondary-standards tables, PDF p. 14, " \
      "https://www.denverwater.org/sites/default/files/water-quality-report-2026.pdf"
_DW15 = "Denver Water Treated Water Quality Summary 2015, Marston (PDF p. 16) and Foothills (PDF p. 17) " \
        "'Silicon' rows, https://www.denverwater.org/sites/default/files/2017-05/treated-water-quality-summary-report-2015_0.pdf"


def _v(value, source):
    return {"value": value, "source": source}


WATER_QUALITY = {
    "austin_tx": {"potable": {"kind": "potable", "quality": {
        "silica_mg_l": _v(7.55, _AW + ": 'Silica', mean of 12 tap values (3 plants x 4 quarters), 6.60-8.91"),
        "calcium_mg_l": _v(13.6, _AW + ": 'Calcium', mean of 12 tap values, 11-16"),
        "alkalinity_mg_l_caco3": _v(65.9, _AW + ": 'Total Alkalinity (as CaCO3)', mean of 12 tap values, 53-88"),
        "chloride_mg_l": _v(53.7, _AW + ": 'Chloride' tap 52/52/57 (annual inorganics samples 2/12 and 5/13/2025)"),
        "sulfate_mg_l": _v(28.4, _AW + ": 'Sulfate', mean of 12 tap values, 22.5-31.7"),
        "conductivity_us_cm": _v(350.0, _AW + ": 'Conductivity (umhos/cm)', mean of 12 tap values, 302-413"),
    }}},
    "herndon_va": {"potable": {"kind": "potable", "quality": {  # Town of Herndon buys from Fairfax Water
        "silica_mg_l": _v(2.63 * SI_TO_SIO2, _FW + ", p. 1: 'Silicon' (as Si) 1.2/2.3/4.4, mean 2.63 (one more "
                          "sample below 1.0 quantitation limit, excluded), converted to SiO2"),
        "ca_hardness_mg_l_caco3": _v(89.2, _FW + ", p. 1: 'Hardness, Calcium', mean of 10 monthly values, 49-127 "
                                     "(CaCO3 basis: 'Calcium' 35.3 mg/L x 2.497 = 88)"),
        "alkalinity_mg_l_caco3": _v(89.9, _FW + ", p. 1: 'Alkalinity, Total', mean of 10 monthly values, 52-125"),
        "chloride_mg_l": _v(30.7, _FW + ", p. 1: 'Chloride', mean of 10 monthly values, 21.1-65.1"),
        "sulfate_mg_l": _v(34.6, _FW + ", p. 1: 'Sulfate', mean of 10 monthly values, 8.9-61.4"),
        "conductivity_us_cm": _v(350.0, _FW + ", p. 1: 'Specific Conductivity', mean of 10 monthly values, 262-461"),
    }}},
    "hayward_ca": {
        "potable": {"kind": "potable", "quality": {
            "silica_mg_l": _v(6.6, _HW + ": 'Silica' avg 6.6 (5.3-7.8)"),
            "calcium_mg_l": _v(16.0, _HW + ": 'Calcium (as Ca)' avg 16 (3.1-29)"),
            "alkalinity_mg_l_caco3": _v(61.0, _HW + ": 'Alkalinity (as CaCO3)' avg 61 (8-131)"),
            "chloride_mg_l": _v(5.4, _HW + ": 'Chloride' avg 5.4 (<3-11)"),
            "sulfate_mg_l": _v(23.0, _HW + ": 'Sulfate' avg 23 (1-45)"),
            "conductivity_us_cm": _v(189.0, _HW + ": 'Specific Conductance' avg 189 (32-346)"),
        }},
        "recycled": {"kind": "recycled", "quality": {  # means computed here from the 4 published samples
            "silica_mg_l": _v(11.25, _HR + ": 'Silica (SiO2)' 11/14/11/9"),
            "calcium_mg_l": _v(23.0, _HR + ": 'Calcium (Ca)' 35/23/18/16"),
            "alkalinity_mg_l_caco3": _v(196.0, _HR + ": 'Alkalinity (CaCO3)' 240/200/200/144"),
            "chloride_mg_l": _v(98.5, _HR + ": 'Chloride (Cl)' 120/93/100/81"),
            "sulfate_mg_l": _v(43.5, _HR + ": 'Sulfate (SO4)' 58/46/34/36"),
        }},
    },
    "denver_co": {"potable": {"kind": "potable", "quality": {
        "silica_mg_l": _v(3.75 * SI_TO_SIO2, _DW15 + ": Silicon 3.7 and 3.8 mg/L as Si (2015, newest published), "
                          "averaged and converted to SiO2"),
        "calcium_mg_l": _v(29.75, _DW + ": 'Calcium 2025 Quarterly 29,750 ppb' (18,200-36,000)"),
        "alkalinity_mg_l_caco3": _v(65.037, _DW + ": 'Alkalinity 2025 Monthly 65,037 ppb' (basis not printed; "
                                    "2015 summary reports alkalinity as CaCO3 at 62-64 mg/L)"),
        "chloride_mg_l": _v(24.0, _DW + ": 'Chloride 2025 Quarterly 24,000 ppb' (6,800-35,000)"),
        "sulfate_mg_l": _v(58.3, _DW + ": 'Sulfate 2025 Quarterly 58,300 ppb' (23,000-83,000)"),
        "conductivity_us_cm": _v(338.0, _DW + ": 'Conductivity 2025 Quarterly 338 us/cm' (150-420)"),
    }}},
}

# USGS source-water proxies (NOT finished water): the utility publishes none of these constituents.
# Wells chosen by this project, not identified as the city's own wells. Values from the USGS/EPA Water Quality
# Portal (https://www.waterqualitydata.us/data/Result/search?siteid=<ids>&mimeType=csv). Silica = USGS pcode 00955
# (dissolved, mg/L as SiO2).
_UMA = ("USGS/WQP source-water PROXY, median of 6 deep Columbia River basalt wells (320-1134 ft) within ~10 mi of "
        "Umatilla, 1971-2016: USGS-455056119170001, -455351119205601, -455458119182701, -455624119211101, "
        "-455700119264201, -455703119205101. City of Umatilla (4 deep basalt wells) publishes none of these")
_NC = ("USGS/WQP source-water PROXY, mean of the 2 nearest wells with full analyses: USGS-414152086274601 "
       "(NW-30 Plainfield, 3.9 km, 66 ft, 1956-08-14) and USGS-414135086355401 (NW-36 Rolling Prairie, 7.4 km, "
       "171 ft, 1957-03-27). New Carlisle Water Works (Wells 5, 6, 8, 9) publishes none of these")
WATER_QUALITY["umatilla_or"] = {"usgs_proxy": {"kind": "potable (USGS source-water proxy)", "quality": {
    "silica_mg_l": _v(68.0, _UMA + ": silica n=7, 50-72.7"),
    "calcium_mg_l": _v(4.2, _UMA + ": calcium n=7, 1.43-41"),
    "alkalinity_mg_l_caco3": _v(157.0, _UMA + ": alkalinity n=13, 140-177"),
    "chloride_mg_l": _v(27.0, _UMA + ": chloride n=7, 15-34"),
    "sulfate_mg_l": _v(35.7, _UMA + ": sulfate n=7, 23-69"),
    "conductivity_us_cm": _v(480.0, _UMA + ": specific conductance n=14, 382-585"),
}}}
WATER_QUALITY["new_carlisle_in"] = {"usgs_proxy": {"kind": "potable (USGS source-water proxy)", "quality": {
    "silica_mg_l": _v(13.0, _NC + ": silica 11, 15"),
    "calcium_mg_l": _v(68.0, _NC + ": calcium 79, 57"),
    "alkalinity_mg_l_caco3": _v(219.5, _NC + ": alkalinity 219, 220"),
    "chloride_mg_l": _v(4.4, _NC + ": chloride 8.1, 0.7"),
    "sulfate_mg_l": _v(42.6, _NC + ": sulfate 81, 4.2"),
    "conductivity_us_cm": _v(483.0, _NC + ": specific conductance 570, 396"),
}}}

_CB = ("Cheyenne Board of Public Utilities, Finished Water Quality page ('Data comes from samples taken following "
       "2023'; avg (min-max), mg/L), https://www.cheyennebopu.org/Water/Water-Quality/Finished-Water-Quality "
       "(read 2026-12-19 from a screenshot; the site blocks automated access). Silica not published (1997 USGS "
       "samples of the supply reservoirs, 2.1-8.3 mg/L SiO2, would not limit COC). Conductivity omitted: units not "
       "stated (column header is mg/L) and it would not limit COC")
WATER_QUALITY["cheyenne_wy"] = {"potable": {"kind": "potable", "quality": {
    "calcium_mg_l": _v(19.5, _CB + ": 'Calcium (Ca) 19.5 (16 - 24)'"),
    "alkalinity_mg_l_caco3": _v(59.0, _CB + ": 'Total Alkalinity (as CaCO3) 59 (48 - 76)'"),
    "chloride_mg_l": _v(7.4, _CB + ": 'Chloride (Cl) 7.4 (5.7 - 9.2)'"),
    "sulfate_mg_l": _v(23.1, _CB + ": 'Sulfate (SO4) 23.1 (19.3 - 26.1)'"),
}}}

# Recycled water is evaluated only where the utility publishes effluent chemistry (Hayward). Austin Water (Type I
# reclaimed), Loudoun Water (Broad Run WRF; only TDS ~392-413 mg/L and pH 6.9 published, 2020-2023) and Denver
# Water (Recycling Plant) publish no constituents usable against the COC limits, so they are not modeled.

# --- Replenishment (AWS Water Positive Methodology, March 2026) -------------------------------
AWS_WPM = "Amazon, Water Positive Methodology (March 2026), https://sustainability.aboutamazon.com/water-positive-methodology.pdf"
# Printed p. 3: Water Positive % = (Reused Water + Water from Replenishment)
#                                  / (Total Water Withdrawal - Water from Sustainable Sources) x 100
#   Sustainable sources = recycled water + on-site rainwater (p. 4). So replenishment needed for 100%:
#   V_rep = W_total - W_sustainable - V_reused.
# Printed p. 4: water positive (1) globally and (2) in every water-scarce basin where AWS withdraws
#   > 25 million gallons/yr; water-scarce from WRI Aqueduct Water Stress at HydroBASINS level 6
#   ("in some cases" AWS adds regions from experience; not reproducible here).
BASIN_THRESHOLD_M3 = {"value": 25e6 * 3.785411784e-3, "range": None,
                      "source": AWS_WPM + ", printed p. 4: '25 million gallons of water per year' (x 3.785 L/gal)"}
REUSED_FRAC = {"value": 0.0, "range": (0.0, 0.0),
               "source": "ASSUMPTION: no blowdown sent to third parties for direct reuse (WPM 'Reused Water', p. 3)"}
SCARCE_BWS_CAT = {"value": None, "range": (3, 4),
                  "source": AWS_WPM + " does not state which Aqueduct category is 'water-scarce'. Both are reported: "
                            "bws_cat >= 3 (High, 40-80%, and above) and bws_cat = 4 (Extremely High, >80%). "
                            "Categories: Kuzma et al. 2023, Aqueduct 4.0 technical note, doi:10.46830/writn.23.00061"}
# Aqueduct 4.0 baseline water stress at each facility location (weather.aqueduct_stress: point in HydroBASINS v1c
# level 6 -> Aqueduct40_baseline_annual_y2023m07d05.csv). Facility basin, not supply-source basin (Hayward's supply
# is Hetch Hetchy, Tuolumne basin; Herndon's is the Potomac).
AQ_SRC = ("WRI Aqueduct 4.0 baseline annual (Y2023M07D05), https://files.wri.org/aqueduct/aqueduct-4-0-water-risk-data.zip, "
          "joined via HydroBASINS v1c level 6 (https://www.hydrosheds.org/products/hydrobasins)")
SITE_STRESS = {  # pfaf_id, bws_raw (withdrawal / available supply), bws_cat, label
    "umatilla_or":     {"pfaf_id": 782506, "bws_raw": 3.714894, "bws_cat": 4, "label": "Extremely High (>80%)"},
    "hayward_ca":      {"pfaf_id": 774300, "bws_raw": 0.168964, "bws_cat": 1, "label": "Low - Medium (10-20%)"},
    "austin_tx":       {"pfaf_id": 751810, "bws_raw": 0.343126, "bws_cat": 2, "label": "Medium - High (20-40%)"},
    "herndon_va":      {"pfaf_id": 731801, "bws_raw": 0.055799, "bws_cat": 0, "label": "Low (<10%)"},
    "new_carlisle_in": {"pfaf_id": 742829, "bws_raw": 0.712268, "bws_cat": 3, "label": "High (40-80%)"},
    "denver_co":       {"pfaf_id": 742946, "bws_raw": 2.242618, "bws_cat": 4, "label": "Extremely High (>80%)"},
    "cheyenne_wy":     {"pfaf_id": 742946, "bws_raw": 2.242618, "bws_cat": 4, "label": "Extremely High (>80%)"},
}

# --- VWBA example: utility leak reduction at Austin Water -------------------------------------
# Method: WRI VWBA 1.0 (Reig et al. 2019, working paper), p. 31, eq. (9), leak repair -> "reduced withdrawal":
#   VWB = Withdrawal_baseline - Withdrawal_with-project  (= reduction in real losses).
# https://www.wri.org/research/volumetric-water-benefit-accounting-vwba-method-implementing-and-valuing-water-stewardship
# (VWBA 2.0, 2025, p. 44 uses the same form for utility leaks: "Leak volume without-project - Leak volume with-project",
#  framed as reduced non-revenue water.)
GAL_M3 = 3.785411784e-3
_AUD = ("Austin Water, 2023 TWDB Water Audit Report (AWWA/IWA water balance), reporting period 01/01/2023-12/31/2023, "
        "https://austin.widen.net/content/vbxpchw7gn/original/2023-TWDB-Water-Loss-Audit.pdf")
_BV = ("Black & Veatch for Austin Water, Final Water Loss Program Review, Analysis & Optimization (1 Oct 2024; 2022 "
       "audit year), p. 5-11, https://services.austintexas.gov/edims/document.cfm?id=438212")
AUSTIN_REAL_LOSS_M3 = {"value": 7_094_324_187 * GAL_M3, "range": None,
                       "source": _AUD + ", p. 2, line 30 'Total Real Losses' 7,094,324,187 gal"}
AUSTIN_UARL_M3 = {"value": 1_698_470_378 * GAL_M3, "range": None,
                  "source": _AUD + ", p. 3, line 35 'Unavoidable Annual Real Losses Volume' 1,698,470,378 gal "
                            "(line 36 ILI = 4.18)"}
AUSTIN_RECOVERABLE_M3 = {"value": 4_431.7e6 * GAL_M3, "range": None,
                         "source": _BV + ": 'Of the current annual real losses (6,913 MG), 4,431.7 MG is calculated to "
                                   "be potentially recoverable through proactive leak detection annually' (2022)"}
VWBA_SHARE = {"value": 1.0, "range": (0.5, 1.0),
              "source": "ASSUMPTION: AWS funds the whole increment and claims all of its benefit (VWBA 2019 p. 21 "
                        "allocates benefits among co-funders by cost share)"}

# --- WUE benchmarks (sanity range only; not model inputs) --------------------------------------
_AWS_CLOUD = "Amazon Sustainability, AWS Cloud page, https://sustainability.aboutamazon.com/products-services/aws-cloud"
WUE_AWS_FLEET_L_KWH = {"value": 0.12, "range": None,
                       "source": _AWS_CLOUD + ": 'global data center WUE of 0.12 liters of water withdrawn per "
                                 "kilowatt-hour of IT Load (L/kWh) in 2025' (withdrawal-based, fleet average)"}
WUE_INDUSTRY_L_KWH = {"value": 0.84, "range": None,
                      "source": _AWS_CLOUD + ", footnote: 'Industry average Withdrawal WUE of 0.84 L/kWh is calculated "
                                "based on Consumption WUE of 0.56 L/kWh' (de Vries-Gao 2025) 'and considering cycles of "
                                "concentration of 3' (DOE FEMP BMP #10). Amazon's derived benchmark, not a census"}
WUE_LBNL_US_SITE_L_KWH = {"value": 0.36, "range": (0.36, 0.48),
                          "source": "Shehabi et al. (2024), 2024 United States Data Center Energy Usage Report, LBNL, "
                                    "p. 48, Fig. 4.7: 'average WUE, which stays just over 0.36 L/kWh through 2023' "
                                    "(0.45-0.48 after 2023). Site WUE is consumption-based (p. 39)"}

# --- Reported AWS cooling practice (context for Design A; not model inputs) -----------------------
_AMZ_COOL = ("Amazon Staff (Dec 4, 2026), How Amazon cools data centers without water 90% of the year, "
             "https://www.aboutamazon.com/news/sustainability/how-amazon-cools-data-centers-less-water")
_AMZ_WUE = ("A. Davies (Jun 11, 2026), How Amazon is making its data centers more water-efficient, "
            "https://www.aboutamazon.com/news/sustainability/amazon-data-center-water-usage")
AWS_FREE_AIR_FRAC = {"value": 0.90, "range": None,
                     "source": _AMZ_COOL + ": outside air cools 'most Amazon data centers about 90% of the year, "
                               "with no water at all'; switches 'to direct evaporative cooling' when air is too warm. "
                               "Also " + _AMZ_WUE + ": water used 'only when ambient temperatures exceed roughly 85 F'"}
AWS_DEC_FRAC_NOVA = {"value": {2024: 0.059, 2025: 0.033}, "range": None,
                     "source": _AMZ_COOL + ": Northern Virginia 'direct evaporative cooling ran about 5.9% of the "
                               "year in 2024'; 'In 2025, that dropped to 3.3%'"}
AWS_DEC_FRAC_STAFFORD = {"value": 0.04, "range": None,
                         "source": "E. Bonds, B. Hatch, F. Steffens, Virginia Mercury (guest column, Jun 19, 2026), "
                                   "'Four Va. counties will pump almost 20 million gallons of water a day to Amazon', "
                                   "https://www.yahoo.com/news/us/articles/four-va-counties-pump-almost-092506769.html: "
                                   "Amazon spokesperson, Stafford County campus, 'Based on 10 years of data, the campus "
                                   "only needs cooling water about 4% of the year'. Press-reported quote"}
AWS_PAD_RECIRC_MIN = {"value": 3, "range": None,
                      "source": _AMZ_COOL + ": 'recirculates the same water over the pads at least three times "
                                "before replacing it' (i.e. sump COC >= 3)"}
AWS_CHILLER_EXTRA_ELEC = {"value": (0.25, 0.35), "range": None,
                          "source": _AMZ_WUE + ": 'chillers typically require 25% to 35% more electricity'"}

# --- Full PUE: pumps, heat-rejection fans, electrical losses, lighting -----------------------------
# Unit conversions live in model.py. Nameplate hp is treated as electrical input (ASSUMPTION, ignores motor efficiency).
_PRM = ("PNNL-36136, Goel et al., ANSI/ASHRAE/IES Standard 90.1-2022 Performance Rating Method Reference Manual "
        "(Dec 2024), https://pnnldoc.pnnl.gov/main/publications/external/technical_reports/PNNL-36136.pdf")
CHW_PUMP_W_GPM = {"value": 22.0, "range": None,
                  "source": _PRM + ", PDF p. 333: 'All primary pumps shall be 9 W/gpm and secondary pump shall be "
                            "13 W/gpm' (9 + 13 = 22, Appendix G baseline)"}
CW_PUMP_W_GPM = {"value": 19.0, "range": None,
                 "source": _PRM + ", PDF p. 333: 'the condenser water pump is assumed to be 19 W/gpm'"}
ECON_PUMP_ADD_W_GPM = {"value": 3.0, "range": None,
                       "source": _PRM + ", PDF p. 333: for computer rooms with an integrated fluid economizer, chilled "
                                 "and condenser water pump power 'shall be increased by 3 W/gpm for flow associated "
                                 "with the fluid economizer'"}
DT_CHW_K = {"value": (56.0 - 44.0) / 1.8, "range": None,
            "source": _PRM + ", PDF p. 314: baseline chilled water supply 44 F, return 56 F"}
DT_CW_K = {"value": 10.0 / 1.8, "range": None,
           "source": _PRM + ", PDF p. 316: condenser water range 10 F ('2.5 gpm per cooling ton')"}
TOWER_GPM_PER_HP = {"value": 40.2, "range": (38.2, 40.2),
                    "source": WSEC_2021 + ", Table C403.3.2(7), PDF p. 71: axial-fan open-circuit tower >= 40.2 gpm/hp "
                              "at 95/85/75 F; 38.2 = Appendix G baseline (" + _PRM + ", PDF p. 319). Design power only; "
                              "hourly power follows EnergyPlus variable-speed control (TOWER_FR_AIR_MIN below)"}
DRY_GPM_PER_HP = {"value": 4.5, "range": (4.5, 9.0),
                  "source": WSEC_2021 + ", Table C403.3.2(7), PDF p. 71: axial-fan dry cooler >= 4.5 gpm/hp at 115 F "
                            "entering / 105 F leaving water, 95 F air (CTI ATC-106). Design power only; the "
                            "fan cycles (single-speed FluidCooler). Upper range 9.0 = 2x code minimum, ASSUMPTION"}
FW_PUMP_W_GPM = {"value": 19.0, "range": (16.0, 22.0),
                 "source": "ASSUMPTION: Design C facility-water pump taken as the condenser-water value, " + _PRM +
                           ", PDF p. 333 (no code value for a cold-plate facility loop)"}
DT_FW_K = {"value": 10.0 / 1.8, "range": None,
           "source": "ASSUMPTION: Design C facility-water range = dry cooler rating range (115 -> 105 F), " + WSEC_2021 +
                     ", Table C403.3.2(7)"}
_ES_UPS = ("ENERGY STAR Uninterruptible Power Supplies v2.0 specification, Table 2 (PDF p. 9): P > 10,000 W, "
           "VFI minimum average efficiency = 0.0058 x ln(P) + 0.886, https://www.energystar.gov/sites/default/files/"
           "asset/document/ENERGY%20STAR%20Uninterruptible%20Power%20Supplies%20Final%20Version%202.0%20Specification.pdf")
UPS_MODULE_W = {"value": 1.0e6, "range": (0.5e6, 1.5e6), "source": "ASSUMPTION: UPS module rating (sets ENERGY STAR "
                "VFI minimum efficiency: 0.962-0.968)"}
UPS_EFF = {"value": 0.0058 * __import__("math").log(1.0e6) + 0.886, "range": (0.90, 0.99),
           "source": _ES_UPS + " (code minimum, 1 MW module); range = LBNL 2024 U.S. Data Center Energy Usage Report "
                     "(Shehabi et al.), Table 4.3 p. 43, hyperscale 90-99%. ASSUMPTION: only IT load is on UPS"}
LEI_MASANET_2022 = ("Lei & Masanet (2022), Climate- and technology-specific PUE and WUE estimations for U.S. data "
                    "centers, Resour. Conserv. Recycl. 182, 106323, https://doi.org/10.1016/j.resconrec.2022.106323, "
                    "Appendix B Table B.1 pp. 8-9")
DIST_LOSS_FRAC = {"value": 0.02, "range": (0.0, 0.04),
                  "source": "ASSUMPTION: PDU, busway and cable losses on the IT path. " + LEI_MASANET_2022 +
                            ": 'power loss in power transformation and distribution system' 0-2% large-scale, "
                            "2-5% midsize (value = top of large-scale range; ranges are their engineering estimates)"}
XFMR_EFF = {"value": 0.9941, "range": (0.9933, 0.9953),
            "source": "10 CFR 431.196(c)(2), Table 9: medium-voltage dry-type, 3-phase, 2500 kVA, BIL 46-95 kV: 99.41% "
                      "at 50% load (range: BIL >= 96 kV 99.33% to liquid-immersed 99.53%, Table 5 to (b)(2)), "
                      "https://www.law.cornell.edu/cfr/text/10/431.196 . ASSUMPTION: one step-down for all load"}
LIGHT_W_M2 = {"value": 0.94 * 10.7639, "range": None,
              "source": WSEC_2021 + ", Table C405.4.2(2), PDF p. 147: 'Computer room, data center 0.94' W/ft2"}
IT_DENSITY_W_M2 = {"value": 1500.0, "range": (1000.0, 3000.0),
                   "source": "ASSUMPTION: IT load per m2 of data hall (sets lighting area; lighting is <1% of IT)"}

# --- Treated makeup water --------------------------------------------------------------------------
_ALB = ("Alberta Infrastructure, Sodium Cation Exchange (Zeolite) Water Softening Process, "
        "https://www.infrastructure.alberta.ca/content/doctype306/production/techpres01.pdf")
_UFM = ("UFM 3-230-13, Industrial Water Treatment Operations and Maintenance (DoD, 5 Feb 2026), "
        "https://legacy.wbdg.org/FFC/DOD/UFC/ufm_3_230_13_2026.pdf")
SOFT_RESIDUAL_MG_L_CACO3 = {"value": 1.0, "range": (0.0, 3.0),
                            "source": _ALB + ", p. 5: rinse complete when 'hardness has decreased to less than 1 ppm "
                                      "as CaCO3'; Table 1 p. 3: softener effluent total hardness 0-3 ppm. Softening "
                                      "leaves alkalinity, sulfate, chloride and silica unchanged (Table 1); "
                                      "ASSUMPTION: conductivity unchanged (TDS equal on an equivalents basis, p. 3)"}
ACID_ALK_TARGET_MG_L = {"value": 1000.0, "range": (100.0, 1000.0),
                        "source": "ASSUMPTION: minimum acid dose, i.e. just enough to hold circulating alkalinity at the "
                                  "GSA upper limit (" + GSA_LIMITS + ": T alkalinity 100-1000 ppm). Dosing down to "
                                  "the 100 ppm lower bound adds sulfate and lowers COC at every detailed site"}
SO4_PER_ALK = {"value": 96.06 / 100.09, "range": None,
               "source": "Stoichiometry: H2SO4 + CaCO3-equivalent alkalinity -> 1 mol SO4 per mol CaCO3: "
                         "96.06/100.09 = 0.960 mg SO4 per mg alkalinity as CaCO3 neutralized. " + _UFM +
                         ", 5-2.1.2.2 p. 108: sulfuric acid 'can yield higher sulfate levels'"}
SILICA_TREATED_MG_L = {"value": 150.0, "range": (150.0, 180.0),
                       "source": _UFM + ", 5-3.5.7 p. 118: 'At pH levels of 7.5 or below, maximum silica solubility "
                                 "is 150 ppm as SiO2'; 5-3.2.5 p. 113: 'approximately 150 to 180 ppm' at 80-130 F"}
# Untreated scale limits (no inhibitor), COC = sqrt(K / (makeup_1 x makeup_2)), all mg/L. Printed page numbers.
# The constants are rendered as unreadable glyphs in the PDF text, so they are read from the digit pattern and
# checked against Example 5-3 (p. 114), which test_model.py reproduces (4.3 and 14.4).
UFM_CACO3_K = {"value": 110_000.0, "range": None,
               "source": _UFM + ", Eq. 5-5 p. 112: C = sqrt(110000 / (TA x M_Ca)), TA = total alkalinity and "
                         "M_Ca = Ca hardness, both as CaCO3 in makeup ('rough prediction'). Untreated: 3-5 ppm "
                         "phosphonate raises CaCO3 solubility 'by a factor of 3 or more' (5-3.5.1.2 p. 116)"}
UFM_CASO4_K = {"value": 1_250_000.0, "range": None,
               "source": _UFM + ", Eq. 5-7 p. 113: C = sqrt(1250000 / (M_Ca x M_Su)), M_Su = sulfate as SO4 in makeup"}

DESIGN_B_KW.update(chw_pump_w_gpm=CHW_PUMP_W_GPM["value"], cw_pump_w_gpm=CW_PUMP_W_GPM["value"],
                   econ_pump_add_w_gpm=ECON_PUMP_ADD_W_GPM["value"], dt_chw_k=DT_CHW_K["value"],
                   dt_cw_k=DT_CW_K["value"], tower_gpm_per_hp=TOWER_GPM_PER_HP["value"])
DESIGN_C_KW.update(fw_pump_w_gpm=FW_PUMP_W_GPM["value"], dt_fw_k=DT_FW_K["value"],
                   dry_gpm_per_hp=DRY_GPM_PER_HP["value"], cp_water_j_kg_k=CP_WATER_J_KG_K["value"])

# --- Variable-speed heat rejection (replaces full-speed fans) --------------------------------------
_EP = ("EnergyPlus 24.2 Engineering Reference, 'Cooling Towers and Evaporative Fluid Coolers', "
       "https://bigladdersoftware.com/epx/docs/24-2/engineering-reference/cooling-towers-and-evaporative-fluid-coolers.html")
_EP_IO = ("EnergyPlus 24.2 Input Output Reference, Group Condenser Equipment, CoolingTower:VariableSpeed, "
          "https://bigladdersoftware.com/epx/docs/24-2/input-output-reference/group-condenser-equipment.html")
YORKCALC_COEFFS = {"value": (-0.359741205, -0.055053608, 0.0023850432, 0.173926877, -0.0248473764, 0.00048430224,
                             -0.005589849456, 0.0005770079712, -1.342427256e-05, 2.84765801111111, -0.121765149,
                             0.0014599242, 1.680428651, -0.0166920786, -0.0007190532, -0.025485194448, 4.87491696e-05,
                             2.719234152e-05, -0.06537662555556, -0.002278167, 0.0002500254, -0.0910565458,
                             0.00318176316, 3.8621772e-05, -0.0034285382352, 8.56589904e-06, -1.516821552e-06),
                   "range": None,
                   "source": _EP + ", Variable Speed Cooling Towers Empirical Models, Table 1 (YorkCalc, York "
                             "International 2002): approach = f(Twb, Tr, LGratio), 27 terms; valid Twb -34.4 to 26.7 C, "
                             "range 1.1-22.2 C, water flow ratio 0.75-1.25, L/G ratio <= 8 (Table 2)"}
T_WB_TOWER_DESIGN_C = {"value": (75.0 - 32) / 1.8, "range": None,
                       "source": WSEC_2021 + ", Table C403.3.2(7): tower rating at 75 F entering wet bulb"}
TOWER_FR_AIR_MIN = {"value": 0.2, "range": (0.2, 0.5),
                    "source": _EP_IO + ", Field: Minimum Air Flow Rate Ratio: 'greater than or equal to 0.2 and less "
                              "than or equal to 0.5, with a default value of 0.2'"}
TOWER_FRAC_FREE_CONV = {"value": 0.125, "range": (0.0, 0.2),
                        "source": _EP_IO + ", Field: Fraction of Tower Capacity in Free Convection Regime: '>= 0 and "
                                  "<= 0.2, with a default value of 0.125'"}
# Tower fan power = design power x FR_air^3 (EnergyPlus default without a curve) x fan part-load ratio when cycling.
# Dry cooler: crossflow, both fluids unmixed, eps = 1 - exp[(NTU^0.22/Cr)(exp(-Cr NTU^0.78) - 1)]
# (Incropera & DeWitt, Fundamentals of Heat and Mass Transfer, Table 11.3; the EnergyPlus FluidCooler model uses the
# same relation, _EP, 'One and Two Speed Fluid Coolers'). UA fixed from the design point; single-speed fan cycles with
# run fraction = load / full-fan capacity (EnergyPlus: 'simple linear interpolation between two steady-state regimes').
DESIGN_B_KW.update(yorkcalc=YORKCALC_COEFFS["value"], t_wb_tower_design_c=T_WB_TOWER_DESIGN_C["value"],
                   fr_air_min=TOWER_FR_AIR_MIN["value"], frac_free_conv=TOWER_FRAC_FREE_CONV["value"])

# --- Austin utility rates (business summary only; not used by the water model) ----------------
# Read 2026-12-22. Both schedules effective 1 Oct 2026. ASSUMPTION: a month's use is billed in the same calendar month.
_AW_RATES = ("Austin Water, 2026-2027 Water & Wastewater Rates, Commercial (effective October 1, 2026), p. 1, "
             "https://austin.widen.net/content/6ag0jyqrkj/original/CommercialPublicRates_2027.pdf")
_AE_RATES = ("City of Austin Electric Tariff (October 1, 2026), printed p. 19, 'Primary Voltage (Demand greater than or "
             "equal to 20,000 kW)', inside city limits, linked from "
             "https://austinenergy.com/rates/approved-rates-schedules/approved-electric-rates")
AUSTIN_RATES = {
    "water_offpeak_usd_kgal": {"value": 6.03, "source": _AW_RATES + ": volume charge, November-June bills"},
    "water_peak_usd_kgal": {"value": 6.87, "source": _AW_RATES + ": volume charge, July-October bills"},
    "water_fees_usd_kgal": {"value": 0.50, "source": _AW_RATES + ": reserve fund 0.05 + community benefit 0.30 + GoPurple 0.15"},
    "wastewater_usd_kgal": {"value": 12.87, "source": _AW_RATES + ": volume 12.42 + community benefit 0.30 + GoPurple 0.15. "
                            "ASSUMPTION: billed on blowdown only, i.e. the evaporative loss adjustment is approved (City Code "
                            "15-9-241, needs makeup and blowdown submeters; "
                            "https://austin.widen.net/content/nrwtrbd5x3/original/Article_14_Evaporative_Loss_.pdf)"},
    "energy_usd_kwh": {"value": 0.04814, "source": _AE_RATES + ": energy 0.00174 + power supply 0.03805 + community benefit "
                       "0.00174 + 0.00263 + 0.00398"},
    "demand_usd_kw_month": {"value": 21.96, "source": _AE_RATES + ": demand 17.05 + regulatory 4.91, on each month's peak kW. "
                            "ASSUMPTION: hourly model peak stands in for the metered 15-minute peak; power factor >= 90%"},
}
