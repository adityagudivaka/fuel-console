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
        ui.kpis([("Petrol price today", f"{rupee(pb.rate(today, 'MS'), 2)}/L", "", "ms"),
                 ("Diesel price today", f"{rupee(pb.rate(today, 'HSD'), 2)}/L", "", "hsd")])
        st.caption("Add a row whenever the selling price changes. Daily Sales picks the right rate by date.")
        rows = sorted(m["price_log"], key=lambda r: r.get("date", ""), reverse=True)
        last = rows[0] if rows else {}
        ui.crud(
            key="price", label="fuel price", add_label="➕ Add fuel price", collection="price_log", rows=rows,
            defaults={"date": today, "ms": num(last.get("ms")) or pb.rate(today, "MS"),
                      "hsd": num(last.get("hsd")) or pb.rate(today, "HSD")},
            fields=[dict(key="date", label="Effective date", type="date"),
                    dict(key="ms", label="Petrol (MS) ₹/L", type="number", step=0.01, min=0.01),
                    dict(key="hsd", label="Diesel (HSD) ₹/L", type="number", step=0.01, min=0.01)],
            validate=lambda v, ex: _dup_date(rows, v, ex) or (
                "Prices must be greater than zero." if v["ms"] <= 0 or v["hsd"] <= 0 else None),
            columns=[("Effective date", lambda r: r.get("date")),
                     ("Petrol ₹/L", lambda r: num(r.get("ms")), "d2"),
                     ("Diesel ₹/L", lambda r: num(r.get("hsd")), "d2")],
            empty_msg="No price changes logged yet — Daily Sales will use the product's base price.")

    with t_margin:
        ui.kpis([("Petrol margin today", f"{rupee(mb.margin(today, 'MS'), 2)}/L", "dealer commission", "ms"),
                 ("Diesel margin today", f"{rupee(mb.margin(today, 'HSD'), 2)}/L", "dealer commission", "hsd")])
        st.caption("Dealer margin (₹ per litre) used for profit calculations. It changes rarely, "
                   "so it is logged separately from selling prices. Each sale uses the margin effective on its date.")
        mrows = sorted(m["margin_log"], key=lambda r: r.get("date", ""), reverse=True)
        mlast = mrows[0] if mrows else {}
        ui.crud(
            key="margin", label="fuel margin", add_label="➕ Add fuel margin", collection="fuel_margins", rows=mrows,
            defaults={"date": today, "ms": num(mlast.get("ms")), "hsd": num(mlast.get("hsd"))},
            fields=[dict(key="date", label="Effective date", type="date"),
                    dict(key="ms", label="Petrol margin ₹/L", type="number", step=0.01),
                    dict(key="hsd", label="Diesel margin ₹/L", type="number", step=0.01),
                    dict(key="note", label="Note (e.g. OMC revision circular)", type="text", wide=True)],
            validate=lambda v, ex: _dup_date(mrows, v, ex),
            columns=[("Effective date", lambda r: r.get("date")),
                     ("Petrol margin ₹/L", lambda r: num(r.get("ms")), "d2"),
                     ("Diesel margin ₹/L", lambda r: num(r.get("hsd")), "d2"),
                     ("Note", lambda r: r.get("note", ""))],
            empty_msg="No margins logged yet.")
