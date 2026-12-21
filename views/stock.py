"""Fuel Stock & Recon — wet-stock reconciliation."""
import streamlit as st

from core import calc, data, db, ui, util
from core.util import fmt, num


def render():
    m = data.master()
    ui.header("Fuel Stock & Recon", "Wet-stock reconciliation — the audit core", m["station"].get("name", ""))
    st.info("Book close = Opening + Receipts − Sales (automatic). Variance = Physical dip − Book. "
            "Investigate anything beyond ±0.5–1 %.", icon="🧮")
    stock = db.list_docs("fuel_stock")
    pb = calc.PriceBook(m["price_log"], m["products"])
    dates = [r["date"] for r in stock if r.get("date")]
    lo, hi = (min(dates), max(dates)) if dates else (util.today_iso(), util.today_iso())
    purchases = db.list_docs("fuel_purchases", lo, hi)
    sales = db.list_docs("daily_sales", lo, hi)

    fields = [dict(key="date", label="Date", type="date"),
              dict(key="product", label="Product", type="select", options=["MS", "HSD"]),
              dict(key="openingDip", label="Opening dip (L) — blank = previous physical", type="num_opt"),
              dict(key="physicalDip", label="Physical dip (L)", type="num_opt"),
              dict(key="remarks", label="Remarks", type="text", wide=True)]
    first = True
    for prod, name in (("MS", "Petrol (MS) tank"), ("HSD", "Diesel (HSD) tank")):
        st.markdown(f"### {name}")
        rows = sorted(calc.stock_recon(prod, stock, purchases, sales, pb), key=lambda r: r["date"], reverse=True)
        ui.crud(
            key=f"stock_{prod}", label="stock dip", add_label="➕ Add dip", collection="fuel_stock", rows=rows,
            add=first, defaults={"date": util.today_iso(), "product": prod}, fields=fields,
            columns=[("Date", lambda r: r["date"]), ("Opening", lambda r: r["opening"], "money"),
                     ("Receipts", lambda r: r["receipts"], "money"), ("Sales", lambda r: r["sales"], "money"),
                     ("Book close", lambda r: r["book"], "money"),
                     ("Physical", lambda r: r["phys"], "money"),
                     ("Var (L)", lambda r: r["varL"], "l1"),
                     ("Var %", lambda r: r["varPct"], "d2"),
                     ("Flag", lambda r: "—" if r["varPct"] is None else ("🔴 CHECK" if abs(r["varPct"]) > 1 else "🟢 OK")),
                     ("Remarks", lambda r: r.get("remarks", ""))],
            empty_msg=f"No dips logged for {prod} yet.")
        first = False
