"""Tanker Log — freight trips and cost."""
from core import data, db, ui, util
from core.util import num


def render():
    m = data.master()
    ui.header("Tanker Log", "Freight trips and cost", m["station"].get("name", ""))
    rows = sorted(db.list_docs("tanker"), key=lambda r: r.get("date", ""), reverse=True)
    ui.crud(
        key="tanker", label="tanker trip", add_label="➕ Add trip", collection="tanker", rows=rows,
        defaults={"date": util.today_iso(), "product": "HSD"},
        fields=[dict(key="date", label="Date", type="date"), dict(key="depot", label="Depot", type="text"),
                dict(key="product", label="Product", type="select", options=["MS", "HSD"]),
                dict(key="qty", label="Qty (L)", type="number"),
                dict(key="freight", label="Freight ₹", type="number", step=0.01),
                dict(key="vehicle", label="Vehicle no", type="text"),
                dict(key="remarks", label="Remarks", type="text", wide=True)],
        columns=[("Date", lambda r: r.get("date")), ("Depot", lambda r: r.get("depot")),
                 ("Product", lambda r: r.get("product")), ("Qty (L)", lambda r: num(r.get("qty")), "money"),
                 ("Freight ₹", lambda r: num(r.get("freight")), "d2"), ("Vehicle", lambda r: r.get("vehicle")),
                 ("Remarks", lambda r: r.get("remarks"))])
