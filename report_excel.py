"""Load the model results into SQLite, run queries.sql, and write results/water_report.xlsx.

Needs no weather cache: everything comes from the committed results/*.csv.  Run: python report_excel.py"""

import re
import sqlite3
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo

import assumptions as a
from maps import SITE_ORDER, TORNADO_PARAMS, _site_label

HERE = Path(__file__).parent
RESULTS = HERE / "results"
LABEL = "Nominal estimate from public data. Not AWS internal numbers."


def load_db():
    """In-memory SQLite database of the committed result files; table list is at the top of queries.sql."""
    con = sqlite3.connect(":memory:")
    site = pd.DataFrame([{"site": s, "site_name": _site_label(s, "potable"), "state": s[-2:].upper(), **a.SITES[s],
                          "bws_raw": a.SITE_STRESS[s]["bws_raw"], "bws_cat": a.SITE_STRESS[s]["bws_cat"],
                          "bws_label": a.SITE_STRESS[s]["label"]} for s in SITE_ORDER])
    ranges = pd.DataFrame([{"design": d, "param": p, "param_label": lab, "low": float(lo), "high": float(hi)}
                           for d, ps in TORNADO_PARAMS.items() for p, (lab, lo, hi) in ps.items()])
    tables = {"site": site, "param_range": ranges,
              "run": pd.read_csv(RESULTS / "sites_detail.csv"),
              "summary": pd.read_csv(RESULTS / "summary.csv"),
              "elev": pd.read_csv(RESULTS / "elevation_sites.csv").rename(columns={"case": "case_name"}),
              "grid": pd.read_csv(RESULTS / "global_sites_2024.csv")}
    for name, df in tables.items():
        df.to_sql(name, con, index=False)
    return con


def run_queries(con):
    """{name: (question, DataFrame)} for each '-- name:' block in queries.sql."""
    blocks = re.split(r"^-- name: (\w+)\n", (HERE / "queries.sql").read_text(), flags=re.M)[1:]
    out = {}
    for name, body in zip(blocks[::2], blocks[1::2]):
        notes = [ln[3:] for ln in body.splitlines() if ln.startswith("-- ")]
        out[name] = (" ".join(n for n in notes if not n.startswith("(")), pd.read_sql(body, con))
    return out


FONT = "Arial"
INPUT = PatternFill("solid", fgColor="FFF2CC")
HEAD = PatternFill("solid", fgColor="1F4E79")
LINE = Border(bottom=Side(style="thin", color="BFBFBF"))


def put(ws, ref, value, *, fmt=None, bold=False, color="000000", size=10, fill=None):
    c = ws[ref]
    c.value, c.font = value, Font(name=FONT, size=size, bold=bold, color=color)
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    return c


def header(ws, row, labels):
    for j, lab in enumerate(labels, 1):
        put(ws, f"{get_column_letter(j)}{row}", lab, bold=True, color="FFFFFF", fill=HEAD).alignment = Alignment(
            wrap_text=True, vertical="center", horizontal="left" if j == 1 else "center")


def num_format(col, s):
    if not pd.api.types.is_numeric_dtype(s):
        return "General"
    if col in ("year", "low", "high", "setpoint_c"):
        return "General"
    if pd.api.types.is_integer_dtype(s) or col.endswith("_m3") or "hours" in col:
        return "#,##0"
    if "pct" in col:
        return "0.0"
    return "0.00" if col == "coc" else "0.0000"


def query_sheet(wb, name, question, df):
    """One SQL result as a filterable Excel table starting at A4."""
    ws = wb.create_sheet(name)
    put(ws, "A1", question, bold=True, size=11)
    put(ws, "A2", f"{LABEL} Source: query '{name}' in queries.sql.", color="7F7F7F", size=9)
    for j, col in enumerate(df.columns, 1):
        L = get_column_letter(j)
        put(ws, f"{L}4", col, bold=True, color="FFFFFF", fill=HEAD)
        fmt = num_format(col, df[col])
        for i, v in enumerate(df[col].tolist(), 5):
            put(ws, f"{L}{i}", None if pd.isna(v) else v, fmt=fmt)
        longest = max([len(col) + 3] + [len(v) for v in df[col] if isinstance(v, str)])
        ws.column_dimensions[L].width = min(max(longest + 1, 11), 42)
    t = Table(displayName=f"tbl_{name}", ref=f"A4:{get_column_letter(len(df.columns))}{len(df) + 4}")
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=True)
    ws.add_table(t)
    ws.freeze_panes = "A5"
    return ws


