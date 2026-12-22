"""Attendance & Payroll — grid attendance, advances carried across months, payroll with overrides."""
from datetime import date

import pandas as pd
import streamlit as st

from core import advances as adv_mod, calc, config, data, db, settlement, ui, util
from core.util import month_label, num, rupee

DOW = "MTWTFSS"


def render():
    m = data.master()
    ui.header("Attendance & Payroll", "Mark P / H / L, advances carried across months → payroll",
              m["station"].get("name", ""))
    months = util.recent_months(12)
    c1, _ = st.columns([1, 4])
    mk = c1.selectbox("Month", months, key="att_month", format_func=month_label)
    staff = [s for s in m["staff"] if s.get("status") != "Left"]
    att_all = db.list_docs("attendance")
    att = {a["staff_id"]: a for a in att_all if a.get("month") == mk}
    adv_all = db.list_docs("advances")
    t_att, t_pay, t_adv = st.tabs(["🗓️ Attendance", "💰 Payroll", "💸 Advances"])

    with t_att:
        _attendance_tab(staff, att, mk)
    with t_pay:
        _payroll_tab(m, att_all, att, adv_all, mk)
    with t_adv:
        _advances_tab(m, adv_all, mk)


def _overrides(a):
    """Payroll overrides that must survive re-saving the attendance grid."""
    a = a or {}
    return {k: a.get(k) for k in ("adv_deduct", "net_override") if a.get(k) not in (None, "")}


def _attendance_tab(staff, att, mk):
    if not staff:
        ui.empty("No active staff. Add staff in Setup.")
        return
    st.caption("Pick P (present), H (half day) or L (leave) in each cell. Payable days = P + ½·H. "
               "A pump boy is marked P automatically when his sales settlement is saved. "
               "Then press **Save attendance**.")
    n_days = util.days_in_month(mk)
    year, month = int(mk[:4]), int(mk[5:7])
    cols = {d: f"{d} {DOW[date(year, month, d).weekday()]}" for d in range(1, n_days + 1)}
    recs = []
    for s in staff:
        a = att.get(s["id"], {})
        marks = a.get("marks") or {}
        row = {"Staff": s["name"]}
        for d, c in cols.items():
            row[c] = marks.get(str(d)) or ""  # "" shows as a blank cell, None as grey "None"
        row["OT hrs"] = num(a.get("ot"))
        row["Recovery ₹"] = num(a.get("recovery"))
        recs.append(row)
    cfg = {"Staff": st.column_config.TextColumn(disabled=True, pinned=True),
           "OT hrs": st.column_config.NumberColumn(min_value=0.0, step=0.5, format="%.1f"),
           "Recovery ₹": st.column_config.NumberColumn(min_value=0.0, step=1.0, format="%.0f")}
    for c in cols.values():
        cfg[c] = st.column_config.SelectboxColumn(c, options=["P", "H", "L"], width="small")
    df = pd.DataFrame(recs)
    ver = st.session_state.get("att_ver", 0)
    edited = st.data_editor(df, hide_index=True, width="stretch",
                            column_config=cfg, key=f"att_{mk}_{ver}")
    c1, c2, _ = st.columns([1.2, 1.6, 3])
    if c1.button("💾 Save attendance", type="primary", key="att_save", width="stretch"):
        n = 0
        for s, (_, row) in zip(staff, edited.iterrows()):
            marks = {str(d): row[c] for d, c in cols.items()
                     if isinstance(row[c], str) and row[c] in ("P", "H", "L")}
            db.set_doc("attendance", f"{mk}_{s['id']}", {
                **_overrides(att.get(s["id"])), "month": mk, "staff_id": s["id"], "marks": marks,
                "ot": num(row["OT hrs"]), "recovery": num(row["Recovery ₹"])}, merge=False, new=True)
            n += 1
        db.audit("attendance_saved", f"{mk} ({n} staff)")
        st.session_state["att_ver"] = ver + 1
        st.toast("Attendance saved", icon="✅")
        st.rerun()
    if c2.button("Fill blanks as Present", key="att_fill", width="stretch",
                 help="Marks every blank day up to today as P, except Sundays."):
        today = util.today()
        for s in staff:
            a = att.get(s["id"], {})
            marks = dict(a.get("marks") or {})
            for d in range(1, n_days + 1):
                dd = date(year, month, d)
                if dd <= today and dd.weekday() != 6 and str(d) not in marks:
                    marks[str(d)] = "P"
            db.set_doc("attendance", f"{mk}_{s['id']}", {
                **_overrides(a), "month": mk, "staff_id": s["id"], "marks": marks,
                "ot": num(a.get("ot")), "recovery": num(a.get("recovery"))}, merge=False, new=True)
        st.session_state["att_ver"] = ver + 1
        st.rerun()


