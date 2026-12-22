"""Expenses — categorised daily expense log (also fed by the Daily Sales settlement)."""
import streamlit as st

from core import advances, config, data, db, settlement, ui, util
from core.util import month_label, num, rupee


def render():
    m = data.master()
    ui.header("Expenses", "Daily expense log by category", m["station"].get("name", ""))
    months = util.recent_months(12)
    c1, c2, _ = st.columns([1, 1.4, 2])
    mk = c1.selectbox("Month", ["All"] + months, index=1, key="exp_month",
                      format_func=lambda x: x if x == "All" else month_label(x))
    if mk == "All":
        rows = db.list_docs("expenses")
    else:
        s, e = util.month_bounds(mk)
        rows = db.list_docs("expenses", s, e)
    cats = sorted({r.get("category") for r in rows if r.get("category")})
    pick = c2.multiselect("Category", cats, key="exp_cat")
    if pick:
        rows = [r for r in rows if r.get("category") in pick]
    rows = sorted(rows, key=lambda r: (r.get("date", ""), str(r.get("created_at", ""))), reverse=True)
    names = {s["id"]: s["name"] for s in m["staff"]}
    total = sum(num(r.get("amount")) for r in rows)
    adv = sum(num(r.get("amount")) for r in rows if r.get("category") == config.ADVANCE_CATEGORY)
    pump = sum(num(r.get("amount")) for r in rows if r.get("mode") == config.PUMP_CASH)
    ui.summary_strip([("Entries", str(len(rows))), ("Paid from pump cash", rupee(pump)),
                      ("Advance salary", rupee(adv)), ("Total", rupee(total), True)])

    def validate(v, ex):
        if v["amount"] <= 0:
            return "Amount must be greater than zero."
        if v["category"] == config.OTHER_CATEGORY and not str(v.get("description") or "").strip():
            return f"Enter a reason for “{config.OTHER_CATEGORY}”."
        if v["category"] == config.ADVANCE_CATEGORY and not v.get("staff_id"):
            return "Pick the staff member who took the advance."
        return None

    def transform(v, ex):
        doc = {**v, "staff_id": v.get("staff_id") if v["category"] == config.ADVANCE_CATEGORY else None}
        if ex and ex.get("settlement_id"):
            doc["mode"] = config.PUMP_CASH  # it was paid out of that shift's cash
        return doc

    def add(doc):
        settlement.commit(advances.plan_expense(settlement.new_id(), doc))

    ui.crud(
        key="exp", label="expense", add_label="➕ Add expense", collection="expenses", rows=rows,
        defaults={"date": util.today_iso(), "mode": "Cash", "staff_id": ""},
        fields=[dict(key="date", label="Date", type="date"),
                dict(key="category", label="Category", type="select", options=m["categories"]),
                dict(key="description", label="Reason / description", type="text", wide=True),
                dict(key="amount", label="Amount ₹", type="number"),
                dict(key="mode", label="Mode", type="select", options=config.PAYMENT_MODES + [config.PUMP_CASH],
                     help=f"“{config.PUMP_CASH}” = paid by a pump boy out of the shift cash"),
                dict(key="staff_id", label=f"Staff (for {config.ADVANCE_CATEGORY})", type="select",
                     options=[""] + list(names), labels={"": "—", **names}),
                dict(key="paidTo", label="Paid to", type="text")],
        validate=validate, transform=transform, add_fn=add,
        update_fn=lambda rec, doc: settlement.update_linked("expenses", rec, doc),
        delete_fn=lambda rec: settlement.delete_linked("expenses", rec),
        export_title="Expenses",
        columns=[("Date", lambda r: r.get("date")), ("Category", lambda r: r.get("category")),
                 ("Staff", lambda r: names.get(r.get("staff_id"), "")),
                 ("Description", lambda r: r.get("description")), ("Amount ₹", lambda r: num(r.get("amount")), "money"),
                 ("Mode", lambda r: r.get("mode")), ("Paid to", lambda r: r.get("paidTo") or r.get("boy")),
                 ("Source", lambda r: "Settlement" if r.get("settlement_id") else "Manual")])
    st.caption(f"“{config.ADVANCE_CATEGORY}” entries are posted to the staff member's advance account "
               "(Attendance & Payroll → Advances). Rows from a sales settlement stay linked: editing or deleting "
               "them here also updates that settlement's cash to hand over.")
