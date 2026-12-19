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
    """Per-site 2024 summary: climate at each site's ISA pressure, plus Designs A, B, C at default inputs.
    Water is stored per kWh of IT energy as the COC-independent part: evaporation (A, C) or tower evaporation
    (B, with drift separate). Withdrawal at any COC is evaporation * COC / (COC - 1) for all three designs,
    so the map scenario can change without a rerun."""
    import weather
    from assumptions import DESIGN_A_KW, DESIGN_B_KW, DESIGN_C_KW

    g = weather.load_global()
    p_pa = m.pressure_from_elevation_m(g["elevation_m"])
    n = len(p_pa)
    names = ("t_wb_mean_c", "w_mean_kg_kg", "a_t_lim_c",
             "a_evap_l_kwh", "a_water_hours", "a_trim_hours", "a_humid_hours", "a_trim_mwh_e",
             "b_evap_l_kwh", "b_drift_l_kwh", "b_chiller_hours", "b_chiller_mwh_e",
             "c_evap_l_kwh", "c_water_hours", "c_trim_hours", "c_trim_mwh_e",
             "a_pue_mech", "a_econ_hours", "b_pue_mech", "b_free_hours",
             "a_lost_econ_hours_27", "a_lost_econ_hours_32")
    cols = {k: np.empty(n) for k in names}
    for i in range(0, n, chunk):  # ponytail: chunked to bound memory (~1 GB per float64 array at full size)
        s = slice(i, i + chunk)
        t, rh, z = g["t_db_c"][s].astype(float), g["rh_pct"][s].astype(float), g["elevation_m"][s, None]
        for d, f, kw in (("a", m.design_a, DESIGN_A_KW), ("b", m.design_b, DESIGN_B_KW), ("c", m.design_c, DESIGN_C_KW)):
            h = f(t, rh, z, **kw)
            a = m.annual(h, kw["q_it_kw"])
            it_kwh = kw["q_it_kw"] * t.shape[1]
            cols[f"{d}_evap_l_kwh"][s] = h["evap_kg_s"].sum(axis=1) * 3600.0 / it_kwh
            if d == "a":
                cols["t_wb_mean_c"][s] = h["t_wb_c"].mean(axis=1)
                cols["w_mean_kg_kg"][s] = h["w_in"].mean(axis=1)
                cols["a_t_lim_c"][s] = h["t_lim_c"][:, 0]
                for k in ("water_hours", "trim_hours", "humid_hours", "trim_mwh_e", "pue_mech", "econ_hours"):
                    cols[f"a_{k}"][s] = a[k]
            elif d == "b":
                cols["b_drift_l_kwh"][s] = h["drift_kg_s"].sum(axis=1) * 3600.0 / it_kwh
                cols["b_chiller_hours"][s] = a["trim_hours"]
                cols["b_chiller_mwh_e"][s] = a["trim_mwh_e"]
                cols["b_pue_mech"][s] = a["pue_mech"]
                cols["b_free_hours"][s] = a["econ_hours"]
            else:
                for k in ("water_hours", "trim_hours", "trim_mwh_e"):
                    cols[f"c_{k}"][s] = a[k]
        print(f"  designs A-C: {min(i + chunk, n)}/{n} sites", flush=True)
    # Economizer hours lost to the ASHRAE altitude derate (zero at or below 900 m, so only run the rest).
    cols["a_lost_econ_hours_27"][:] = 0.0
    cols["a_lost_econ_hours_32"][:] = 0.0
    hi = np.flatnonzero(g["elevation_m"] > DESIGN_A_KW["derate_above_m"])
    for j in range(0, len(hi), chunk):
        s = hi[j:j + chunk]
        t, rh, z = g["t_db_c"][s].astype(float), g["rh_pct"][s].astype(float), g["elevation_m"][s, None]
        econ = {}
        for t_sup in (27.0, 32.0):
            for der in (DESIGN_A_KW["derate_k_per_m"], 0.0):
                h = m.design_a(t, rh, z, **{**DESIGN_A_KW, "t_sup_c": t_sup, "derate_k_per_m": der})
                econ[t_sup, der > 0] = h["econ_on"].sum(axis=1)
        cols["a_lost_econ_hours_27"][s] = econ[27.0, False] - econ[27.0, True]
        cols["a_lost_econ_hours_32"][s] = econ[32.0, False] - econ[32.0, True]
        print(f"  derate: {min(j + chunk, len(hi))}/{len(hi)} sites above 900 m", flush=True)
    cols["fan_penalty_pct"] = m.fan_penalty_pct(g["elevation_m"])
    df = pd.DataFrame({"lat": g["lat"], "lon": g["lon"], "elevation_m": g["elevation_m"], "p_pa": p_pa,
                       "source_api": g["api"], "t_db_mean_c": g["t_db_c"].mean(axis=1), **cols})
    RESULTS.mkdir(exist_ok=True)
    df.to_csv(SUMMARY_CSV, index=False, float_format="%.6g")
    print(f"Wrote {SUMMARY_CSV}: {len(df)} sites")
    return df