def _payroll_tab(m, att_all, att, adv_all, mk):
    pay = calc.payroll(m["staff"], att_all, adv_all, m["payroll"], mk)
    ui.summary_strip([("Gross payroll", rupee(sum(p["gross"] for p in pay))),
                      ("Advance opening", rupee(sum(p["opening"] for p in pay))),
                      ("Advances given", rupee(sum(p["given"] for p in pay))),
                      ("Repaid by staff", rupee(sum(p["repaid"] for p in pay))),
                      ("Deducted from pay", rupee(sum(p["adv"] for p in pay))),
                      ("Carried forward", rupee(sum(p["closing"] for p in pay))),
                      ("Net payable", rupee(sum(p["net"] for p in pay)), True)])
    if not pay:
        ui.empty("No payroll data yet.")
        return
    st.caption("Outstanding advance is deducted from pay automatically (up to what is payable); the rest "
               "carries forward to next month. Edit **Advance deducted ₹** or **Net payable ₹** to override, "
               "then press **Save payroll**. Clear a cell to go back to the automatic figure.")
    df = pd.DataFrame([{
        "Staff": p["name"], "Pay days": p["payDays"], "OT pay ₹": p["otPay"], "Gross ₹": p["gross"],
        "Adv. opening ₹": p["opening"], "Adv. given ₹": p["given"], "Adv. repaid ₹": p["repaid"],
        "Advance deducted ₹": p["adv"], "Recovery ₹": p["recovery"], "Net payable ₹": p["net"],
        "Adv. carried fwd ₹": p["closing"],
        "Edited": "✏️" if _overrides(att.get(p["id"])) else ""} for p in pay])
    editable = ("Advance deducted ₹", "Net payable ₹")
    ccfg = {c: st.column_config.NumberColumn(c, format="%.0f") for c in df.columns if c.endswith("₹")}
    ccfg["Advance deducted ₹"] = st.column_config.NumberColumn("Advance deducted ₹", min_value=0.0, format="%.0f")
    ccfg["Edited"] = st.column_config.TextColumn("Edited", width="small")
    ver = st.session_state.get("pay_ver", 0)
    ed = st.data_editor(df, hide_index=True, width="stretch", column_config=ccfg,
                        disabled=[c for c in df.columns if c not in editable], key=f"pay_{mk}_{ver}")
    c1, c2, _ = st.columns([1, 1.3, 3])
    if c1.button("💾 Save payroll", type="primary", key="pay_save"):
        ops = []
        for p, (_, row) in zip(pay, ed.iterrows()):
            rec = att.get(p["id"], {})
            patch = {}
            for col, fld, cur in (("Advance deducted ₹", "adv_deduct", p["adv"]),
                                  ("Net payable ₹", "net_override", p["net"])):
                v = row[col]
                if pd.isna(v):
                    if rec.get(fld) not in (None, ""):
                        patch[fld] = None
                elif round(float(v), 2) != cur:
                    patch[fld] = round(float(v), 2)
            if patch:
                ops.append(("update", "attendance", f"{mk}_{p['id']}", {"month": mk, "staff_id": p["id"], **patch}))
        if ops:
            db.batch(ops)
            db.audit("payroll_override", f"{mk} ({len(ops)} staff)")
        st.session_state["pay_ver"] = ver + 1
        st.toast("Payroll saved" if ops else "No changes", icon="✅")
        st.rerun()
    if c2.button("↺ Reset overrides", key="pay_reset"):
        ops = [("update", "attendance", f"{mk}_{p['id']}", {"adv_deduct": None, "net_override": None})
               for p in pay if _overrides(att.get(p["id"]))]
        if ops:
            db.batch(ops)
            db.audit("payroll_override_reset", mk)
        st.session_state["pay_ver"] = ver + 1
        st.rerun()
    ui.export_buttons("pay_exp", f"Payroll {month_label(mk)}", ed)


