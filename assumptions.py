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
                "source": "ASSUMPTION: scenario until site water quality is added (milestone 3); maps use fixed COC"}

# Keyword arguments for model.design_a at the default values.
DESIGN_A_KW = {"q_it_kw": Q_IT_KW["value"], "t_sup_c": T_SUP_C["value"], "t_allow_sea_c": T_ALLOW_MAX_SEA_C["value"],
               "derate_k_per_m": DERATE_K_PER_M["value"], "derate_above_m": DERATE_ABOVE_M["value"],
               "dt_server_k": DT_SERVER_K["value"], "eps_dec": EPS_DEC["value"], "dp_max_c": DP_MAX_C["value"],
               "cop_trim": COP_TRIM["value"], "coc": COC_SCENARIO["value"]}
