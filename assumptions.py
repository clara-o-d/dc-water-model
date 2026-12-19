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
                              "Held constant with wet bulb (real approach grows as wet bulb falls)"}
RANGE_TOWER_K = {"value": 10.0 / 1.8, "range": None,
                 "source": WSEC_2021 + ", Table C403.3.2(7): 95 -> 85 F tower rating range"}
APPROACH_HX_K = {"value": 1.5, "range": (1.0, 3.0),
                 "source": "ASSUMPTION: plate heat exchanger approach for the waterside economizer"}
F_LATENT = {"value": 0.85, "range": (0.7, 1.0),
            "source": "ASSUMPTION (project brief): fraction of tower heat rejected by evaporation"}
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
DT_AIR_DRY_K = {"value": 10.0, "range": (6.0, 15.0),
                "source": "ASSUMPTION: dry cooler air-side temperature rise; sets air flow, so adiabatic water "
                          "scales as 1/dT"}

_ETA_CARNOT = COP_RATED["value"] * (T_COND_LVG_RATED_C["value"] - T_CHWS_RATED_C["value"]) / (T_CHWS_RATED_C["value"] + 273.15)
DESIGN_B_KW = {"q_it_kw": Q_IT_KW["value"], "t_chws_c": T_CHWS_C["value"], "approach_tower_k": APPROACH_TOWER_K["value"],
               "approach_hx_k": APPROACH_HX_K["value"], "range_cond_k": RANGE_COND_K["value"],
               "range_tower_k": RANGE_TOWER_K["value"], "eta_carnot": _ETA_CARNOT, "lift_min_k": LIFT_MIN_K["value"],
               "lift_max_k": LIFT_MAX_K["value"], "f_latent": F_LATENT["value"], "h_fg_j_kg": H_FG_J_KG["value"],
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