def scenario_sheet(wb, sc):
    """What-if calculator: pick a site, supply, load and COC; every result is a live formula on the scorecard sheet."""
    ws = wb.create_sheet("Scenario")
    ws.sheet_view.showGridLines = False
    put(ws, "A1", "Cooling water scenario", bold=True, size=14)
    put(ws, "A2", f"{LABEL} Change the yellow cells; everything else recalculates. 2024 weather.", color="7F7F7F", size=9)
    inputs = [("Site", "Austin, TX", "General", "Pick from the list"),
              ("Water supply", "potable", "General", "Recycled is modeled only at Hayward (only published effluent data)"),
              ("IT load (MW)", a.Q_IT_KW["value"] / 1000, "0.0", "Assumption: 30 MW. Water and energy scale linearly with load"),
              ("Cycles of concentration override", None, "0.0",
               "Blank = the site's water-quality limit. Allowed: 1.5 to 10. Above the site limit means treating the water"),
              ("Replenishment target", 1.0, "0%", "100% = water positive under AWS's methodology")]
    for r, (lab, v, fmt, note) in enumerate(inputs, 4):
        put(ws, f"A{r}", lab)
        put(ws, f"B{r}", v, fmt=fmt, color="0000FF", fill=INPUT).alignment = Alignment(horizontal="right")
        put(ws, f"C{r}", note, color="7F7F7F", size=9)
    for ref, nm in (("B4", "in_site"), ("B5", "in_supply"), ("B6", "in_load_mw"), ("B7", "in_coc"), ("B8", "in_target")):
        wb.defined_names[nm] = DefinedName(nm, attr_text=f"Scenario!${ref[0]}${ref[1]}")
    names = sorted(sc.site_name.unique())
    for ref, dv in (("B4", DataValidation(type="list", formula1="Lists!$A$2:$A$%d" % (len(names) + 1))),
                    ("B5", DataValidation(type="list", formula1='"potable,recycled"')),
                    ("B6", DataValidation(type="decimal", operator="between", formula1="0.1", formula2="1000")),
                    ("B7", DataValidation(type="decimal", operator="between", formula1="1.5",
                                          formula2=str(a.COC_CAP["value"]), allow_blank=True)),
                    ("B8", DataValidation(type="decimal", operator="between", formula1="0", formula2="2"))):
        dv.showErrorMessage = True
        ws.add_data_validation(dv)
        dv.add(ref)

    put(ws, "A10", '=IF(ISNA(MATCH(in_site&"|A|"&in_supply,scorecard!$A:$A,0)),"No water-quality data for this supply at "'
                   '&in_site&". Choose potable.",in_site&", "&in_supply&" supply")', bold=True, size=11)
    header(ws, 11, ["", "A: outside air + evaporative", "B: chiller + cooling tower", "C: liquid loop + dry cooler"])
    ws.row_dimensions[11].height = 30
    put(ws, "A12", "Design code", color="7F7F7F", size=9)
    last = get_column_letter(len(sc.columns))
    rng = f"scorecard!$A$5:${last}${len(sc) + 4}"
    hdr = f"scorecard!$A$4:${last}$4"

    def look(c, col):
        return f'VLOOKUP(in_site&"|"&{c}$12&"|"&in_supply,{rng},MATCH("{col}",{hdr},0),FALSE)'

    rows = [  # label, formula per column, format
        ("Evaporation (L/kWh IT)", lambda c: look(c, "evap_l_kwh"), "0.000"),
        ("Cycles of concentration used", lambda c: f'IF(in_coc="",{look(c, "coc")},in_coc)', "0.0"),
        ("WUE, withdrawal (L/kWh IT)", lambda c: f"{c}13*{c}14/({c}14-1)", "0.000"),
        ("Withdrawal (m³/yr)", lambda c: f"{c}15*in_load_mw*Lists!$D$2", "#,##0"),
        ("Consumption (m³/yr)", lambda c: f"{look(c, 'consumption_l_kwh')}*in_load_mw*Lists!$D$2", "#,##0"),
        ("Facility energy (MWh/yr)", lambda c: f"{look(c, 'pue_full')}*in_load_mw*Lists!$D$2", "#,##0"),
        ("Replenishment needed (m³/yr)", lambda c: f'{c}16*IF(in_supply="recycled",0,in_target)', "#,##0"),
        ("Must replenish in the same basin?",
         lambda c: f'IF(AND({c}19>0,{c}16>Lists!$D$3,{look(c, "bws_cat")}>=3),"Yes, if High stress counts as scarce","No")',
         "General"),
        ("Water rank (1 = least)", lambda c: f"RANK({c}16,$B$16:$D$16,1)", "0"),
        ("Extra withdrawal vs. best design (m³/yr)", lambda c: f"{c}16-MIN($B$16:$D$16)", "#,##0"),
    ]
    for c, d in zip("BCD", "ABC"):
        put(ws, f"{c}12", d, color="7F7F7F", size=9).alignment = Alignment(horizontal="right")
    for r, (lab, f, fmt) in enumerate(rows, 13):
        put(ws, f"A{r}", lab).border = LINE
        for c in "BCD":
            cell = put(ws, f"{c}{r}", f'=IFERROR({f(c)},"n/a")', fmt=fmt)
            cell.alignment, cell.border = Alignment(horizontal="right", wrap_text=True), LINE
    ws.row_dimensions[20].height = 28
    ws.conditional_formatting.add("B13:D22", FormulaRule(formula=["B$21=1"], fill=PatternFill("solid", bgColor="DDEBF7")))
    put(ws, "A23", "Blue shading = lowest withdrawal. Design C needs liquid-cooled servers, so it is not a drop-in swap for A or B.",
        color="7F7F7F", size=9)
    ch = BarChart()
    ch.type, ch.style, ch.height, ch.width = "bar", 10, 6.5, 19
    ch.title, ch.legend = "Withdrawal by design (m³/yr)", None
    ch.title.overlay = False
    ch.add_data(Reference(ws, min_col=2, max_col=4, min_row=16), from_rows=True, titles_from_data=False)
    ch.set_categories(Reference(ws, min_col=2, max_col=4, min_row=11))
    ch.series[0].graphicalProperties.solidFill = "1F4E79"
    ch.roundedCorners, ch.gapWidth = False, 60
    ch.x_axis.delete = ch.y_axis.delete = False
    ch.x_axis.scaling.orientation = "maxMin"
    ch.y_axis.number_format = "#,##0"
    ws.add_chart(ch, "A25")
    for c, w in zip("ABCD", (40, 30, 30, 30)):
        ws.column_dimensions[c].width = w


