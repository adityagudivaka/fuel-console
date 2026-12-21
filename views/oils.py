"""Engine Oils — inventory, stock purchases ('Add stock') and sales."""
import streamlit as st

from core import calc, data, db, ui, util
from core.util import fmt, num, rupee, round2


def render():
    m = data.master()
    ui.header("Engine Oils", "Inventory, stock purchases and sales", m["station"].get("name", ""))
    oils = m["oils"]
    sales = db.list_docs("oil_sales")
    purch = db.list_docs("oil_purchases")
    names = [o["name"] for o in oils]
    t_inv, t_stock, t_sale = st.tabs(["📦 Inventory", "➕ Add stock", "🧾 Sales"])

    with t_inv:
        roll = calc.oil_rollup(oils, sales, purch)
        ui.kpis([("Products", str(len(roll)), ""), ("Stock value", rupee(sum(r["stockVal"] for r in roll)), ""),
                 ("Sales value (all-time)", rupee(sum(r["salesVal"] for r in roll)), "")])
        ui.crud(key="oil", label="oil product", collection="oils", rows=roll, add=False,
                fields=[dict(key="name", label="Product name", type="text", wide=True),
                        dict(key="price", label="Price ₹", type="number"),
                        dict(key="qty", label="Opening qty", type="number")],
                columns=[("Product", lambda r: r.get("name")), ("Price ₹", lambda r: num(r.get("price")), "money"),
                         ("Opening qty", lambda r: r["qty"], "money"), ("Purchases", lambda r: r["pur"], "money"),
                         ("Sales", lambda r: r["sold"], "money"), ("Closing", lambda r: r["closing"], "money"),
                         ("Stock ₹", lambda r: r["stockVal"], "money"),
                         ("Flag", lambda r: "🟠 LOW" if r["closing"] <= 2 else "🟢 OK")])
        with st.expander("Need a brand-new oil product?"):
            with st.form("new_oil"):
                n = st.text_input("Product name", max_chars=80)
                c1, c2 = st.columns(2)
                p = c1.number_input("Price ₹", min_value=0.0, step=1.0)
                q = c2.number_input("Opening qty", min_value=0.0, step=1.0)
                if st.form_submit_button("Add product", type="primary"):
                    if not n.strip():
                        st.error("Enter a product name.")
                    elif n.strip() in names:
                        st.error("That product already exists.")
                    else:
                        db.add_doc("oils", {"name": n.strip(), "price": p, "qty": q})
                        st.rerun()

    def txn_tab(tab, kind, rows, col, label, btn):
        with tab:
            rows = sorted(rows, key=lambda r: r.get("date", ""), reverse=True)
            ui.crud(key=f"oil_{kind}", label=label, add_label=btn, collection=col, rows=rows,
                    defaults={"date": util.today_iso(), "qty": 1.0},
                    fields=[dict(key="date", label="Date", type="date"),
                            dict(key="name", label="Product", type="select", options=names),
                            dict(key="qty", label="Quantity", type="number", min=0.0, step=1.0)],
                    validate=lambda v, ex: "Quantity must be greater than zero." if v["qty"] <= 0 else None,
                    transform=lambda v, ex: {**v, "value": round2(v["qty"] * calc.oil_price(oils, v["name"]))},
                    columns=[("Date", lambda r: r.get("date")), ("Product", lambda r: r.get("name")),
                             ("Qty", lambda r: num(r.get("qty")), "money"),
                             ("Value ₹", lambda r: calc.oil_value(r, oils), "money")])

    txn_tab(t_stock, "pur", purch, "oil_purchases", "stock purchase", "➕ Add stock")
    txn_tab(t_sale, "sale", sales, "oil_sales", "oil sale", "➕ Log sale")
