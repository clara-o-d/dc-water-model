"""Build tableau/cooling_water.twbx (data extracts plus dashboard) from the committed results.

Needs no weather cache.  Run: pip install tableauhyperapi, then python tableau_export.py"""

import tempfile
import zipfile
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from xml.sax.saxutils import quoteattr as q

import pandas as pd
import tableauhyperapi as th

import assumptions as a
from maps import SITE_ORDER, _site_label

HERE = Path(__file__).parent
RESULTS, OUT = HERE / "results", HERE / "tableau"
DESIGN = {"A": "Outside air", "B": "Cooling tower", "C": "Liquid loop"}
COLOR = {"Outside air": "#2a6fb0", "Cooling tower": "#d98a00", "Liquid loop": "#6d9a2b"}
COST = {"water_usd": "Water", "wastewater_usd": "Wastewater", "energy_usd": "Electricity used", "demand_usd": "Peak demand"}
COST_COLOR = {"Water": "#1f8a84", "Wastewater": "#8cc7c2", "Electricity used": "#c9c4bb", "Peak demand": "#8a847a"}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
MAP_COC = 4  # same as the report's global maps


def tables():
    run = pd.read_csv(RESULTS / "sites_detail.csv")
    run = run[(run.param == "default") & (run.supply != "recycled")]
    towns = pd.DataFrame({
        "Town": run.site.map(lambda s: _site_label(s, "potable")), "Design": run.design.map(DESIGN), "Year": run.year,
        "Liters per kWh": run.wue_l_kwh.round(4), "Water drawn (m3)": run.withdrawal_m3.round(0), "PUE": run.pue_full.round(4),
        "Basin water stress": run.site.map(lambda s: a.SITE_STRESS[s]["label"])})
    assert len(towns) == len(SITE_ORDER) * 3 * 5 and not towns.duplicated(["Town", "Design", "Year"]).any()

    m = pd.read_csv(RESULTS / "austin_monthly.csv")
    austin = m.melt(["design", "year", "month", "peak_kw"], list(COST), "Cost", "Dollars")
    austin = pd.DataFrame({"Design": austin.design.map(DESIGN), "Year": austin.year, "Month": austin.month.map(lambda i: MONTHS[i - 1]),
                           "Cost": austin.Cost.map(COST), "Million dollars": (austin.Dollars / 1e6).round(6), "Peak MW": (austin.peak_kw / 1e3).round(2)})
    # bar labels only for electricity: the water slices are too thin to hold a number
    austin["Label"] = austin["Million dollars"].where(austin.Cost.isin(["Electricity used", "Peak demand"]))
    assert abs(austin["Million dollars"].sum() - m[list(COST)].to_numpy().sum() / 1e6) < 0.001

    g = pd.read_csv(RESULTS / "global_sites_2024.csv")
    grid = pd.DataFrame({"Latitude": g.lat, "Longitude": g.lon, "Elevation (m)": g.elevation_m,
                         **{DESIGN[d]: (g[f"{d.lower()}_evap_l_kwh"] * MAP_COC / (MAP_COC - 1)).round(4) for d in "ABC"}})
    return {"towns": towns, "austin": austin, "grid": grid}


# ---- workbook XML (18.1 format, like Tableau's own sample workbooks; newer versions upgrade it on opening) ----
TYPES = {"int64": "integer", "float64": "real"}
YEAR, MAPD = "[Parameters].[Year Parameter]", "[Parameters].[Design Parameter]"
CALC = {"towns": [("In year", "boolean", f"[Year] = {YEAR}")], "austin": [("In year", "boolean", f"[Year] = {YEAR}")],
        "grid": [("Water use", "real", f"CASE {MAPD} " + " ".join(f"WHEN '{d}' THEN [{d}]" for d in COLOR) + " END")]}
FORMAT = {"Liters per kWh": "n#,##0.00;-#,##0.00", "Water use": "n#,##0.00;-#,##0.00", "Peak MW": "n#,##0;-#,##0", **dict.fromkeys(["Million dollars", "Label"], 'c"$"#,##0.0;-"$"#,##0.0')}
SORT = {"Town": [_site_label(s, "potable") for s in SITE_ORDER], "Design": list(COLOR), "Cost": list(COST_COLOR), "Month": MONTHS}
DIMS = {"Year", "Latitude", "Longitude"}


def column(name, dtype, formula=None):
    num = dtype in ("integer", "real")
    dim = not num or name in DIMS
    geo = f" semantic-role='[Geographical].[{name}]'" if name in ("Latitude", "Longitude") else ""
    kind = "quantitative" if num and name != "Year" else "ordinal" if num else "nominal"
    fmt = f" default-format={q(FORMAT[name])}" if name in FORMAT else ""
    head = f"<column datatype='{dtype}'{fmt} name={q(f'[{name}]')} role='{'dimension' if dim else 'measure'}'{geo} type='{kind}'"
    return head + (f"><calculation class='tableau' formula={q(formula)} /></column>" if formula else " />")


