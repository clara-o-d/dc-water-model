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
             "a_pue_mech", "a_econ_hours", "b_pue_mech", "b_free_hours", "a_pue_full", "b_pue_full", "c_pue_full",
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
            cols[f"{d}_pue_full"][s] = a["pue_full"]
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


def interpolate_to_grid(lons, lats, vals, *, sample_step_deg, fine_step_deg=0.5, method="linear"):
    """Linear barycentric (or nearest, for categories), holes filled nearest; masked beyond one sample spacing
    and over water. NaN samples are dropped first."""
    from scipy.interpolate import griddata
    from scipy.spatial import cKDTree

    lon_v = np.arange(lons.min(), lons.max() + fine_step_deg, fine_step_deg)
    lat_v = np.arange(lats.min(), lats.max() + fine_step_deg, fine_step_deg)
    lon_g, lat_g = np.meshgrid(lon_v, lat_v)
    ok = ~np.isnan(vals)
    pts_all = np.column_stack([lons, lats])
    pts, vals_all, vals = pts_all[ok], vals, vals[ok]
    grid = griddata(pts, vals, (lon_g, lat_g), method=method)
    holes = np.isnan(grid)
    if holes.any():
        grid[holes] = griddata(pts, vals, (lon_g[holes], lat_g[holes]), method="nearest")
    dist, idx = cKDTree(pts_all).query(np.column_stack([lon_g.ravel(), lat_g.ravel()]))
    grid[(dist > sample_step_deg * 1.05).reshape(grid.shape)] = np.nan
    grid[np.isnan(vals_all[idx]).reshape(grid.shape)] = np.nan  # nearest site has no value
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


DESIGN_COLORS = {"A": "#257de0", "B": "#f47230", "C": "#00b894"}  # dataviz reference slots 1-3 (all-pairs valid)
WUE_TIE_L_KWH = 0.01  # display threshold: designs within this of the lowest WUE are shown as a tie (~2,600 m3/yr at 30 MW)


def design_choice(df):
    """Per site: lowest-WUE design, lowest-PUE design, and A vs C break-even grid water intensity.
    Totals compare on consumption (site evaporation + drift, plus PUE x grid L/kWh generated):
      total_d = cons_d + PUE_d x lam  ->  C beats A when lam > (cons_C - cons_A) / (PUE_A - PUE_C).
    lam_star is NaN where one of A, C is better on both metrics (no trade-off)."""
    d = np.array(list("ABC"))
    wue = df[["a_wue_l_kwh", "b_wue_l_kwh", "c_wue_l_kwh"]].to_numpy()
    pue = df[["a_pue_full", "b_pue_full", "c_pue_full"]].to_numpy()
    cons_a, cons_c = df["a_evap_l_kwh"], df["c_evap_l_kwh"]
    lam = (cons_c - cons_a) / (df["a_pue_full"] - df["c_pue_full"])
    a_both = (cons_a <= cons_c) & (df["a_pue_full"] <= df["c_pue_full"])
    c_both = (cons_c <= cons_a) & (df["c_pue_full"] <= df["a_pue_full"])
    best = d[wue.argmin(1)]
    second = np.sort(wue, axis=1)[:, 1]
    best = np.where(second - wue.min(1) < WUE_TIE_L_KWH, "tie", best)
    return pd.DataFrame({"best_wue": best, "best_pue": d[pue.argmin(1)],
                         "dominant": np.where(a_both, "A", np.where(c_both, "C", "")),
                         "lam_star_l_kwh": lam.where(~(a_both | c_both))}, index=df.index)


