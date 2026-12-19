"""Global maps. Map plumbing copied from SAWH_TEAs analysis/global/plot_map.py (world_ax,
interpolate_to_grid, _land_mask) and analysis/performance/physics/weather/plot_weather_maps.py
(_nn_spacing, pcolormesh layout).

Maps read results/global_sites_2024.csv (per-site summary, committed), so they rebuild without
the 22 GB SAWH cache. That CSV is built from .weather_cache/global_2024_hourly.npz (weather.py).

  python maps.py              # summary CSV (if missing) + maps
  python maps.py --refresh    # rebuild the summary CSV from the npz
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import cartopy.crs as ccrs  # noqa: E402
import cartopy.feature as cfeature  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import model as m  # noqa: E402
from assumptions import SITES  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
SUMMARY_CSV = RESULTS / "global_sites_2024.csv"
LABEL = "Nominal estimate from public data (Open-Meteo 2024 hourly)"


def build_summary(chunk: int = 500) -> pd.DataFrame:
    """Per-site 2024 summary: climate at each site's ISA pressure, plus Design A at default inputs.
    Design A water is stored as consumption (evaporation) per kWh; withdrawal at any COC is
    consumption * COC / (COC - 1), so the map scenario can change without a rerun."""
    import weather
    from assumptions import DESIGN_A_KW

    g = weather.load_global()
    p_pa = m.pressure_from_elevation_m(g["elevation_m"])
    n = len(p_pa)
    cols = {k: np.empty(n) for k in ("t_wb_mean_c", "w_mean_kg_kg", "a_consumption_l_kwh", "a_water_hours",
                                     "a_trim_hours", "a_humid_hours", "a_trim_mwh_e", "a_t_lim_c")}
    for i in range(0, n, chunk):  # ponytail: chunked to bound memory (~1 GB per float64 array at full size)
        s = slice(i, i + chunk)
        h = m.design_a(g["t_db_c"][s].astype(float), g["rh_pct"][s], g["elevation_m"][s, None], **DESIGN_A_KW)
        a = m.annual(h, DESIGN_A_KW["q_it_kw"])
        cols["t_wb_mean_c"][s] = h["t_wb_c"].mean(axis=1)
        cols["w_mean_kg_kg"][s] = h["w_in"].mean(axis=1)
        cols["a_consumption_l_kwh"][s] = a["consumption_m3"] * 1e3 / (DESIGN_A_KW["q_it_kw"] * h["evap_kg_s"].shape[1])
        for k in ("water_hours", "trim_hours", "humid_hours", "trim_mwh_e"):
            cols[f"a_{k}"][s] = a[k]
        cols["a_t_lim_c"][s] = h["t_lim_c"][:, 0]
        print(f"  design A: {min(i + chunk, n)}/{n} sites", flush=True)
    df = pd.DataFrame({"lat": g["lat"], "lon": g["lon"], "elevation_m": g["elevation_m"], "p_pa": p_pa,
                       "source_api": g["api"], "t_db_mean_c": g["t_db_c"].mean(axis=1), **cols})
    RESULTS.mkdir(exist_ok=True)
    df.to_csv(SUMMARY_CSV, index=False, float_format="%.6g")
    print(f"Wrote {SUMMARY_CSV}: {len(df)} sites")
    return df


def world_ax(fig, pos):
    ax = fig.add_subplot(*pos, projection=ccrs.PlateCarree())
    ax.set_global()
    ax.add_feature(cfeature.NaturalEarthFeature(
        "physical", "land", "110m", facecolor="0.88", edgecolor="0.4", linewidth=0.3, zorder=0))
    ax.add_feature(cfeature.NaturalEarthFeature("physical", "ocean", "110m", facecolor="0.92", zorder=0))
    ax.coastlines(resolution="110m", color="0.35", linewidth=0.4, zorder=1)
    return ax


def interpolate_to_grid(lons, lats, vals, *, sample_step_deg, fine_step_deg=0.5):
    """Linear barycentric, holes filled nearest; masked beyond one sample spacing and over water."""
    from scipy.interpolate import griddata
    from scipy.spatial import cKDTree

    lon_v = np.arange(lons.min(), lons.max() + fine_step_deg, fine_step_deg)
    lat_v = np.arange(lats.min(), lats.max() + fine_step_deg, fine_step_deg)
    lon_g, lat_g = np.meshgrid(lon_v, lat_v)
    pts = np.column_stack([lons, lats])
    grid = griddata(pts, vals, (lon_g, lat_g), method="linear")
    holes = np.isnan(grid)
    if holes.any():
        grid[holes] = griddata(pts, vals, (lon_g[holes], lat_g[holes]), method="nearest")
    dist, _ = cKDTree(pts).query(np.column_stack([lon_g.ravel(), lat_g.ravel()]))
    grid[(dist > sample_step_deg * 1.05).reshape(grid.shape)] = np.nan
    grid[~_land_mask(lon_g, lat_g)] = np.nan
    return lon_v, lat_v, grid


def _land_mask(lon_g, lat_g):
    import shapely
    from shapely.ops import unary_union

    land = unary_union(list(cfeature.NaturalEarthFeature("physical", "land", "110m").geometries()))
    return shapely.contains_xy(land, lon_g, lat_g)  # shapely 2 replacement for shapely.vectorized


def _nn_spacing(lons, lats):
    from scipy.spatial import cKDTree

    pts = np.column_stack([lons, lats])
    return float(np.median(cKDTree(pts).query(pts, k=2)[0][:, 1]))


def plot_map(df, col, label, cmap, out, *, step_deg=0.5, note=""):
    lons, lats = df["lon"].to_numpy(float), df["lat"].to_numpy(float)
    fig = plt.figure(figsize=(13, 6.5))
    ax = world_ax(fig, (1, 1, 1))
    lon_v, lat_v, grid = interpolate_to_grid(lons, lats, df[col].to_numpy(float),
                                             sample_step_deg=_nn_spacing(lons, lats), fine_step_deg=step_deg)
    mesh = ax.pcolormesh(lon_v, lat_v, grid, cmap=cmap, shading="auto", transform=ccrs.PlateCarree(), zorder=2)
    fig.colorbar(mesh, ax=ax, shrink=0.75, pad=0.02).set_label(label)
    ax.scatter([s["lon"] for s in SITES.values()], [s["lat"] for s in SITES.values()], s=22, marker="^",
               facecolor="white", edgecolor="black", linewidth=0.8, transform=ccrs.PlateCarree(), zorder=4,
               label="Detailed U.S. sites")
    ax.legend(loc="lower left", fontsize=8)
    ax.set_title(f"{label}: {len(df)} sites")
    ax.text(0, -0.03, f"{LABEL}. {note}", fontsize=7, color="0.3", transform=ax.transAxes, va="top")
    RESULTS.mkdir(exist_ok=True)
    fig.savefig(out, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote {out}")


if __name__ == "__main__":
    df = build_summary() if ("--refresh" in sys.argv or not SUMMARY_CSV.exists()) else pd.read_csv(SUMMARY_CSV)
    plot_map(df, "t_wb_mean_c", "Annual mean wet-bulb temperature (°C)", "viridis",
             RESULTS / "map_mean_wet_bulb_2024.png",
             note="Wet bulb at ISA pressure from grid-cell elevation.")
    coc = 4.0
    df["a_wue_l_kwh"] = df["a_consumption_l_kwh"] * coc / (coc - 1)
    design_a_note = ("Design A (outside air + direct evaporative), 30 MW IT, supply 27 °C, server dT 12 K, "
                     f"dew point <= 17 °C (ASHRAE A1), fixed COC = {coc:g} scenario (no global water-quality data).")
    plot_map(df, "a_wue_l_kwh", "Design A WUE (L/kWh, withdrawal)", "YlGnBu",
             RESULTS / "map_design_a_wue_2024.png", note=design_a_note)
    plot_map(df, "a_water_hours", "Design A water-using hours per year", "YlGnBu",
             RESULTS / "map_design_a_water_hours_2024.png", note=design_a_note)
    plot_map(df, "a_trim_hours", "Design A mechanical-trim hours per year", "OrRd",
             RESULTS / "map_design_a_trim_hours_2024.png", note=design_a_note)
