"""Excel workbook of the Nile-to-Nasser balance (tab 6): data/basin/nile_to_nasser.xlsx.

Reads data/basin/nile_cascade.json (analysis/nile_cascade.py) and data/basin/nile_rain.json
(analysis/nile_rain.py). Run after both.
"""
import json
import os
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(ROOT, "data", "basin")
D = json.load(open(os.path.join(B, "nile_cascade.json")))
NR = json.load(open(os.path.join(B, "nile_rain.json"))) if os.path.exists(os.path.join(B, "nile_rain.json")) else None

HEAD = Font(bold=True, color="FFFFFF")
FILL = PatternFill("solid", fgColor="1F4E79")
NUM = "0.00"


def sheet(wb, title, header, rows, widths=None, fmt=NUM, note=None):
    ws = wb.create_sheet(title)
    r0 = 1
    if note:
        ws.cell(1, 1, note).font = Font(italic=True, color="555555")
        r0 = 3
    for j, h in enumerate(header, 1):
        c = ws.cell(r0, j, h)
        c.font, c.fill = HEAD, FILL
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for i, row in enumerate(rows, r0 + 1):
        for j, v in enumerate(row, 1):
            c = ws.cell(i, j, v)
            if isinstance(v, float):
                c.number_format = fmt
    ws.freeze_panes = ws.cell(r0 + 1, 2)
    ws.row_dimensions[r0].height = 45
    for j in range(1, len(header) + 1):
        ws.column_dimensions[get_column_letter(j)].width = (widths or {}).get(j, 14)
    ws.auto_filter.ref = f"A{r0}:{get_column_letter(len(header))}{r0 + len(rows)}"
    return ws


