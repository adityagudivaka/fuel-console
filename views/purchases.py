"""Fuel Purchases — tanker decantation log."""
import streamlit as st

from core import data, db, ui, util
from core.util import num, round2


def render():
    m = data.master()
    ui.header("Fuel Purchases", "Tanker decantation log", m["station"].get("name", ""))
    rows = sorted(db.list_docs("fuel_purchases"), key=lambda r: r.get("date", ""), reverse=True)

    def transform(v, _):
        both = v["dipBefore"] is not None and v["dipAfter"] is not None
        received = round2(v["dipAfter"] - v["dipBefore"]) if both else num(v["invoiceQty"])
        return {**v, "received": received}

    def validate(v, _):
        if v["dipBefore"] is not None and v["dipAfter"] is not None and v["dipAfter"] < v["dipBefore"]:
            return "Dip after cannot be lower than dip before."
        return None

    ui.crud(
        key="purch", label="fuel receipt", add_label="➕ Add fuel receipt", collection="fuel_purchases", rows=rows,
        defaults={"date": util.today_iso(), "product": "HSD"}, validate=validate, transform=transform,
        fields=[dict(key="date", label="Date", type="date"),
                dict(key="invoiceNo", label="Invoice no", type="text"),
                dict(key="product", label="Product", type="select", options=["MS", "HSD"]),
                dict(key="invoiceQty", label="Invoice qty (L)", type="number"),
                dict(key="rate", label="Rate ₹/L", type="number", step=0.01),
                dict(key="dipBefore", label="Dip before (L)", type="num_opt"),
                dict(key="dipAfter", label="Dip after (L)", type="num_opt"),
                dict(key="density", label="Density", type="num_opt"),
                dict(key="temp", label="Temp °C", type="num_opt"),
                dict(key="remarks", label="Remarks", type="text", wide=True)],
        columns=[("Date", lambda r: r.get("date")), ("Invoice", lambda r: r.get("invoiceNo")),
                 ("Product", lambda r: r.get("product")),
                 ("Invoice qty (L)", lambda r: num(r.get("invoiceQty")), "money"),
                 ("Rate ₹", lambda r: num(r.get("rate")), "d2"),
                 ("Value ₹", lambda r: round2(num(r.get("invoiceQty")) * num(r.get("rate"))), "money"),
                 ("Received (L)", lambda r: num(r.get("received")), "money"),
                 ("Shortage (L)", lambda r: round2(num(r.get("invoiceQty")) - num(r.get("received"))), "l1"),
                 ("Flag", lambda r: "🔴 SHORT" if num(r.get("invoiceQty")) - num(r.get("received")) > 5 else "🟢 OK"),
                 ("Density", lambda r: r.get("density")), ("Temp °C", lambda r: r.get("temp"))])
