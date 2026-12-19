"""Weather access.

Detailed sites: hourly fetch from the Open-Meteo archive API (ERA5/ERA5-Land "best_match"),
cached as raw JSON in .weather_cache/ (gitignored).

Global maps: offline, read-only scan of SAWH_TEAs' 22 GB requests-cache sqlite, reduced to
one compact hourly file (.weather_cache/global_2024_hourly.npz) so later runs never need
the big cache again.

  python weather.py            # fetch detailed sites, scan the SAWH cache if the npz is missing
"""

import json
import pickle
import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
import pandas as pd
import requests

from assumptions import SITES, WEATHER_YEARS

REPO = Path(__file__).resolve().parent
CACHE_DIR = REPO / ".weather_cache"
GLOBAL_NPZ = CACHE_DIR / "global_2024_hourly.npz"
SAWH_CACHE = Path.home() / "github-repos/SAWH_TEAs/solar_lumped/.weather_cache/openmeteo_cache.sqlite"

# Same endpoint and hourly variables as SAWH_TEAs solar_lumped/src/solar_lumped/weather.py
# (_ARCHIVE_URL, DEFAULT_VARIABLES, timezone="auto"). Only T and RH are used here.
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HOURLY_VARS = ("temperature_2m", "relative_humidity_2m", "shortwave_radiation", "wind_speed_10m")


def fetch_site(name: str, lat: float, lon: float, start: str, end: str) -> pd.DataFrame:
    """Hourly t_db_c, rh_pct for one site; elevation_m (Open-Meteo's, from the response) in attrs."""
    path = CACHE_DIR / f"{name}_{start}_{end}.json"
    if not path.exists():
        r = requests.get(ARCHIVE_URL, timeout=120, params={
            "latitude": lat, "longitude": lon, "start_date": start, "end_date": end,
            "timezone": "auto", "hourly": ",".join(HOURLY_VARS)})
        if r.status_code != 200:
            raise requests.HTTPError(f"Open-Meteo {r.status_code}: {r.text[:300]}")
        CACHE_DIR.mkdir(exist_ok=True)
        path.write_text(r.text)
    data = json.loads(path.read_text())
    h = data["hourly"]
    df = pd.DataFrame({"t_db_c": h["temperature_2m"], "rh_pct": h["relative_humidity_2m"]},
                      index=pd.to_datetime(h["time"]), dtype=float)
    n_missing = int(df.isna().sum().sum())
    if n_missing:
        print(f"  {name}: interpolating {n_missing} missing values")
        df = df.interpolate(limit_direction="both")
    df.attrs = {"elevation_m": float(data["elevation"]), "lat": data["latitude"], "lon": data["longitude"]}
    return df


def detailed_sites() -> dict[str, pd.DataFrame]:
    start, end = f"{min(WEATHER_YEARS)}-01-01", f"{max(WEATHER_YEARS)}-12-31"
    return {name: fetch_site(name, s["lat"], s["lon"], start, end) for name, s in SITES.items()}


def scan_sawh_cache(path: Path = SAWH_CACHE) -> None:
    """One read-only pass over SAWH's cache -> GLOBAL_NPZ (every site with a full 2024 hourly year).

    Decoding follows SAWH_TEAs sawh_bayesopt/src/sawh_bayesopt/climate.py (iter_cached_frames,
    frame_from_cache), but reads the sqlite directly in read-only mode instead of opening a
    requests_cache session, so nothing can be written to the cache. Each row value is
    requests_cache's pickled response dict; the JSON body is in "_content".
    T and RH are stored as int16 tenths (lossless: Open-Meteo reports 0.1 °C and 1 % steps).
    """
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    sites: dict[tuple[float, float], dict] = {}
    n_rows = 0
    for (blob,) in con.execute("SELECT value FROM responses"):
        n_rows += 1
        if n_rows % 1000 == 0:
            print(f"  scanned {n_rows} responses, {len(sites)} sites", flush=True)
        resp = pickle.loads(blob)  # trusted local file written by requests_cache
        try:
            data = json.loads(resp["_content"])
        except (ValueError, UnicodeDecodeError, KeyError):
            continue
        h = data.get("hourly") or {}
        if not all(v in h for v in ("time", "temperature_2m", "relative_humidity_2m")):
            continue
        if len(h["time"]) != 8784 or not str(h["time"][0]).startswith("2024"):
            continue
        url = resp.get("url", "")
        q = parse_qs(urlparse(url).query)
        # Key on the *requested* grid node: the two APIs snap to different model cells.
        key = (round(float(q["latitude"][0]), 4), round(float(q["longitude"][0]), 4))
        api = "archive" if "archive-api" in url else "historical-forecast"
        if key in sites and (api != "archive" or sites[key]["api"] == "archive"):
            continue  # prefer the ERA5 archive answer when both are cached
        t = pd.Series(h["temperature_2m"], dtype=float).interpolate(limit_direction="both")
        rh = pd.Series(h["relative_humidity_2m"], dtype=float).interpolate(limit_direction="both")
        if t.isna().any() or rh.isna().any():
            continue
        sites[key] = {"api": api, "elevation_m": float(data.get("elevation", np.nan)),
                      "t10": np.round(t.to_numpy() * 10).astype(np.int16),
                      "rh10": np.round(rh.to_numpy() * 10).astype(np.int16)}
    con.close()
    keys = list(sites)
    CACHE_DIR.mkdir(exist_ok=True)
    np.savez_compressed(
        GLOBAL_NPZ,
        lat=np.array([k[0] for k in keys]), lon=np.array([k[1] for k in keys]),
        elevation_m=np.array([sites[k]["elevation_m"] for k in keys]),
        api=np.array([sites[k]["api"] for k in keys]),
        t_db_c_x10=np.stack([sites[k]["t10"] for k in keys]),
        rh_pct_x10=np.stack([sites[k]["rh10"] for k in keys]),
    )
    print(f"Wrote {GLOBAL_NPZ}: {len(keys)} sites from {n_rows} cached responses")