def add_stress(df):
    """Join Aqueduct 4.0 baseline water stress (needs .data_cache/, see weather.aqueduct_stress) and save."""
    import weather

    st = weather.aqueduct_stress(df["lat"], df["lon"])
    for c in ("pfaf_id", "bws_raw", "bws_score", "bws_cat", "bws_label"):
        df[c] = st[c].to_numpy()
    df.to_csv(SUMMARY_CSV, index=False, float_format="%.6g")
    print(f"Joined Aqueduct water stress into {SUMMARY_CSV}")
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


def plot_map(df, col, label, cmap, out, *, step_deg=0.5, note="", cbar_label=None):
    lons, lats = df["lon"].to_numpy(float), df["lat"].to_numpy(float)
    fig = plt.figure(figsize=(13, 6.5))
    ax = world_ax(fig, (1, 1, 1))
    lon_v, lat_v, grid = interpolate_to_grid(lons, lats, df[col].to_numpy(float),
                                             sample_step_deg=_nn_spacing(lons, lats), fine_step_deg=step_deg)
    mesh = ax.pcolormesh(lon_v, lat_v, grid, cmap=cmap, shading="auto", transform=ccrs.PlateCarree(), zorder=2)
    fig.colorbar(mesh, ax=ax, shrink=0.75, pad=0.02).set_label(cbar_label or label)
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


