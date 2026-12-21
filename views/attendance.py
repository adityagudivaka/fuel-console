"""Attendance & Payroll — grid attendance, advances, automatic payroll."""
import pandas as pd
import streamlit as st

from core import auth, calc, data, db, ui, util
from core.util import month_label, num, rupee

DOW = "MTWTFSS"


def render():
    m = data.master()
    ui.header("Attendance & Payroll", "Mark P / H / L, log advances → automatic payroll", m["station"].get("name", ""))
    months = util.recent_months(12)
    mk = st.selectbox("Month", months, key="att_month", format_func=month_label)
    start, end = util.month_bounds(mk)
    n_days = util.days_in_month(mk)
    staff = [s for s in m["staff"] if s.get("status") != "Left"]
    att = {a["staff_id"]: a for a in db.list_docs("attendance") if a.get("month") == mk}
    advances = db.list_docs("advances", start, end)
    t_att, t_pay, t_adv = st.tabs(["🗓️ Attendance", "💰 Payroll", "💸 Advances"])

    with t_att:
        if not staff:
            ui.empty("No active staff. Add staff in Setup.")
        else:
            st.caption("Pick P (present), H (half day) or L (leave) in each cell. Payable days = P + ½·H. "
                       "Then press **Save attendance**.")
            year, month = int(mk[:4]), int(mk[5:7])
            from datetime import date
            cols = {d: f"{d} {DOW[date(year, month, d).weekday()]}" for d in range(1, n_days + 1)}
            recs = []
            for s in staff:
                a = att.get(s["id"], {})
                marks = a.get("marks") or {}
                row = {"Staff": s["name"]}
                for d, c in cols.items():
                    row[c] = marks.get(str(d))
                row["OT hrs"] = num(a.get("ot"))
                row["Recovery ₹"] = num(a.get("recovery"))
                recs.append(row)
            cfg = {"Staff": st.column_config.TextColumn(disabled=True, pinned=True),
                   "OT hrs": st.column_config.NumberColumn(min_value=0.0, step=0.5, format="%.1f"),
                   "Recovery ₹": st.column_config.NumberColumn(min_value=0.0, step=1.0, format="%.0f")}
            for c in cols.values():
                cfg[c] = st.column_config.SelectboxColumn(c, options=["P", "H", "L"], width="small")
            ver = st.session_state.get("att_ver", 0)
            edited = st.data_editor(pd.DataFrame(recs), hide_index=True, use_container_width=True,
                                    column_config=cfg, key=f"att_{mk}_{ver}")
            c1, c2, _ = st.columns([1, 2, 3])
            if c1.button("💾 Save attendance", type="primary", key="att_save"):
                ops = 0
                for s, (_, row) in zip(staff, edited.iterrows()):
                    marks = {str(d): row[c] for d, c in cols.items() if row[c] in ("P", "H", "L")}
                    db.set_doc("attendance", f"{mk}_{s['id']}", {
                        "month": mk, "staff_id": s["id"], "marks": marks,
                        "ot": num(row["OT hrs"]), "recovery": num(row["Recovery ₹"])}, merge=False, new=True)
                    ops += 1
                db.audit("attendance_saved", f"{mk} ({ops} staff)")
                st.session_state["att_ver"] = ver + 1
                st.toast("Attendance saved", icon="✅")
                st.rerun()
            if c2.button("Fill blanks as Present (non-Sundays up to today)", key="att_fill"):
                today = util.today()
                for s in staff:
                    a = att.get(s["id"], {})
                    marks = dict(a.get("marks") or {})
                    for d in range(1, n_days + 1):
                        dd = date(year, month, d)
                        if dd <= today and dd.weekday() != 6 and str(d) not in marks:
                            marks[str(d)] = "P"
                    db.set_doc("attendance", f"{mk}_{s['id']}", {
                        "month": mk, "staff_id": s["id"], "marks": marks,
                        "ot": num(a.get("ot")), "recovery": num(a.get("recovery"))}, merge=False, new=True)
                st.session_state["att_ver"] = ver + 1
                st.rerun()

    with t_pay:
        pay = calc.payroll(m["staff"], list(att.values()), advances, m["payroll"], mk)
        ui.kpis([("Gross payroll", rupee(sum(p["gross"] for p in pay)), month_label(mk)),
                 ("Advances recovered", rupee(sum(p["adv"] for p in pay)), ""),
                 ("Net payable", rupee(sum(p["net"] for p in pay)), "", "good")])
        if pay:
            st.dataframe(pd.DataFrame([{
                "Staff": p["name"], "Salary ₹": p["salary"], "Day rate ₹": p["dayRate"], "Pay days": p["payDays"],
                "Half": p["half"], "Leave": p["leave"], "OT hrs": p["ot"], "OT pay ₹": p["otPay"],
                "Gross ₹": p["gross"], "Advances ₹": p["adv"], "Recovery ₹": p["recovery"], "Net payable ₹": p["net"]}
                for p in pay]), hide_index=True, use_container_width=True)
        else:
            ui.empty("No payroll data yet.")

    with t_adv:
        names = {s["id"]: s["name"] for s in m["staff"]}
        rows = sorted(advances, key=lambda r: r.get("date", ""), reverse=True)
        ui.crud(
            key="adv", label="advance", add_label="➕ Add advance", collection="advances", rows=rows,
            defaults={"date": util.today_iso()},
            fields=[dict(key="date", label="Date", type="date"),
                    dict(key="staff_id", label="Staff", type="select", options=list(names), labels=names),
                    dict(key="amount", label="Amount ₹", type="number")],
            validate=lambda v, ex: "Amount must be greater than zero." if v["amount"] <= 0 else None,
            columns=[("Date", lambda r: r.get("date")), ("Staff", lambda r: names.get(r.get("staff_id"), "—")),
                     ("Amount ₹", lambda r: num(r.get("amount")), "money")])