def load_global() -> dict[str, np.ndarray]:
    """Global 2024 hourly weather: t_db_c and rh_pct are (n_sites, 8784) float32."""
    z = np.load(GLOBAL_NPZ)
    return {"lat": z["lat"], "lon": z["lon"], "elevation_m": z["elevation_m"], "api": z["api"],
            "t_db_c": z["t_db_c_x10"].astype(np.float32) / 10,
            "rh_pct": z["rh_pct_x10"].astype(np.float32) / 10}


if __name__ == "__main__":
    import sys

    if "--scan" in sys.argv or not GLOBAL_NPZ.exists():
        scan_sawh_cache()
    for name, df in detailed_sites().items():
        print(f"{name:16s} elev {df.attrs['elevation_m']:6.0f} m  {len(df)} h  "
              f"mean T {df.t_db_c.mean():5.1f} C  mean RH {df.rh_pct.mean():4.0f} %")


# --- WRI Aqueduct 4.0 baseline water stress at points (not weather, but the same "external data" role) ---------
# Data: Aqueduct 4.0 baseline annual CSV (https://files.wri.org/aqueduct/aqueduct-4-0-water-risk-data.zip, 262 MB)
# keyed by HydroBASINS level-6 pfaf_id; polygons from HydroBASINS v1c level 6
# (https://data.hydrosheds.org/file/HydroBASINS/standard/hybas_<region>_lev06_v1c.zip). Both go in .data_cache/.
DATA_CACHE = Path(__file__).resolve().parent / ".data_cache"
AQ_CSV = DATA_CACHE / "Aqueduct40_waterrisk_download_Y2023M07D05/CVS/Aqueduct40_baseline_annual_y2023m07d05.csv"
HYBAS_REGIONS = ("na", "af", "ar", "as", "au", "eu", "gr", "sa", "si")


def aqueduct_stress(lats, lons):
    """Point -> HydroBASINS L6 pfaf_id -> Aqueduct 4.0 baseline water stress (bws_raw, bws_score 0-5, bws_cat,
    bws_label). Aqueduct gives "Arid and Low Water Use" basins score 5 (category -1).
    Points outside every basin (ocean cells) get NaN."""
    import cartopy.io.shapereader as sr
    import shapely

    geoms, pfaf = [], []
    for r in HYBAS_REGIONS:
        for rec in sr.Reader(str(DATA_CACHE / "hybas" / f"hybas_{r}_lev06_v1c.shp")).records():
            geoms.append(rec.geometry)
            pfaf.append(rec.attributes["PFAF_ID"])
    tree = shapely.STRtree(geoms)
    pts = shapely.points(np.asarray(lons, float), np.asarray(lats, float))
    i_pt, i_geom = tree.query(pts, predicate="within")
    pfaf_at = np.full(len(pts), -1, dtype=np.int64)
    pfaf_at[i_pt] = np.asarray(pfaf)[i_geom]
    aq = (pd.read_csv(AQ_CSV, usecols=["pfaf_id", "bws_raw", "bws_score", "bws_cat", "bws_label"])
          .drop_duplicates("pfaf_id").set_index("pfaf_id"))  # bws is constant within a pfaf_id (checked)
    aq[aq[["bws_raw", "bws_score", "bws_cat"]] == -9999] = np.nan  # Aqueduct "No Data"
    out = aq.reindex(pfaf_at).reset_index().rename(columns={"index": "pfaf_id"})
    out["pfaf_id"] = pfaf_at
    return out
