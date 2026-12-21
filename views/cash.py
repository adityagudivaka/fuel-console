"""Cash & Bank — daily collections, deposits, variance, cash-in-hand."""
import streamlit as st

from core import calc, data, db, ui, util
from core.util import num, rupee


def render():
    m = data.master()
    ui.header("Cash & Bank", "Daily collections, deposits and cash-in-hand", m["station"].get("name", ""))
    pb = calc.PriceBook(m["price_log"], m["products"])
    cash_rows = db.list_docs("cash_bank")
    opening = num(m["settings"].get("openingCash"))
    c1, _ = st.columns([1, 2])
    new_open = c1.number_input("Opening cash in hand ₹", value=opening, step=100.0, key="open_cash")
    if new_open != opening and st.button("Save opening cash", key="save_open"):
        db.set_config("settings", {"openingCash": new_open})
        st.rerun()
    dates = [r["date"] for r in cash_rows if r.get("date")]
    lo, hi = (min(dates), max(dates)) if dates else (util.today_iso(),) * 2
    rows = calc.cash_bank_rows(cash_rows, db.list_docs("daily_sales", lo, hi), pb,
                               db.list_docs("oil_sales", lo, hi), m["oils"],
                               db.list_docs("credit", lo, hi), db.list_docs("expenses", lo, hi), opening)
    rows = sorted(rows, key=lambda r: r["date"], reverse=True)
    if rows:
        ui.kpis([("Cash in hand now", rupee(rows[0]["hand"]), "latest day", "good")])
    ui.crud(
        key="cash", label="cash & bank day", add_label="➕ Add day", collection="cash_bank", rows=rows,
        defaults={"date": util.today_iso()},
        fields=[dict(key="date", label="Date", type="date"),
                dict(key="cashRecd", label="Cash received ₹", type="number"),
                dict(key="bpe", label="BharatPe ₹", type="number"), dict(key="ppe", label="PhonePe ₹", type="number"),
                dict(key="gpay", label="GPay ₹", type="number"), dict(key="ptm", label="Paytm ₹", type="number"),
                dict(key="ong", label="ONGO swiping ₹", type="number"), dict(key="card", label="Card / POS ₹", type="number"),
                dict(key="adj", label="Testing / adjustment ₹", type="number"),
                dict(key="deposited", label="Deposited to bank ₹", type="number")],
        validate=lambda v, ex: "A row for this date already exists — edit it instead." if any(
            r["date"] == v["date"] and (ex is None or r["id"] != ex["id"]) for r in rows) else None,
        columns=[("Date", lambda r: r["date"]), ("Total sales ₹", lambda r: r["totalSales"], "money"),
                 ("Cash recd ₹", lambda r: num(r.get("cashRecd")), "money"), ("Digital ₹", lambda r: r["digital"], "money"),
                 ("Credit ₹", lambda r: r["creditGiven"], "money"), ("Accounted ₹", lambda r: r["accounted"], "money"),
                 ("Variance ₹", lambda r: r["variance"], "money"),
                 ("Flag", lambda r: "🟠 CHECK" if abs(r["variance"]) > 100 else "🟢 OK"),
                 ("Cash exp ₹", lambda r: r["cashExp"], "money"), ("Deposited ₹", lambda r: num(r.get("deposited")), "money"),
                 ("Cash in hand ₹", lambda r: r["hand"], "money")])