def _advances_tab(m, adv_all, mk):
    names = {s["id"]: s["name"] for s in m["staff"]}
    bal = [(n, calc.advance_balance(adv_all, sid)) for sid, n in names.items()]
    bal = sorted([b for b in bal if b[1]], key=lambda b: -b[1])
    if bal:
        ui.summary_strip([(n, rupee(v)) for n, v in bal[:8]]
                         + [("Given − repaid (all)", rupee(sum(v for _, v in bal)), True)])
    st.caption("Advances carry forward across months until repaid or deducted from salary (see Payroll). "
               f"Advances paid from a sales settlement, or entered as “{config.ADVANCE_CATEGORY}” on the "
               "Expenses page, appear here automatically. Record money a staff member returns as "
               "**Repaid by staff**.")
    start, end = util.month_bounds(mk)
    show_all = st.toggle("Show all months", key="adv_all")
    rows = adv_all if show_all else [a for a in adv_all if start <= str(a.get("date", "")) <= end]
    rows = sorted(rows, key=lambda r: r.get("date", ""), reverse=True)

    def validate(v, ex):
        if v["amount"] <= 0:
            return "Amount must be greater than zero."
        if not v.get("staff_id"):
            return "Pick the staff member."
        if ex and ex.get("expense_id") and v.get("kind") != "advance":
            return "This advance came from an expense — it cannot be turned into a repayment. Add a new entry."
        return None

    def linked_expense(rec):
        if not rec.get("expense_id"):
            return None
        exp = db.get_doc("expenses", rec["expense_id"])
        return {**exp, "id": rec["expense_id"]} if exp else None

    def update(rec, doc):
        exp = linked_expense(rec)
        if exp:  # keep the expense (and its settlement's cash) in step
            settlement.update_linked("expenses", exp, adv_mod.expense_from_advance(exp, doc))
        else:
            db.update_doc("advances", rec["id"], doc)
        return None

    def delete(rec):
        exp = linked_expense(rec)
        if exp:
            settlement.delete_linked("expenses", exp)
        else:
            db.delete_doc("advances", rec["id"])
        return None

    ui.crud(
        key="adv", label="advance entry", add_label="➕ Advance / repayment", collection="advances", rows=rows,
        defaults={"date": util.today_iso(), "kind": "advance", "mode": "Cash"},
        fields=[dict(key="date", label="Date", type="date"),
                dict(key="staff_id", label="Staff", type="select", options=list(names), labels=names),
                dict(key="kind", label="Type", type="select", options=adv_mod.KINDS, labels=adv_mod.KIND_LABELS),
                dict(key="amount", label="Amount ₹", type="number"),
                dict(key="mode", label="Mode", type="select", options=config.REPAY_MODES),
                dict(key="note", label="Note", type="text")],
        validate=validate, update_fn=update, delete_fn=delete, export_title="Staff advances",
        columns=[("Date", lambda r: r.get("date")), ("Staff", lambda r: names.get(r.get("staff_id"), "—")),
                 ("Type", lambda r: adv_mod.KIND_LABELS[adv_mod.kind(r)]),
                 ("Amount ₹", lambda r: num(r.get("amount")), "money"), ("Mode", lambda r: r.get("mode")),
                 ("Note", lambda r: r.get("note")),
                 ("Source", lambda r: "Settlement" if r.get("settlement_id") else
                  ("Expenses" if r.get("expense_id") else "Manual"))])