def fields(key, df):
    return {**{c: (column(c, TYPES.get(str(t), "string"))) for c, t in df.dtypes.items()},
            **{n: column(n, t, f) for n, t, f in CALC[key]}}


def palette(field, colors):
    maps = "".join(f"<map to='{c}'><bucket>&quot;{k}&quot;</bucket></map>" for k, c in colors.items())
    return f"<encoding attr='color' field='[none:{field}:nk]' type='palette'>{maps}</encoding>"


def datasource(key, df):
    pal = {"towns": palette("Design", COLOR), "austin": palette("Design", COLOR) + palette("Cost", COST_COLOR), "grid": ""}[key]
    inst = "".join(instance(f, "none", "nk") for f in {"towns": ["Design"], "austin": ["Design", "Cost"], "grid": []}[key])
    style = f"<style><style-rule element='mark'>{pal}</style-rule></style>" if pal else ""
    return (f"<datasource caption='{key}' inline='true' name='federated.{key}' version='18.1'><connection class='federated'>"
            f"<named-connections><named-connection caption='{key}' name='hyper.{key}'>"
            f"<connection authentication='auth-none' author-locale='en_US' class='hyper' dbname='Data/{key}.hyper' default-settings='yes' "
            f"port='' sslmode='' username='tableau_internal_user' /></named-connection></named-connections>"
            f"<relation connection='hyper.{key}' name='Extract' table='[Extract].[Extract]' type='table' /></connection>"
            f"<aliases enabled='yes' />{''.join(fields(key, df).values())}{inst}{style}</datasource>")


def instance(field, deriv, suffix):
    kind = {"qk": "quantitative", "ok": "ordinal", "nk": "nominal"}[suffix]
    name = {"none": "None", "sum": "Sum", "max": "Max", "avg": "Avg"}[deriv]
    return f"<column-instance column={q(f'[{field}]')} derivation='{name}' name={q(f'[{deriv}:{field}:{suffix}]')} pivot='key' type='{kind}' />"


def ref(key, field, deriv="none", suffix="nk"):
    return f"[federated.{key}].[{deriv}:{field}:{suffix}]"


def params(which):
    year = ("<column caption='Weather year' datatype='integer' default-format='n0;-0' name='[Year Parameter]' param-domain-type='list' role='measure' "
            "type='quantitative' value='2024'><calculation class='tableau' formula='2024' /><members>"
            + "".join(f"<member value='{y}' />" for y in range(2020, 2025)) + "</members></column>")
    design = ("<column caption='Design on the map' datatype='string' name='[Design Parameter]' param-domain-type='list' role='measure' "
              "type='nominal' value='&quot;Outside air&quot;'><calculation class='tableau' formula='&quot;Outside air&quot;' /><members>"
              + "".join(f"<member value='&quot;{d}&quot;' />" for d in COLOR) + "</members></column>")
    return "".join({"year": year, "design": design}[w] for w in which)


OFF = "".join(f"<format attr='line-visibility' scope='{x}' value='off' />" for x in ("rows", "cols"))
PLAIN = (f"<style-rule element='gridline'>{OFF}</style-rule><style-rule element='zeroline'>{OFF}</style-rule><style-rule element='table-div'>{OFF}</style-rule>"
         "<style-rule element='worksheet'><format attr='display-field-labels' scope='rows' value='false' />"
         "<format attr='display-field-labels' scope='cols' value='false' /></style-rule>")


def heading(title, sub):
    return (f"<run bold='true' fontcolor='#222222' fontname='Georgia' fontsize='13'>{title}</run><run>\u00c6&#10;</run>"
            f"<run fontcolor='#6b6b6b' fontsize='9'>{sub}</run>")


def no_axis(field, scope):
    """Hide an axis whose marks already carry their values."""
    return f"<style-rule element='axis'><format attr='display' class='0' field='{field}' scope='{scope}' value='false' /></style-rule>"


