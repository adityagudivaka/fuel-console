"""Customer Credit — ledger and outstanding summary."""
import pandas as pd
import streamlit as st

from core import calc, config, data, db, settlement, ui, util
from core.util import fmt, num, rupee


def render():
    m = data.master()
    ui.header("Customer Credit", "Credit given / repayments and outstanding by customer", m["station"].get("name", ""))
    credit = db.list_docs("credit")
    t_led, t_sum = st.tabs(["📒 Ledger", "📊 Summary"])
    with t_led:
        names = [c["name"] for c in m["customers"]]
        rows = sorted(credit, key=lambda r: r.get("date", ""), reverse=True)
        ui.crud(
            key="credit", label="credit entry", add_label="➕ Add entry", collection="credit", rows=rows,
            defaults={"date": util.today_iso()},
            fields=[dict(key="date", label="Date", type="date"),
                    dict(key="customer", label="Customer", type="select", options=names),
                    dict(key="particulars", label="Particulars", type="text", wide=True),
                    dict(key="given", label="Credit given ₹", type="number"),
                    dict(key="paid", label="Payment received ₹", type="number"),
                    dict(key="mode", label="Mode", type="select", options=config.CREDIT_MODES)],
            validate=lambda v, ex: "Enter either credit given or a payment." if v["given"] <= 0 and v["paid"] <= 0 else None,
            update_fn=lambda rec, doc: settlement.update_linked("credit", rec, doc),
            delete_fn=lambda rec: settlement.delete_linked("credit", rec),
            export_title="Credit ledger",
            columns=[("Date", lambda r: r.get("date")), ("Customer", lambda r: r.get("customer")),
                     ("Particulars", lambda r: r.get("particulars")),
                     ("Credit given ₹", lambda r: num(r.get("given")), "money"),
                     ("Payment ₹", lambda r: num(r.get("paid")), "money"), ("Mode", lambda r: r.get("mode")),
                     ("Source", lambda r: "Settlement" if r.get("settlement_id") else "Manual")])
        st.caption("Rows from a sales settlement stay linked: editing or deleting them here also updates "
                   "that settlement's credit total and cash to hand over.")
    with t_sum:
        summ = [c for c in calc.credit_summary(m["customers"], credit) if c["given"] or c["paid"] or c["opening"] or c["out"]]
        ui.kpis([("Total outstanding", rupee(sum(c["out"] for c in summ)), "", "warn"),
                 ("Customers with balance", str(sum(1 for c in summ if c["out"] > 0)), ""),
                 ("Over limit", str(sum(1 for c in summ if c["over"])), "", "bad")])
        if not summ:
            ui.empty("No credit activity yet.")
        else:
            sdf = pd.DataFrame([{
                "Customer": c["name"], "Opening ₹": c["opening"], "Credit given ₹": c["given"],
                "Payments ₹": c["paid"], "Outstanding ₹": c["out"], "Limit ₹": c["limit"] or None,
                "Status": "🔴 OVER" if c["over"] else "🟢 OK", "Last txn": c["last"] or "—"}
                for c in sorted(summ, key=lambda c: -c["out"])])
            st.dataframe(sdf, hide_index=True, width="stretch")
            ui.export_buttons("credit_sum_exp", "Credit outstanding", sdf)