def plot_elevation_scatter(df, out):
    """WUE (A, B) and fan-power penalty vs. elevation for every site, colored by annual mean wet bulb.
    Separate panels, shared x (no dual axis). Single-hue sequential color for a magnitude."""
    from matplotlib.colors import LinearSegmentedColormap

    cmap = LinearSegmentedColormap.from_list("blues_trunc", plt.cm.Blues(np.linspace(0.25, 1.0, 256)))
    d = df.sort_values("t_wb_mean_c")  # warm (dark) points drawn last
    panels = (("a_wue_l_kwh", "Design A WUE\n(L/kWh, COC 4)"), ("b_wue_l_kwh", "Design B WUE\n(L/kWh, COC 4)"),
              ("fan_penalty_pct", "Fan-power penalty\nvs. sea level (%)"))
    fig, axes = plt.subplots(len(panels), 1, figsize=(9, 9), sharex=True)
    for ax, (col, lab) in zip(axes, panels):
        sc = ax.scatter(d["elevation_m"], d[col], c=d["t_wb_mean_c"], cmap=cmap, s=3, linewidths=0, rasterized=True)
        ax.set_ylabel(lab)
        ax.grid(color="0.9", linewidth=0.5)
        ax.spines[["top", "right"]].set_visible(False)
    for name, srow in _detailed_site_rows(df).iterrows():
        for ax, (col, _) in zip(axes, panels):
            ax.scatter(srow["elevation_m"], srow[col], s=36, marker="^", facecolor="white", edgecolor="black",
                       linewidth=0.8, zorder=4)
        if name in ("denver_co", "cheyenne_wy"):
            axes[0].annotate(name.split("_")[0].title(), (srow["elevation_m"], srow["a_wue_l_kwh"]),
                             xytext=(5, 6), textcoords="offset points", fontsize=7, color="0.2")
    for ax in axes:  # ASHRAE (2015) Table 2.1: max elevation 3050 m for classes A1-A4 (reprinted in TC 9.9 power WP)
        ax.axvline(3050, color="0.4", linestyle="--", linewidth=0.8)
    axes[0].text(3080, axes[0].get_ylim()[1] * 0.9, "ASHRAE max. elevation\n(3050 m)", fontsize=7, color="0.3", va="top")
    axes[-1].set_xlabel("Grid-cell elevation (m)")
    fig.colorbar(sc, ax=axes, shrink=0.6, pad=0.02).set_label("Annual mean wet bulb (°C)")
    axes[0].set_title(f"Water and fan penalty vs. elevation: {len(df)} sites (triangles: nearest cell to detailed sites)",
                      fontsize=10)
    fig.text(0.01, 0.005, f"{LABEL}. Fan penalty = (p_sea/p)^2 - 1 at fixed mass flow and ducting.",
             fontsize=7, color="0.3")
    fig.savefig(out, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote {out}")


def _detailed_site_rows(df):
    """Nearest global site to each detailed site (for marking on scatter plots)."""
    out = {}
    for name, s in SITES.items():
        i = ((df["lat"] - s["lat"]) ** 2 + ((df["lon"] - s["lon"]) * np.cos(np.radians(s["lat"]))) ** 2).idxmin()
        out[name] = df.loc[i]
    return pd.DataFrame(out).T


if __name__ == "__main__":
    df = build_summary() if ("--refresh" in sys.argv or not SUMMARY_CSV.exists()) else pd.read_csv(SUMMARY_CSV)
    if "bws_score" not in df:
        df = add_stress(df)
    plot_map(df, "t_wb_mean_c", "Annual mean wet-bulb temperature (°C)", "viridis",
             RESULTS / "map_mean_wet_bulb_2024.png",
             note="Wet bulb at ISA pressure from grid-cell elevation.")
    coc = 4.0
    for d in "abc":
        df[f"{d}_wue_l_kwh"] = df[f"{d}_evap_l_kwh"] * coc / (coc - 1)
    design_a_note = ("Design A (outside air + direct evaporative), 30 MW IT, supply 27 °C, server dT 12 K, "
                     f"dew point <= 17 °C (ASHRAE A1), fixed COC = {coc:g} scenario (no global water-quality data).")
    plot_map(df, "a_wue_l_kwh", "Design A WUE (L/kWh, withdrawal)", "YlGnBu",
             RESULTS / "map_design_a_wue_2024.png", note=design_a_note)
    plot_map(df, "a_water_hours", "Design A water-using hours per year", "YlGnBu",
             RESULTS / "map_design_a_water_hours_2024.png", note=design_a_note)
    plot_map(df, "a_trim_hours", "Design A mechanical-trim hours per year", "OrRd",
             RESULTS / "map_design_a_trim_hours_2024.png", note=design_a_note)
    design_b_note = ("Design B (chilled water + open tower + waterside economizer), 30 MW IT, CHW supply 18 °C, "
                     f"f_latent 0.85, fixed COC = {coc:g} scenario (no global water-quality data).\n"
                     "Narrow range: with f_latent fixed, climate changes only the chiller's compressor heat "
                     "(Q_rej = Q_IT (1 + 1/COP)); real towers evaporate less in cold weather.")
    plot_map(df, "b_wue_l_kwh", "Design B WUE (L/kWh, withdrawal)", "YlGnBu",
             RESULTS / "map_design_b_wue_2024.png", note=design_b_note)
    plot_map(df, "b_chiller_hours", "Design B chiller hours per year (no waterside economizer)", "OrRd",
             RESULTS / "map_design_b_chiller_hours_2024.png", note=design_b_note)
    elev_note = "Same mass flow and ducting as at sea level: fan power ~ m^3/rho^2 = (p_sea/p)^2 (ISA pressure)."
    plot_map(df, "fan_penalty_pct", "Elevation fan-power penalty vs. sea level (%)", "Purples",
             RESULTS / "map_fan_penalty_2024.png", note=elev_note, cbar_label="Fan-power penalty (%)")
    n27 = int((df["a_lost_econ_hours_27"] > 0).sum())
    plot_map(df, "a_lost_econ_hours_32", "Design A economizer hours lost to altitude derate (32 °C setpoint)", "OrRd",
             RESULTS / "map_derate_lost_hours_32c_2024.png", cbar_label="Economizer hours lost per year",
             note=f"ASHRAE allowable 32 °C derated 1 K/300 m above 900 m. At the 27 °C default the derate binds only "
                  f"above 2400 m ({n27} sites lose hours).")
    plot_elevation_scatter(df, RESULTS / "scatter_elevation_2024.png")
    df["a_wue_x_bws"] = df["a_wue_l_kwh"] * df["bws_score"]
    plot_map(df, "a_wue_x_bws", "Design A WUE x Aqueduct baseline water stress score", "YlOrRd",
             RESULTS / "map_design_a_wue_x_stress_2024.png", cbar_label="WUE (L/kWh) x stress score (0-5)",
             note=f"WRI Aqueduct 4.0 baseline water stress score (0-5; 'arid and low water use' = 5) at HydroBASINS "
                  f"level 6; Design A WUE at COC = {coc:g}. Higher = more water drawn where water is scarce.")
    plot_map(df, "bws_score", "Aqueduct 4.0 baseline water stress score", "YlOrRd",
             RESULTS / "map_water_stress_2024.png", cbar_label="Stress score (0-5)",
             note="WRI Aqueduct 4.0 baseline annual (2023), joined to each site via HydroBASINS v1c level 6.")