METRICS = ["wue_l_kwh", "withdrawal_m3", "consumption_l_kwh", "pue_full", "trim_hours", "replenish_m3"]


def matrix_sheet(wb, sc):
    """Site x design table for a chosen metric: SUMIFS over a column picked with INDEX/MATCH."""
    ws = wb.create_sheet("Site matrix")
    ws.sheet_view.showGridLines = False
    put(ws, "A1", "Every site by design", bold=True, size=14)
    put(ws, "A2", f"{LABEL} 30 MW, 2024 weather, potable supply. Pick the metric in the yellow cell.", color="7F7F7F", size=9)
    put(ws, "A4", "Metric")
    put(ws, "B4", METRICS[0], color="0000FF", fill=INPUT)
    dv = DataValidation(type="list", formula1='"%s"' % ",".join(METRICS))
    dv.showErrorMessage = True
    ws.add_data_validation(dv)
    dv.add("B4")
    header(ws, 6, ["Site", "A", "B", "C", "Lowest design", "B ÷ A"])
    n, last = len(sc) + 4, get_column_letter(len(sc.columns))
    col = {c: get_column_letter(j) for j, c in enumerate(sc.columns, 1)}
    names = sorted(sc.site_name.unique())
    pick = f"INDEX(scorecard!$A$5:${last}${n},0,MATCH($B$4,scorecard!$A$4:${last}$4,0))"
    for r, nm in enumerate(names, 7):
        put(ws, f"A{r}", nm)
        for c in "BCD":
            put(ws, f"{c}{r}", f"=SUMIFS({pick},scorecard!${col['site_name']}$5:${col['site_name']}${n},$A{r},"
                               f"scorecard!${col['design']}$5:${col['design']}${n},{c}$6,"
                               f"scorecard!${col['supply_class']}$5:${col['supply_class']}${n},\"potable\")",
                fmt="[>=100]#,##0;[>=10]0.0;0.000")
        put(ws, f"E{r}", f"=INDEX($B$6:$D$6,MATCH(MIN(B{r}:D{r}),B{r}:D{r},0))").alignment = Alignment(horizontal="center")
        put(ws, f"F{r}", f'=IF(B{r}=0,"n/a",C{r}/B{r})', fmt='0.0"x"').alignment = Alignment(horizontal="right")
        ws.conditional_formatting.add(f"B{r}:D{r}", ColorScaleRule(start_type="min", start_color="FFFFFF",
                                                                   end_type="max", end_color="9DC3E6"))
    r = 7 + len(names)
    put(ws, f"A{r}", "Average", bold=True)
    for c in "BCD":
        put(ws, f"{c}{r}", f"=AVERAGE({c}7:{c}{r - 1})", fmt="[>=100]#,##0;[>=10]0.0;0.000", bold=True)
    put(ws, f"A{r + 2}", "Shading compares designs within a row. Umatilla and New Carlisle use USGS source-water proxies for "
                         "water quality.", color="7F7F7F", size=9)
    for c, w in zip("ABCDEF", (24, 22, 16, 16, 16, 12)):
        ws.column_dimensions[c].width = w


