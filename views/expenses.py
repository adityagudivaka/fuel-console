"""Expenses — categorised daily expense log."""
import streamlit as st

from core import config, data, db, ui, util
from core.util import fmt, month_label, num, rupee


def render():
    m = data.master()
    ui.header("Expenses", "Daily expense log by category", m["station"].get("name", ""))
    months = util.recent_months(12)
    mk = st.selectbox("Month", ["All"] + months, index=1, key="exp_month",
                      format_func=lambda x: x if x == "All" else month_label(x))
    if mk == "All":
        rows = db.list_docs("expenses")
    else:
        s, e = util.month_bounds(mk)
        rows = db.list_docs("expenses", s, e)
    rows = sorted(rows, key=lambda r: r.get("date", ""), reverse=True)
    ui.kpis([("Total", rupee(sum(num(r.get("amount")) for r in rows)), ""), ("Entries", str(len(rows)), "")])
    ui.crud(
        key="exp", label="expense", add_label="➕ Add expense", collection="expenses", rows=rows,
        defaults={"date": util.today_iso(), "mode": "Cash"},
        fields=[dict(key="date", label="Date", type="date"),
                dict(key="category", label="Category", type="select", options=m["categories"]),
                dict(key="description", label="Description", type="text", wide=True),
                dict(key="amount", label="Amount ₹", type="number"),
                dict(key="mode", label="Mode", type="select", options=config.PAYMENT_MODES),
                dict(key="paidTo", label="Paid to", type="text")],
        validate=lambda v, ex: "Amount must be greater than zero." if v["amount"] <= 0 else None,
        columns=[("Date", lambda r: r.get("date")), ("Category", lambda r: r.get("category")),
                 ("Description", lambda r: r.get("description")), ("Amount ₹", lambda r: num(r.get("amount")), "money"),
                 ("Mode", lambda r: r.get("mode")), ("Paid to", lambda r: r.get("paidTo"))])