def main():
    rows, mons = D["rows"], D["months"]
    norm = D["normal"]
    dams = D["dams"]
    wb = Workbook()
    ws = wb.active
    ws.title = "README"
    info = [
        ("Nile to Lake Nasser: monthly water balance (beta)", True),
        ("Nile Rivers Monitor, tab 6 · https://aabowarda.github.io/dams/nile-58204716.html", False),
        (f"Data {mons[0]} to {mons[-1]} · balance built {D['generated']} · workbook made {date.today().isoformat()}", False),
        ("", False),
        ("Units: billion cubic metres (bcm) per month, unless a column says otherwise. Rain in mm per month.", False),
        ("Basis of each part: Measured = satellites; Model = rain-runoff model; Estimate = long-term gauge records or published figures.", False),
        ("Inflow to Lake Nasser = natural river water − storage change in dams − evaporation − Sudan withdrawals − channel losses (Khartoum to Dongola).", False),
        ("Normal = an average year before GERD, at today's Sudan withdrawals, with no storage change.", False),
        ("Satellite-based estimates for monitoring, not official figures. Calibration on ministry gauges is still to come.", False),
        ("", False),
        ("Sheets", True),
        ("Monthly balance: every part of the balance, month by month", False),
        ("Reservoirs: storage change, evaporation and stored volume of each dam, month by month", False),
        ("Water years: the check against Lake Nasser storage, August to July", False),
        ("Normal year: the comparison year, by calendar month", False),
        ("Sub-basin rain: CHIRPS monthly rain for the 57 Nile sub-basins", False),
        ("Assumptions and sources", False),
        ("", False),
        ("منهجية الحساب كاملة في مستند: منهجية حساب الوارد إلى بحيرة ناصر (التاب السادس)", False),
    ]
    for i, (t, b) in enumerate(info, 1):
        ws.cell(i, 1, t).font = Font(bold=b, size=14 if i == 1 else 11)
    ws.column_dimensions["A"].width = 130

    # monthly balance
    hdr = ["Month", "Blue Nile natural at GERD (model)", "GERD release / Blue Nile reaching Sudan", "GERD storage change (+ = kept)",
           "GERD evaporation", "Dinder + Rahad (estimate)", "Atbara natural (estimate)", "Atbara at its mouth",
           "White Nile at Khartoum (estimate)", "Blue Nile at Khartoum", "Main Nile below Khartoum", "Into Merowe",
           "Sudan dams + Tekeze storage change (+ = kept)", "Reservoir evaporation (Sudan + Tekeze)", "Sudan withdrawals (estimate)",
           "Channel losses Khartoum–Dongola (estimate)", "INFLOW TO LAKE NASSER", "Normal inflow, same month", "% of normal",
           "Natural river water (no dams, no withdrawals)", "Lake Nasser storage (bcm)", "Lake Nasser level (m)", "Wetness index", "Clipped (flow kept ≥ 0)"]
    out = []
    for r in rows:
        mo = int(r["month"][5:]) - 1
        n = norm[mo]["dongola"]
        out.append([r["month"], r["natural_bn"], r["border"], r["gerd_dS"], r["gerd_evap"], r["dinder_rahad"], r["atbara_natural"],
                    r["atbara_mouth"], r["white_nile"], r["khartoum_bn"], r["tamaniat"], r["merowe_in"],
                    round(sum(r["dS"].values()), 3), round(sum(r["evap"].values()), 3), r["withdraw"], r["channel"],
                    r["dongola"], n, round(100 * r["dongola"] / n, 0) if n else None, r["natural_total"],
                    r["nasser_bcm"], r["nasser_wl"], r["wet"], ", ".join(r.get("flags") or [])])
    ws = sheet(wb, "Monthly balance", hdr, out, {1: 10, 24: 26})
    for row in ws.iter_rows(min_row=2, min_col=17, max_col=17):
        for c in row:
            c.font = Font(bold=True)

    # reservoirs
    keys = list(dams)
    hdr = ["Month"] + [f"{dams[k]['name']} storage change" for k in keys] + [f"{dams[k]['name']} evaporation" for k in keys] + \
          [f"{dams[k]['name']} stored (bcm)" for k in keys if dams[k].get("abs_ok")]
    out = [[r["month"]] + [r["dS"][k] for k in keys] + [r["evap"][k] for k in keys] +
           [r["vol"][k] for k in keys if dams[k].get("abs_ok")] for r in rows]
    sheet(wb, "Reservoirs", hdr, out, {1: 10},
          note="Storage change from satellite water area and level–area–volume tables (3-month running mean). Stored volume only where it can be checked against design capacity.")

    # water years check
    R = {r["month"]: r for r in rows}
    out = []
    for y in range(int(mons[0][:4]), int(mons[-1][:4])):
        w = [f"{y}-{m:02d}" for m in range(8, 13)] + [f"{y + 1}-{m:02d}" for m in range(1, 8)]
        p = f"{y}-07"
        if p not in R or not all(m in R for m in w) or R[p]["nasser_bcm"] is None or R[w[-1]]["nasser_bcm"] is None:
            continue
        inf = sum(R[m]["dongola"] for m in w)
        ds = R[w[-1]]["nasser_bcm"] - R[p]["nasser_bcm"]
        out.append([f"{y}/{str(y + 1)[2:]}", round(inf, 2), round(ds, 2), round(inf - ds, 2)])
    sheet(wb, "Water years", ["Water year (Aug–Jul)", "Inflow to Lake Nasser", "Change in Lake Nasser storage", "Left the lake + evaporation"],
          out, {1: 20, 2: 18, 3: 22, 4: 24},
          note="Expected under the 1959 agreement: about 65.5 bcm a year (55.5 Egypt's share at Aswan + about 10 lost from the lake), more in Toshka spill years.")

    # normal year
    mn = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    out = [[mn[i], x["natural_total"], x["dongola"]] for i, x in enumerate(norm)]
    out.append(["Year", round(sum(x["natural_total"] for x in norm), 2), round(sum(x["dongola"] for x in norm), 2)])
    sheet(wb, "Normal year", ["Month", "Natural river water", "Normal inflow to Lake Nasser"], out, {2: 20, 3: 24})

    # sub-basin rain
    if NR:
        zs = NR["zones"]
        hdr = ["Month"] + [z["name"] for z in zs]
        out = [[m] + [z["rain_mm"][i] for z in zs] for i, m in enumerate(NR["months"])]
        ws = sheet(wb, "Sub-basin rain", hdr, out, {1: 10}, fmt="0.0", note=NR["source"] + " · mm per month")
        ws.row_dimensions[3].height = 90
        for j in range(2, len(hdr) + 1):
            ws.column_dimensions[get_column_letter(j)].width = 16

    # assumptions and sources
    A = D["assumptions"]
    out = [["Dinder + Rahad share of the Blue Nile", A["dinder_rahad_share"]],
           ["Sudan withdrawals, bcm a year (central)", A["withdraw_bcm"]],
           ["Sudan withdrawals, range", f"{A['withdraw_range'][0]}–{A['withdraw_range'][1]}"],
           ["Share of withdrawals from the Blue Nile", A["withdraw_blue_nile_share"]],
           ["Withdrawals by month, Jan→Dec", ", ".join(str(x) for x in A["withdraw_shape"])],
           ["Wetness index kept between", f"{A['wet_index_clip'][0]}–{A['wet_index_clip'][1]}"]]
    out += [[f"Evaporation rate, {dams[k]['name']} (mm/day)", v] for k, v in A["evap_mm_day"].items()]
    out += [[f"GRDC: {v['label']}", f"{v['year_bcm']} bcm a year"] for v in D["grdc"].values()]
    out += [[f"Source: {k}", v] for k, v in D["sources"].items()]
    ws = sheet(wb, "Assumptions and sources", ["Item", "Value"], out, {1: 55, 2: 110}, fmt="0.00")
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")

    path = os.path.join(B, "nile_to_nasser.xlsx")
    wb.save(path)
    print("wrote", path)


if __name__ == "__main__":
    main()
