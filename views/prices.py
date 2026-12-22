"""Fuel Prices (changes often) and Fuel Margins (changes rarely) — separate logs."""
import streamlit as st

from core import calc, data, db, ui, util
from core.util import num, rupee


def _dup_date(rows, v, existing):
    for r in rows:
        if r.get("date") == v["date"] and (existing is None or r["id"] != existing["id"]):
            return "An entry already exists for that effective date — edit it instead."
    return None


def render():
    m = data.master()
    ui.header("Fuel Prices & Margins", "Selling-price log (changes often) and dealer-margin log (changes rarely)",
              m["station"].get("name", ""))
    today = util.today_iso()
    pb = calc.PriceBook(m["price_log"], m["products"])
    mb = calc.MarginBook(m["margin_log"])
    t_price, t_margin = st.tabs(["💰 Fuel prices", "📐 Fuel margins"])

    with t_price:
        t2_today = pb.rate(today, calc.T2)
        ui.kpis([("Petrol price today", f"{rupee(pb.rate(today, 'MS'), 2)}/L", "", "ms"),
                 ("Diesel price today", f"{rupee(pb.rate(today, 'HSD'), 2)}/L", "", "hsd"),
                 ("2T oil price today", f"{rupee(t2_today, 2)}/L" if t2_today else "Not set",
                  "loose 2T sold at the petrol nozzles")])
        st.caption("Add a row whenever a selling price changes. Daily Sales picks the right rate by date. "
                   "The 2T price can be left blank on a row — the last 2T price entered keeps applying.")
        rows = sorted(m["price_log"], key=lambda r: r.get("date", ""), reverse=True)
        last = rows[0] if rows else {}
        ui.crud(
            key="price", label="fuel price", add_label="➕ Add fuel price", collection="price_log", rows=rows,
            defaults={"date": today, "ms": num(last.get("ms")) or pb.rate(today, "MS"),
                      "hsd": num(last.get("hsd")) or pb.rate(today, "HSD"), "t2": t2_today or None},
            fields=[dict(key="date", label="Effective date", type="date"),
                    dict(key="ms", label="Petrol (MS) ₹/L", type="number", step=0.01, min=0.01),
                    dict(key="hsd", label="Diesel (HSD) ₹/L", type="number", step=0.01, min=0.01),
                    dict(key="t2", label="2T oil ₹/L (optional)", type="num_opt")],
            validate=lambda v, ex: _dup_date(rows, v, ex) or (
                "Prices must be greater than zero." if v["ms"] <= 0 or v["hsd"] <= 0
                or (v.get("t2") is not None and v["t2"] <= 0) else None),
            columns=[("Effective date", lambda r: r.get("date")),
                     ("Petrol ₹/L", lambda r: num(r.get("ms")), "d2"),
                     ("Diesel ₹/L", lambda r: num(r.get("hsd")), "d2"),
                     ("2T oil ₹/L", lambda r: num(r["t2"]) if r.get("t2") not in (None, "") else None, "d2")],
            empty_msg="No price changes logged yet — Daily Sales will use the product's base price.")

    with t_margin:
        ui.kpis([("Petrol margin today", f"{rupee(mb.margin(today, 'MS'), 2)}/L", "dealer commission", "ms"),
                 ("Diesel margin today", f"{rupee(mb.margin(today, 'HSD'), 2)}/L", "dealer commission", "hsd"),
                 ("2T oil margin today", f"{rupee(mb.margin(today, calc.T2), 2)}/L", "per litre of 2T sold")])
        st.caption("Dealer margin (₹ per litre) used for profit calculations. It changes rarely, "
                   "so it is logged separately from selling prices. Each sale uses the margin effective on its date.")
        mrows = sorted(m["margin_log"], key=lambda r: r.get("date", ""), reverse=True)
        mlast = mrows[0] if mrows else {}
        ui.crud(
            key="margin", label="fuel margin", add_label="➕ Add fuel margin", collection="fuel_margins", rows=mrows,
            defaults={"date": today, "ms": num(mlast.get("ms")), "hsd": num(mlast.get("hsd")),
                      "t2": mb.margin(today, calc.T2) or None},
            fields=[dict(key="date", label="Effective date", type="date"),
                    dict(key="ms", label="Petrol margin ₹/L", type="number", step=0.01),
                    dict(key="hsd", label="Diesel margin ₹/L", type="number", step=0.01),
                    dict(key="t2", label="2T oil margin ₹/L (optional)", type="num_opt"),
                    dict(key="note", label="Note (e.g. OMC revision circular)", type="text", wide=True)],
            validate=lambda v, ex: _dup_date(mrows, v, ex),
            columns=[("Effective date", lambda r: r.get("date")),
                     ("Petrol margin ₹/L", lambda r: num(r.get("ms")), "d2"),
                     ("Diesel margin ₹/L", lambda r: num(r.get("hsd")), "d2"),
                     ("2T margin ₹/L", lambda r: num(r["t2"]) if r.get("t2") not in (None, "") else None, "d2"),
                     ("Note", lambda r: r.get("note", ""))],
            empty_msg="No margins logged yet.")