def sheet(name, title, key, df, used, rows, cols, mark, enc, param, *, year=True, style="", is_map=False):
    """used: (field, derivation, suffix) for every pill on the sheet.

    The sheet's own data source must be listed before Parameters: Tableau treats the first one as primary and draws nothing otherwise."""
    used = used + ([("In year", "none", "nk")] if year else [])
    fs = fields(key, df)
    names = list(dict.fromkeys([u[0] for u in used] + (["Year"] if year else []) + (list(COLOR) if is_map else [])))
    deps = "".join(fs[n] for n in names) + "".join(instance(*u) for u in used)
    sorts = "".join(f"<manual-sort column={q(ref(key, u[0]))} direction='ASC'><dictionary>"
                   + "".join(f"<bucket>&quot;{b}&quot;</bucket>" for b in SORT[u[0]]) + "</dictionary></manual-sort>" for u in used if u[0] in SORT)
    filt = (f"<filter class='categorical' column='{ref(key, 'In year')}'><groupfilter function='member' level='[none:In year:nk]' member='true' /></filter>{sorts}"
            f"<slices><column>{ref(key, 'In year')}</column></slices>") if year else sorts
    return (f"<worksheet name={q(name)}><layout-options><title><formatted-text>{heading(*title)}</formatted-text></title></layout-options>"
            f"<table><view><datasources><datasource caption='{key}' name='federated.{key}' /><datasource name='Parameters' /></datasources>"
            + ("<mapsources><mapsource name='Tableau' /></mapsources>" if is_map else "")
            + f"<datasource-dependencies datasource='Parameters'>{params([param])}</datasource-dependencies>"
            f"<datasource-dependencies datasource='federated.{key}'>{deps}</datasource-dependencies>{filt}<aggregation value='true' /></view>"
            f"<style>{style}{PLAIN if not is_map else ''}</style><panes><pane><view><breakdown value='auto' /></view><mark class='{mark}' /><encodings>{enc}</encodings>"
            + ("<style><style-rule element='mark'><format attr='mark-labels-show' value='true' />"
               + "</style-rule></style>" if "<text" in enc else "")
            + ("<style><style-rule element='mark'><format attr='size' value='0.16' /><format attr='has-stroke' value='false' /></style-rule></style>" if is_map else "")
            + f"</pane></panes><rows>{rows}</rows><cols>{cols}</cols></table><simple-id uuid='{{{str(uuid5(NAMESPACE_URL, name)).upper()}}}' /></worksheet>")


