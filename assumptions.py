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