def plot_design_choice(df, out=RESULTS / "map_design_choice_2024.png", *, coc=4.0):
    """Three stacked world maps: lowest WUE, lowest full PUE, and the A-vs-C water/energy break-even."""
    from matplotlib.colors import ListedColormap, LogNorm
    from matplotlib.patches import Patch

    ch = design_choice(df)
    lons, lats = df["lon"].to_numpy(float), df["lat"].to_numpy(float)
    sp = _nn_spacing(lons, lats)
    code = {"A": 0, "B": 1, "C": 2, "tie": 3}
    cat_cmap = ListedColormap(list(DESIGN_COLORS.values()) + ["#9aa5b1"])
    names = {"A": "A: outside air + evaporative", "B": "B: chiller + cooling tower",
             "C": "C: liquid loop + dry cooler"}
    fig = plt.figure(figsize=(11, 16.5))
    for k, col in enumerate(("best_wue", "best_pue")):
        ax = world_ax(fig, (3, 1, k + 1))
        lon_v, lat_v, g = interpolate_to_grid(lons, lats, ch[col].map(code).to_numpy(float), sample_step_deg=sp,
                                              method="nearest")
        ax.pcolormesh(lon_v, lat_v, g, cmap=cat_cmap, vmin=-0.5, vmax=3.5, shading="auto",
                      transform=ccrs.PlateCarree(), zorder=2)
        n = ch[col].value_counts()
        h = [Patch(color=DESIGN_COLORS[x], label=f"{names[x]} ({n.get(x, 0):,} sites)") for x in "ABC"]
        if k == 0:
            h.append(Patch(color="#9aa5b1", label=f"tie: lowest two within {WUE_TIE_L_KWH} L/kWh ({n.get('tie', 0):,})"))
        ax.legend(handles=h, loc="lower left", fontsize=8)
        ax.set_title(("Lowest site WUE (withdrawal, L/kWh IT)" if k == 0 else "Lowest full PUE"), fontsize=11)
    ax = world_ax(fig, (3, 1, 3))
    dom = ch["dominant"].map({"A": 0.0, "C": 2.0}).to_numpy(float)
    lon_v, lat_v, g = interpolate_to_grid(lons, lats, dom, sample_step_deg=sp, method="nearest")
    ax.pcolormesh(lon_v, lat_v, g, cmap=cat_cmap, vmin=-0.5, vmax=3.5, shading="auto",
                  transform=ccrs.PlateCarree(), zorder=2, alpha=0.45)
    lam = ch["lam_star_l_kwh"].clip(lower=0.01).to_numpy(float)
    lon_v, lat_v, g = interpolate_to_grid(lons, lats, lam, sample_step_deg=sp, method="nearest")
    mesh = ax.pcolormesh(lon_v, lat_v, g, cmap="Purples", norm=LogNorm(0.03, 100), shading="auto",
                         transform=ccrs.PlateCarree(), zorder=3)
    cax = ax.inset_axes([0.52, 0.085, 0.44, 0.03])  # over Antarctica, so all three panels keep the same size
    cb = fig.colorbar(mesh, cax=cax, orientation="horizontal", extend="both")
    cb.set_label("Break-even grid water intensity (L consumed per kWh generated)", fontsize=8)
    cb.ax.tick_params(labelsize=7)
    nd = ch["dominant"].value_counts()
    ax.legend(handles=[Patch(color=DESIGN_COLORS["A"], alpha=0.45, label=f"A better on both ({nd.get('A', 0):,})"),
                       Patch(color=DESIGN_COLORS["C"], alpha=0.45, label=f"C better on both ({nd.get('C', 0):,})"),
                       Patch(color="#6a51a3", label=f"trade-off ({ch.lam_star_l_kwh.notna().sum():,}): A saves water, "
                                                    "C saves energy;\nC wins overall if the grid uses more water per "
                                                    "kWh than shown")],
              loc="lower left", fontsize=8)
    ax.set_title("A vs. C on total water (site + power generation): break-even", fontsize=11)
    for a in fig.axes:
        if hasattr(a, "projection"):
            a.scatter([s["lon"] for s in SITES.values()], [s["lat"] for s in SITES.values()], s=22, marker="^",
                      facecolor="white", edgecolor="black", linewidth=0.8, transform=ccrs.PlateCarree(), zorder=5)
    fig.suptitle(f"Which cooling design is best? {len(df):,} sites, 2024 weather, 30 MW IT", fontsize=13, y=0.995)
    fig.text(0.02, 0.005,
             f"{LABEL}. WUE at fixed COC = {coc:g} (no global water-quality data); same COC for all designs, so the "
             "WUE winner is also the consumption winner.\nDesigns are not interchangeable: C needs liquid-cooled "
             "(cold-plate) servers at W32; A and B serve air-cooled servers. Full PUE includes pumps, heat-rejection "
             "fans,\nUPS, distribution, transformer and lighting. Break-even compares consumption only (B excluded: "
             "it never has the lowest water and has the lowest PUE at 2 sites).\nNearest-site gridding. "
             "Triangles = detailed sites.", fontsize=7, color="0.3")
    fig.tight_layout(rect=(0, 0.035, 1, 0.99))
    fig.savefig(out, dpi=200)
    plt.close(fig)
    print(f"Wrote {out}")
    return ch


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