def austin_sheets(wb):
    """Austin utility bill: rates are inputs, monthly bills are formulas, and the summary adds them up by design."""
    m = pd.read_csv(RESULTS / "austin_monthly.csv")
    ws, dt = wb.create_sheet("Austin cost"), wb.create_sheet("austin_monthly")
    ws.sheet_view.showGridLines = False
    put(ws, "A1", "Austin utility cost by cooling design", bold=True, size=14)
    put(ws, "A2", f"{LABEL} 30 MW IT load. Rates effective Oct 1, 2026. Excludes construction, chemicals and fixed "
                  "monthly charges.", color="7F7F7F", size=9)
    labels = {"water_offpeak_usd_kgal": "Water, Nov-Jun ($/1,000 gal)", "water_peak_usd_kgal": "Water, Jul-Oct ($/1,000 gal)",
              "water_fees_usd_kgal": "Water fees ($/1,000 gal)", "wastewater_usd_kgal": "Wastewater incl. fees ($/1,000 gal)",
              "energy_usd_kwh": "Electric energy ($/kWh)", "demand_usd_kw_month": "Electric peak demand ($/kW-month)"}
    put(ws, "A4", "Weather year")
    put(ws, "B4", 2024, color="0000FF", fill=INPUT)
    dv = DataValidation(type="list", formula1='"2020,2021,2022,2023,2024"')
    dv.showErrorMessage = True
    ws.add_data_validation(dv)
    dv.add("B4")
    for r, (k, lab) in enumerate(labels.items(), 5):
        put(ws, f"A{r}", lab)
        put(ws, f"B{r}", a.AUSTIN_RATES[k]["value"], fmt="0.00000" if k == "energy_usd_kwh" else "0.00", color="0000FF", fill=INPUT)
        put(ws, f"C{r}", a.AUSTIN_RATES[k]["source"], color="7F7F7F", size=8)
    put(ws, "A11", "m³ per 1,000 gal")
    put(ws, "B11", a.GAL_M3 * 1e3, fmt="0.000000")

    n = len(m) + 4
    put(dt, "A1", "Monthly model results and utility cost at Austin", bold=True, size=11)
    put(dt, "A2", f"{LABEL} Columns H to K are formulas on the rates in 'Austin cost'.", color="7F7F7F", size=9)
    cols = ["design", "year", "month", "withdrawal_m3", "consumption_m3", "energy_mwh", "peak_kw",
            "water_usd", "wastewater_usd", "energy_usd", "demand_usd"]
    for j, col in enumerate(cols, 1):
        L = get_column_letter(j)
        put(dt, f"{L}4", col, bold=True, color="FFFFFF", fill=HEAD)
        dt.column_dimensions[L].width = 17
        if j <= 7:
            for i, v in enumerate(m[col].tolist(), 5):
                put(dt, f"{L}{i}", v, fmt="#,##0" if j > 3 else "General")
    R = "'Austin cost'!$B$"
    for i in range(5, n + 1):
        for L, f in (("H", f"=D{i}/{R}11*(IF(AND(C{i}>=7,C{i}<=10),{R}6,{R}5)+{R}7)"), ("I", f"=(D{i}-E{i})/{R}11*{R}8"),
                     ("J", f"=F{i}*1000*{R}9"), ("K", f"=G{i}*{R}10")):
            put(dt, f"{L}{i}", f, fmt="$#,##0")
    dt.freeze_panes = "A5"

    header(ws, 13, ["Annual cost, chosen year", "A: outside air + evaporative", "B: chiller + cooling tower",
                    "C: liquid loop + dry cooler", "A saves vs. B", "C saves vs. A"])
    ws.row_dimensions[13].height = 30
    crit = lambda c, yr: f"austin_monthly!$A$5:$A${n},{c}$14,austin_monthly!$B$5:$B${n},{yr}"
    put(ws, "A14", "Design code", color="7F7F7F", size=9)
    for c, d in zip("BCD", "ABC"):
        put(ws, f"{c}14", d, color="7F7F7F", size=9).alignment = Alignment(horizontal="right")
    for r, (lab, col) in enumerate((("Water", "H"), ("Wastewater", "I"), ("Electric energy", "J"), ("Electric peak demand", "K")), 15):
        put(ws, f"A{r}", lab)
        for c in "BCD":
            put(ws, f"{c}{r}", f"=SUMIFS(austin_monthly!${col}$5:${col}${n},{crit(c, '$B$4')})", fmt="$#,##0")
    put(ws, "A19", "Total", bold=True)
    for c in "BCD":
        put(ws, f"{c}19", f"=SUM({c}15:{c}18)", fmt="$#,##0", bold=True)
    header(ws, 21, ["Total by weather year", "A", "B", "C", "A saves vs. B", "C saves vs. A"])
    for r, yr in enumerate(range(2020, 2025), 22):
        put(ws, f"A{r}", yr).alignment = Alignment(horizontal="left")
        for c in "BCD":
            put(ws, f"{c}{r}", "=" + "+".join(f"SUMIFS(austin_monthly!${x}$5:${x}${n},{crit(c, f'$A{r}')})" for x in "HIJK"),
                fmt="$#,##0")
    for r in [*range(15, 20), *range(22, 27)]:
        put(ws, f"E{r}", f"=C{r}-B{r}", fmt="$#,##0;-$#,##0", bold=r == 19)
        put(ws, f"F{r}", f"=B{r}-D{r}", fmt="$#,##0;-$#,##0", bold=r == 19)
    for c, w in zip("ABCDEF", (36, 26, 26, 26, 16, 16)):
        ws.column_dimensions[c].width = w