def workbook(t):
    ramp = ("<style-rule element='mark'><encoding attr='color' field='" + ref("grid", "Water use", "avg", "qk") + "' type='custom-interpolated'>"
            "<color-palette custom='true' name='' type='ordered-sequential'>"
            "<color>#dbe7f1</color><color>#8dbadd</color><color>#4b8cc6</color><color>#2a6fb0</color><color>#1d5085</color><color>#143c66</color></color-palette></encoding></style-rule>")
    lit, usd, mw = ref("towns", "Liters per kWh", "sum", "qk"), ref("austin", "Million dollars", "sum", "qk"), ref("austin", "Peak MW", "max", "qk")
    design = ref("austin", "Design")
    zoom_y = (f"<style-rule element='axis'><encoding attr='space' class='0' field='{mw}' field-type='quantitative' max='52' min='30' range-type='fixed' scope='rows' type='space' />"
              f"<format attr='title' class='0' field='{mw}' scope='rows' value='' /></style-rule>")
    sheets = {
        "Map": sheet("Map", ("Hot, dry places need the most water", "Liters per kWh for the design above, 2024 weather. The scale changes with the design."), "grid", t["grid"],
                     [("Latitude", "none", "qk"), ("Longitude", "none", "qk"), ("Water use", "avg", "qk")],
                     ref("grid", "Latitude", suffix="qk"), ref("grid", "Longitude", suffix="qk"), "Circle",
                     f"<color column='{ref('grid', 'Water use', 'avg', 'qk')}' />", "design", year=False, style=ramp, is_map=True),
        "Towns": sheet("Towns", ("Cooling towers use far more water in every town", "Liters of water per kWh of computing"), "towns", t["towns"],
                       [("Town", "none", "nk"), ("Design", "none", "nk"), ("Liters per kWh", "sum", "qk")],
                       f"({ref('towns', 'Town')} / {ref('towns', 'Design')})", lit, "Bar",
                       f"<color column='{ref('towns', 'Design')}' /><text column='{lit}' />", "year", style=no_axis(lit, "cols")),
        "Austin cost": sheet("Austin cost", ("But water is a small part of the bill", "Austin utility costs, million dollars per year"), "austin", t["austin"],
                             [("Design", "none", "nk"), ("Cost", "none", "nk"), ("Million dollars", "sum", "qk"), ("Label", "sum", "qk")],
                             design, usd, "Bar", f"<color column='{ref('austin', 'Cost')}' /><text column='{ref('austin', 'Label', 'sum', 'qk')}' />", "year", style=no_axis(usd, "cols")),
        "Austin peak": sheet("Austin peak", ("Outside air needs more power in summer", "Austin peak power each month, MW (axis does not start at zero)"), "austin", t["austin"],
                             [("Month", "none", "nk"), ("Design", "none", "nk"), ("Peak MW", "max", "qk")],
                             mw, ref("austin", "Month"), "Line", f"<color column='{design}' />", "year", style=zoom_y),
    }

    def zone(i, x, y, w, h, attrs="", body=""):
        return f"<zone h='{h}' id='{i}' w='{w}' x='{x}' y='{y}'{attrs}>{body}</zone>"

    ctrl = " mode='compact' type-v2='paramctrl' param='{}'"
    title = "<formatted-text><run bold='true' fontcolor='#222222' fontname='Georgia' fontsize='22'>How much water does it take to cool a data center?</run></formatted-text>"
    intro = ("<formatted-text><run fontcolor='#444444' fontsize='10'>I modeled three ways to cool a 30 MW data center, using public weather data and utility rates. "
             "These are my estimates, not any company's data. Clara Drysdale, December 2026</run></formatted-text>")
    zones = "".join([
        zone(3, 1000, 1000, 98000, 6500, " type-v2='text'", title), zone(4, 1000, 7500, 98000, 5000, " type-v2='text'", intro),
        zone(5, 1000, 13000, 20000, 6500, ctrl.format(YEAR)), zone(6, 52000, 13000, 22000, 6500, ctrl.format(MAPD)),
        zone(9, 78000, 13000, 21000, 6500, f" name='Map' type-v2='color' param='{ref('grid', 'Water use', 'avg', 'qk')}'"),
        zone(7, 1000, 20000, 48000, 42000, " name='Towns'"), zone(8, 52000, 20000, 47000, 42000, " name='Map'"),
        zone(10, 1000, 64000, 35000, 35000, " name='Austin cost'"),
        zone(11, 36000, 69000, 14000, 20000, f" name='Austin cost' type-v2='color' param='{ref('austin', 'Cost')}'"),
        zone(12, 52000, 64000, 34000, 35000, " name='Austin peak'"),
        zone(13, 86000, 69000, 13000, 20000, f" name='Austin peak' type-v2='color' param='{design}'")])
    dash = "Cooling dashboard"
    wins = (f"<window class='dashboard' maximized='true' name='{dash}'><viewpoints>" + "".join(f"<viewpoint name='{n}'><zoom type='entire-view' /></viewpoint>" for n in sheets)
            + "</viewpoints><active id='-1' /></window>" + "".join(f"<window class='worksheet' name='{n}'><cards /></window>" for n in sheets))
    return ("<?xml version='1.0' encoding='utf-8' ?>\n<workbook original-version='18.1' source-build='0.0.0 (0000.0.0.0)' source-platform='mac' "
            "version='18.1' xmlns:user='http://www.tableausoftware.com/xml/user'><document-format-change-manifest><SheetIdentifierTracking /><SortTagCleanup /><WindowsPersistSimpleIdentifiers />"
            "</document-format-change-manifest><datasources><datasource hasconnection='false' inline='true' name='Parameters' version='18.1'>"
            f"<aliases enabled='yes' />{params(['year', 'design'])}</datasource>{''.join(datasource(k, d) for k, d in t.items())}</datasources>"
            f"<mapsources><mapsource name='Tableau' /></mapsources><worksheets>{''.join(sheets.values())}</worksheets>"
            f"<dashboards><dashboard name='{dash}'><style /><size maxheight='850' maxwidth='1150' minheight='850' minwidth='1150' />"
            f"<zones>{zone(2, 0, 0, 100000, 100000, chr(32) + 'type-v2=' + chr(39) + 'layout-basic' + chr(39), zones)}</zones>"
            f"<simple-id uuid='{{{str(uuid5(NAMESPACE_URL, dash)).upper()}}}' /></dashboard></dashboards><windows>{wins}</windows></workbook>\n")


def write_extract(path, df):
    kind = {"int64": th.SqlType.big_int(), "float64": th.SqlType.double()}
    table = th.TableDefinition(th.TableName("Extract", "Extract"),
                               [th.TableDefinition.Column(c, kind.get(str(t), th.SqlType.text())) for c, t in df.dtypes.items()])
    with th.HyperProcess(th.Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={"log_config": ""}) as hp, \
            th.Connection(hp.endpoint, path, th.CreateMode.CREATE_AND_REPLACE) as con:
        con.catalog.create_schema("Extract")
        con.catalog.create_table(table)
        with th.Inserter(con, table) as ins:
            ins.add_rows(df.astype(object).where(df.notna(), None).itertuples(index=False, name=None))
            ins.execute()


def main():
    t = tables()
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(OUT / "cooling_water.twbx", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("cooling_water.twb", workbook(t))
        for k, df in t.items():
            write_extract(Path(tmp, f"{k}.hyper"), df)
            z.write(Path(tmp, f"{k}.hyper"), f"Data/{k}.hyper")
    print({k: len(d) for k, d in t.items()}, "->", OUT / "cooling_water.twbx")


if __name__ == "__main__":
    main()