DESIGN_NAMES = {"A": "A: outside air + direct evaporative", "B": "B: chilled water + open cooling tower",
                "C": "C: liquid loop + dry cooler (adiabatic assist)"}
SITE_ORDER = ["umatilla_or", "hayward_ca", "austin_tx", "herndon_va", "new_carlisle_in", "denver_co", "cheyenne_wy"]


def _site_label(site, supply):
    name = {"new_carlisle_in": "New Carlisle, IN"}.get(site, site[:-3].title() + ", " + site[-2:].upper())
    return name + (" (recycled)" if supply == "recycled" else "")


def plot_site_comparison(detail_csv=RESULTS / "sites_detail.csv", out=RESULTS / "site_comparison_2024.png"):
    """WUE by detailed site, one panel per design (own x scale; no shared axis across very different magnitudes).
    Bar = 2024; whisker = min-max over weather years 2020-2024 at the cited COC."""
    import assumptions as a

    d = pd.read_csv(detail_csv)
    d = d[d.param == "default"]
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.6), sharey=True)
    for ax, des in zip(axes, "ABC"):
        g = d[d.design == des]
        rows = [(s, sup) for s in SITE_ORDER for sup in sorted(g[g.site == s].supply.unique(), key=lambda x: x == "recycled")]
        y = np.arange(len(rows))[::-1]
        for yi, (s, sup) in zip(y, rows):
            r = g[(g.site == s) & (g.supply == sup)]
            v24 = r[r.year == 2024].wue_l_kwh.iloc[0]
            lo, hi = r.wue_l_kwh.min(), r.wue_l_kwh.max()
            ax.barh(yi, v24, height=0.6, color="#3b6fb6" if sup != "recycled" else "#8fb3e0")
            ax.plot([lo, hi], [yi, yi], color="0.15", linewidth=1.2)
            ax.text(hi, yi, f"  {v24:.2f}" if v24 >= 0.1 else f"  {v24:.3f}", va="center", fontsize=7, color="0.2")
        xmax = g.wue_l_kwh.max() * 1.25
        for ref, lab, yl in ((a.WUE_AWS_FLEET_L_KWH["value"], "AWS fleet 2025", -0.55),
                             (a.WUE_INDUSTRY_L_KWH["value"], "Amazon's industry est.", -0.95)):
            if ref < xmax:
                ax.axvline(ref, color="0.45", linestyle="--", linewidth=0.8)
                ax.text(ref, yl, f" {lab} {ref:g}", fontsize=6.5, color="0.35", va="top", rotation=0)
        ax.set_xlim(0, xmax)
        ax.set_ylim(-1.3, len(rows) - 0.5)
        ax.set_title(DESIGN_NAMES[des], fontsize=9)
        ax.set_xlabel("WUE (L withdrawn / kWh IT)")
        ax.set_yticks(y, [_site_label(s, sup) for s, sup in rows], fontsize=8)
        ax.grid(axis="x", color="0.9", linewidth=0.5)
        ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Detailed sites: 30 MW IT, defaults, COC from cited supply water quality (bar 2024, line 2020-2024 range)",
                 fontsize=10, y=1.02)
    fig.text(0.01, -0.04, f"{LABEL}. Each panel has its own x scale. Benchmarks (dashed) from Amazon's AWS Cloud sustainability page; "
             "the 0.84 'industry' value is Amazon's derived estimate (consumption WUE 0.56 at COC 3).",
             fontsize=6.5, color="0.3")
    fig.savefig(out, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote {out}")


TORNADO_PARAMS = {  # param: (label, low, high); lows/highs are the ranges in assumptions.py
    "A": {"t_sup_c": ("Supply air setpoint (°C)", 24, 32), "dp_max_c": ("Max supply dew point (°C)", 15, 21),
          "dt_server_k": ("Server air dT (K)", 10, 20), "w_per_cfm": ("Fan power (W/cfm)", 0.25, 1.0),
          "eps_dec": ("DEC effectiveness", 0.75, 0.93), "coc": ("Cycles of concentration", 3, 6)},
    "B": {"l_over_g": ("Tower L/G (water/air)", 1.0, 2.0), "coc": ("Cycles of concentration", 3, 6),
          "w_per_cfm": ("Fan power (W/cfm)", 0.25, 1.0), "t_chws_c": ("CHW supply (°C)", 10, 21),
          "approach_tower_k": ("Tower approach (K)", 3, 7), "approach_hx_k": ("HX approach (K)", 1, 3),
          "drift_frac": ("Drift (% of circ. flow)", 1e-5, 5e-5)},
    "C": {"t_coolant_c": ("Coolant supply (°C)", 30, 45), "dt_air_k": ("Dry cooler air dT (K)", 6, 10),
          "approach_dry_k": ("Dry cooler approach (K)", 3, 8), "eps_dec": ("Adiabatic effectiveness", 0.75, 0.93),
          "coc": ("Cycles of concentration", 3, 6)},
}


def tornado_table(detail_csv=RESULTS / "sites_detail.csv", site="austin_tx"):
    """One-at-a-time WUE swings at one site (2024), plus weather-year spread. Rows sorted by swing."""
    d = pd.read_csv(detail_csv)
    d = d[d.site == site]
    rows = []
    for des, params in TORNADO_PARAMS.items():
        g = d[d.design == des]
        base = g[(g.year == 2024) & (g.param == "default") & (g.supply != "recycled")].wue_l_kwh.iloc[0]
        for p, (lab, lo, hi) in params.items():
            s = g[(g.year == 2024) & (g.param == p)]
            w = [s.loc[np.isclose(s.value, x), "wue_l_kwh"].iloc[0] for x in (lo, hi)]
            fmt = (lambda x: f"{x * 100:g}%") if p == "drift_frac" else (lambda x: f"{x:g}")
            rows.append({"design": des, "param": lab, "low_value": fmt(lo), "high_value": fmt(hi),
                         "wue_at_low": w[0], "wue_at_high": w[1], "wue_base": base})
        yr = g[(g.param == "default") & (g.supply != "recycled")]
        rows.append({"design": des, "param": "Weather year (2020-2024)", "low_value": str(yr.loc[yr.wue_l_kwh.idxmin(), "year"]),
                     "high_value": str(yr.loc[yr.wue_l_kwh.idxmax(), "year"]), "wue_at_low": yr.wue_l_kwh.min(),
                     "wue_at_high": yr.wue_l_kwh.max(), "wue_base": base})
    t = pd.DataFrame(rows)
    t["swing"] = (t.wue_at_high - t.wue_at_low).abs()
    t["swing_pct_of_base"] = 100 * t.swing / t.wue_base
    return t.sort_values(["design", "swing"], ascending=[True, False])


def plot_tornado(site="austin_tx", out=RESULTS / "tornado_wue_austin_2024.png"):
    t = tornado_table(site=site)
    t.insert(0, "label", "nominal estimate from public data")
    t.to_csv(RESULTS / f"tornado_wue_{site.split('_')[0]}_2024.csv", index=False, float_format="%.6g")
    fig, axes = plt.subplots(3, 1, figsize=(8, 9.5))
    for ax, des in zip(axes, "ABC"):
        g = t[t.design == des].iloc[::-1]
        base = g.wue_base.iloc[0]
        y = np.arange(len(g))
        for yi, r in zip(y, g.itertuples()):
            lo, hi = sorted((r.wue_at_low, r.wue_at_high))
            ax.barh(yi, hi - lo, left=lo, height=0.55, color="#3b6fb6" if "Weather" not in r.param else "#9aa5b1")
            # label each end with the parameter value that produced it
            left_lab, right_lab = ((r.low_value, r.high_value) if r.wue_at_low <= r.wue_at_high
                                   else (r.high_value, r.low_value))
            ax.text(lo, yi, left_lab + " ", ha="right", va="center", fontsize=7, color="0.25")
            ax.text(hi, yi, " " + right_lab, ha="left", va="center", fontsize=7, color="0.25")
        ax.axvline(base, color="0.1", linewidth=1)
        ax.set_yticks(y, g.param, fontsize=8)
        span = max(t[t.design == des][["wue_at_low", "wue_at_high"]].max().max() - base,
                   base - t[t.design == des][["wue_at_low", "wue_at_high"]].min().min())
        x0, x1 = base - 1.35 * span, base + 1.35 * span
        if x0 < 0:  # leave room for the end label left of zero, but no negative ticks
            x0 = -0.12 * x1
            ax.set_xticks([x for x in ax.get_xticks() if 0 <= x <= x1])
        ax.set_xlim(x0, x1)
        ax.set_title(f"{DESIGN_NAMES[des]}: base WUE {base:.3g} L/kWh", fontsize=9, loc="left")
        ax.grid(axis="x", color="0.9", linewidth=0.5)
        ax.spines[["top", "right"]].set_visible(False)
    axes[-1].set_xlabel("WUE (L withdrawn / kWh IT)")
    fig.suptitle(f"WUE sensitivity, {_site_label(site, 'potable')}, 2024: one input at a time across its range",
                 fontsize=10)
    fig.text(0.01, 0.003, f"{LABEL}. Each panel has its own x scale. Base COC = cited supply water; COC bar uses "
             "fixed scenarios 3 and 6.\nGrey = weather-year spread at defaults. Drift does not change withdrawal "
             "(it is taken out of blowdown).", fontsize=6.5, color="0.3")
    fig.tight_layout(rect=(0, 0.025, 1, 1))
    fig.savefig(out, dpi=200)
    plt.close(fig)
    print(f"Wrote {out}")


# --- U.S. groundwater COC proxy map --------------------------------------------------------------
GW_CSV = Path(__file__).resolve().parent / ".data_cache" / "usgs_salinity" / "CONUS_salinity_data.csv"
GW_CELLS_CSV = RESULTS / "groundwater_coc_conus.csv"
GW_SRC = ("Killian, C.D., et al., 2025, Data for salinity regressions and total dissolved solids calculations in "
          "groundwater in the United States (ver. 1.1, Jan 2026), USGS data release, doi:10.5066/P13RWQZG, "
          "CONUS_salinity_data.csv")
GW_COLS = {"silica_mg_l": "SiO2", "ca_hardness_mg_l_caco3": "Ca", "alkalinity_mg_l_caco3": "Alk_mgLCC",
           "chloride_mg_l": "Cl", "sulfate_mg_l": "SO4", "conductivity_us_cm": "SC"}
GW_MIN_YEAR = 1990  # ASSUMPTION (range 1970-2010): older samples dropped as less representative of today's aquifers
GW_CELL_DEG = 0.5


def gw_coc(q, limits, cap):
    """Vectorized model.coc_from_quality over a DataFrame of supply concentrations (NaN = not reported)."""
    ratios = pd.DataFrame({k: limits[k] / q[k].where(q[k] > 0) for k in limits if k in q})
    coc = ratios.min(axis=1)
    lim = ratios.idxmin(axis=1)
    return coc.clip(upper=cap), lim.where(coc < cap, "cap")


def groundwater_coc_cells():
    """Per-well COC from USGS groundwater chemistry (GSA limits), median per well, then per 0.5 deg cell.
    Writes a small committed CSV so the map rebuilds without the 313 MB download."""
    import assumptions as a

    cols = ["SITEID", "LATDD", "LONGDD", "SITETYPE", "YEAR", "CBal_15", *GW_COLS.values()]
    d = pd.read_csv(GW_CSV, usecols=cols, low_memory=False)
    n0 = len(d)
    d = d[d.SITETYPE.astype(str).str.startswith("Well") & (d.YEAR >= GW_MIN_YEAR) & (d.CBal_15 == "yes")]
    d = d.rename(columns={v: k for k, v in GW_COLS.items()})
    d["ca_hardness_mg_l_caco3"] = d["ca_hardness_mg_l_caco3"] * a.CA_TO_CACO3  # Ca as Ca -> as CaCO3
    need = ["silica_mg_l", "ca_hardness_mg_l_caco3", "alkalinity_mg_l_caco3", "chloride_mg_l", "sulfate_mg_l"]
    d = d[(d[need] > 0).all(axis=1)]  # conductivity optional (used where reported)
    w = d.groupby("SITEID").agg({"LATDD": "first", "LONGDD": "first", **{k: "median" for k in GW_COLS}})
    limits = {k: v["value"] for k, v in a.COC_LIMITS.items()}
    w["coc"], w["coc_limit"] = gw_coc(w, limits, a.COC_CAP["value"])
    tkw = dict(soft_residual=a.SOFT_RESIDUAL_MG_L_CACO3["value"], alk_target=a.ACID_ALK_TARGET_MG_L["value"],
               so4_per_alk=a.SO4_PER_ALK["value"], silica_limit=a.SILICA_TREATED_MG_L["value"])
    q = w[list(GW_COLS)].to_dict("records")  # ponytail: per-row Python (47k wells, ~1 s)
    w["coc_treated"] = [m.coc_treated({k: v for k, v in r.items() if v == v}, limits, a.COC_CAP["value"],
                                      soften=True, acid=True, **tkw)[0] for r in q]
    w["cell_lat"] = (np.floor(w.LATDD / GW_CELL_DEG) + 0.5) * GW_CELL_DEG
    w["cell_lon"] = (np.floor(w.LONGDD / GW_CELL_DEG) + 0.5) * GW_CELL_DEG
    cells = w.groupby(["cell_lat", "cell_lon"]).agg(
        coc_median=("coc", "median"), coc_p25=("coc", lambda x: x.quantile(0.25)),
        coc_p75=("coc", lambda x: x.quantile(0.75)), n_wells=("coc", "size"),
        coc_treated_median=("coc_treated", "median"),
        coc_limit_mode=("coc_limit", lambda x: x.mode().iloc[0])).reset_index()
    cells.insert(0, "label", "nominal estimate from public data; groundwater proxy, not utility supply")
    cells.to_csv(GW_CELLS_CSV, index=False, float_format="%.5g")
    print(f"{n0} samples -> {len(d)} kept -> {len(w)} wells -> {len(cells)} cells; wrote {GW_CELLS_CSV}")
    print(w.coc_limit.value_counts(normalize=True).round(3).to_string())
    return cells


def plot_groundwater(global_df, out=RESULTS / "map_groundwater_coc_conus.png"):
    """CONUS: median well COC, most common limiting constituent, and Design B WUE at that COC."""
    from matplotlib.colors import ListedColormap
    from scipy.spatial import cKDTree

    c = pd.read_csv(GW_CELLS_CSV)
    g = global_df[["lat", "lon", "b_evap_l_kwh"]].dropna()
    _, i = cKDTree(np.column_stack([g.lon, g.lat])).query(np.column_stack([c.cell_lon, c.cell_lat]))
    bad = c.coc_median <= 1.0  # untreated supply already exceeds a circulating limit: E*COC/(COC-1) undefined
    c["b_wue_l_kwh"] = (g.b_evap_l_kwh.to_numpy()[i] * c.coc_median / (c.coc_median - 1)).where(~bad)
    top = c.coc_limit_mode.value_counts().index[:3].tolist()  # palette cap: 3 categories on a map
    c["limit_cat"] = c.coc_limit_mode.where(c.coc_limit_mode.isin(top), "other")
    cats = top + ["other"]
    pretty = {"silica_mg_l": "silica", "ca_hardness_mg_l_caco3": "calcium hardness", "chloride_mg_l": "chloride",
              "sulfate_mg_l": "sulfate", "conductivity_us_cm": "conductivity", "alkalinity_mg_l_caco3": "alkalinity",
              "cap": "practical cap (10)", "other": "other / cap"}
    proj = ccrs.LambertConformal(central_longitude=-96, standard_parallels=(33, 45))
    fig = plt.figure(figsize=(9, 15))
    panels = (("coc_median", "Median cycles of concentration (GSA limits, cap 10)", "viridis", None),
              ("limit_cat", "Most common limiting constituent", None, cats),
              ("b_wue_l_kwh", "Design B WUE on local groundwater (L/kWh)", "YlGnBu", None))
    edge = GW_CELL_DEG / 2
    for k, (col, title, cmap, cat) in enumerate(panels):
        ax = fig.add_subplot(3, 1, k + 1, projection=proj)
        ax.set_extent([-125, -66.5, 24, 50], crs=ccrs.PlateCarree())
        ax.add_feature(cfeature.NaturalEarthFeature("physical", "land", "50m", facecolor="0.92", edgecolor="none"))
        ax.add_feature(cfeature.STATES.with_scale("50m"), edgecolor="0.55", linewidth=0.3)
        ax.coastlines("50m", color="0.4", linewidth=0.4)
        lon_v = np.arange(-125 + edge, -66.5, GW_CELL_DEG)
        lat_v = np.arange(24 + edge, 50, GW_CELL_DEG)
        grid = np.full((len(lat_v), len(lon_v)), np.nan)
        ii = np.round((c.cell_lat - lat_v[0]) / GW_CELL_DEG).astype(int)
        jj = np.round((c.cell_lon - lon_v[0]) / GW_CELL_DEG).astype(int)
        ok = (ii >= 0) & (ii < len(lat_v)) & (jj >= 0) & (jj < len(lon_v))
        vmin = vmax = None
        if cat:
            vals = c.limit_cat.map({x: n for n, x in enumerate(cat)}).to_numpy(float)
            cmap = ListedColormap(["#257de0", "#f47230", "#00b894", "#9aa5b1"][:len(cat)])
            vmin, vmax = -0.5, len(cat) - 0.5
        else:
            vals = c[col].where(~bad).to_numpy(float)
            vmin, vmax = (1.0, 10.0) if col == "coc_median" else (None, float(np.nanpercentile(vals, 95)))
            bgrid = np.full_like(grid, np.nan)
            bgrid[ii[ok & bad], jj[ok & bad]] = 1.0
            ax.pcolormesh(lon_v, lat_v, bgrid, cmap=ListedColormap(["0.35"]), shading="nearest",
                          transform=ccrs.PlateCarree(), zorder=2)
        grid[ii[ok], jj[ok]] = vals[ok]
        mesh = ax.pcolormesh(lon_v, lat_v, grid, cmap=cmap, shading="nearest", transform=ccrs.PlateCarree(),
                             vmin=vmin, vmax=vmax, zorder=2)
        if cat:
            cb = fig.colorbar(mesh, ax=ax, shrink=0.7, pad=0.02, ticks=range(len(cat)))
            cb.ax.set_yticklabels([pretty.get(x, x) for x in cat], fontsize=8)
        else:
            fig.colorbar(mesh, ax=ax, shrink=0.7, pad=0.02, extend="max" if col != "coc_median" else "neither")
            from matplotlib.patches import Patch
            ax.legend(handles=[Patch(color="0.35", label=f"needs treatment: COC <= 1 ({int(bad.sum())} cells)")],
                      loc="lower left", fontsize=7)
        ax.scatter([s["lon"] for s in SITES.values()], [s["lat"] for s in SITES.values()], s=22, marker="^",
                   facecolor="white", edgecolor="black", linewidth=0.8, transform=ccrs.PlateCarree(), zorder=4)
        ax.set_title(title, fontsize=10)
    fig.suptitle(f"U.S. groundwater as cooling-tower makeup: {int(c.n_wells.sum())} wells in {len(c)} cells "
                 f"of {GW_CELL_DEG} deg", fontsize=11, y=0.995)
    fig.text(0.02, 0.005, f"Nominal estimate from public data. Groundwater PROXY (USGS Killian et al. 2025, wells "
             f"sampled {GW_MIN_YEAR}+ with charge balance within 15%),\nnot the utility supply a data center would "
             "use. COC = min(limit / supply) over silica, Ca hardness, alkalinity, chloride, sulfate, conductivity. "
             "\nDesign B WUE uses the nearest global site's 2024 evaporation. Triangles = detailed sites.",
             fontsize=7, color="0.3")
    fig.tight_layout(rect=(0, 0.03, 1, 0.99))
    fig.savefig(out, dpi=200)
    plt.close(fig)
    print(f"Wrote {out}")


if __name__ == "__main__":
    plot_site_comparison()
    plot_tornado()
    if "--sites-only" in sys.argv:
        sys.exit()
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
                     f"Leung & Moore tower evaporation (USGS SIR 2013-5188 eq. 8, L/G 1.5), fixed COC = {coc:g} "
                     "scenario (no global water-quality data).")
    plot_map(df, "b_wue_l_kwh", "Design B WUE (L/kWh, withdrawal)", "YlGnBu",
             RESULTS / "map_design_b_wue_2024.png", note=design_b_note)
    plot_design_choice(df, coc=coc)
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
    if GW_CSV.exists() and ("--refresh" in sys.argv or not GW_CELLS_CSV.exists()):
        groundwater_coc_cells()
    if GW_CELLS_CSV.exists():
        plot_groundwater(df)