def build(out=RESULTS / "water_report.xlsx"):
    con = load_db()
    res = run_queries(con)
    sc = res["scorecard"][1]
    bad = res["reconcile"][1].query("status == 'MISMATCH'")
    if len(bad):
        raise SystemExit(f"Result files disagree; rerun model.py before building the report:\n{bad}")
    wb = Workbook()
    wb.remove(wb.active)
    scenario_sheet(wb, sc)
    matrix_sheet(wb, sc)
    austin_sheets(wb)
    for name, (question, df) in res.items():
        query_sheet(wb, name, question, df)
    ws = wb.create_sheet("Lists")
    put(ws, "A1", "Sites", bold=True)
    for r, nm in enumerate(sorted(sc.site_name.unique()), 2):
        put(ws, f"A{r}", nm)
    put(ws, "C1", "Constants", bold=True)
    put(ws, "C2", "Hours in 2024 (leap year)")
    put(ws, "D2", 8784, fmt="#,##0", color="0000FF")
    put(ws, "C3", "AWS basin threshold (m³/yr)")
    put(ws, "D3", a.BASIN_THRESHOLD_M3["value"], fmt="#,##0", color="0000FF")
    put(ws, "E3", a.BASIN_THRESHOLD_M3["source"], color="7F7F7F", size=9)
    for c, w in zip("ABCD", (24, 4, 32, 12)):
        ws.column_dimensions[c].width = w
    for ws in wb:
        ws.page_setup.orientation, ws.page_setup.fitToHeight = "landscape", 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    wb.save(out)
    print(f"Wrote {out} ({len(res)} queries)")
    return res


if __name__ == "__main__":
    build()
