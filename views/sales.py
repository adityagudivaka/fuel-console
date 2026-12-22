"""Daily Sales — full-page settlement entry (no pop-ups) + records + settlement editor."""
import uuid
from datetime import timedelta

import pandas as pd
import streamlit as st

from core import auth, calc, config, data, db, settlement, ui, util
from core.util import fmt, num, rupee, round2


def render():
    user = auth.current_user()
    m = data.master()
    ui.header("Daily Sales", "Pump-boy settlement — readings, testing, collections, credit, oils",
              m["station"].get("name", ""))
    if not m["nozzles"]:
        st.warning("No pumps/nozzles are set up yet. Ask the admin to add them in Setup.")
        return
    t_new, t_rec = st.tabs(["➕ New settlement", "📋 Records"])
    with t_new:
        _new_settlement(m, user)
    with t_rec:
        _records(m, user)


# ------------------------------------------------------------------ helpers
def _last_close(recent, pump):
    c = [r for r in recent if r.get("pump") == pump and r.get("close") is not None]
    if not c:
        return None, None
    r = max(c, key=lambda x: (x.get("date", ""), str(x.get("created_at", ""))))
    return num(r["close"]), r["date"]


def _credit_editor(key, names, rows=None):
    """rows: [{"id", "customer", "given"}] → data_editor; returns [{"id", "customer", "given"}]."""
    rows = rows or []
    df = pd.DataFrame({
        "id": pd.Series([r.get("id") for r in rows], dtype="object"),
        "Customer": pd.Series([r.get("customer") for r in rows], dtype="object"),
        "Amount ₹": pd.Series([num(r.get("given")) for r in rows], dtype="float"),
    })
    opts = sorted(set(names) | {r.get("customer") for r in rows if r.get("customer")})
    out = st.data_editor(
        df, num_rows="dynamic", hide_index=True, width="stretch", key=key,
        column_order=["Customer", "Amount ₹"],
        column_config={"Customer": st.column_config.SelectboxColumn("Customer", options=opts, required=True),
                       "Amount ₹": st.column_config.NumberColumn("Amount ₹", min_value=0.0,
                                                                 format="%.2f", required=True)})
    items = []
    for _, row in out.iterrows():
        amt = num(row.get("Amount ₹"))
        if row.get("Customer") and amt > 0:
            rid = row.get("id")
            items.append({"id": rid if isinstance(rid, str) and rid else None,
                          "customer": row["Customer"], "given": round2(amt)})
    return items


def _oil_editor(key, oils, rows=None):
    """rows: [{"id", "name", "qty"}] → data_editor; returns [{"id", "name", "qty", "value"}]."""
    rows = rows or []
    df = pd.DataFrame({
        "id": pd.Series([r.get("id") for r in rows], dtype="object"),
        "Oil product": pd.Series([r.get("name") for r in rows], dtype="object"),
        "Qty": pd.Series([num(r.get("qty")) for r in rows], dtype="float"),
    })
    opts = sorted({o["name"] for o in oils} | {r.get("name") for r in rows if r.get("name")})
    out = st.data_editor(
        df, num_rows="dynamic", hide_index=True, width="stretch", key=key,
        column_order=["Oil product", "Qty"],
        column_config={"Oil product": st.column_config.SelectboxColumn("Oil product", options=opts, required=True),
                       "Qty": st.column_config.NumberColumn("Qty", min_value=0.0, step=1.0,
                                                            format="%.0f", required=True)})
    items = []
    for _, row in out.iterrows():
        q = num(row.get("Qty"))
        if row.get("Oil product") and q > 0:
            rid = row.get("id")
            items.append({"id": rid if isinstance(rid, str) and rid else None, "name": row["Oil product"],
                          "qty": round2(q), "value": round2(q * calc.oil_price(oils, row["Oil product"]))})
    return items


def _exp_editor(key, categories, staff, rows=None):
    """Itemised expenses paid from the shift cash.
    rows: [{"id", "category", "description", "amount", "staff_id"}] → (items, errors)."""
    rows = rows or []
    sname = {s["id"]: s["name"] for s in staff}
    sid_by_name = {v: k for k, v in sname.items()}
    df = pd.DataFrame({
        "id": pd.Series([r.get("id") for r in rows], dtype="object"),
        "Category": pd.Series([r.get("category") for r in rows], dtype="object"),
        "Staff": pd.Series([sname.get(r.get("staff_id")) for r in rows], dtype="object"),
        "Reason / details": pd.Series([r.get("description") or "" for r in rows], dtype="object"),
        "Amount ₹": pd.Series([num(r.get("amount")) for r in rows], dtype="float"),
    })
    cats = list(categories) + sorted({r.get("category") for r in rows if r.get("category")} - set(categories))
    out = st.data_editor(
        df, num_rows="dynamic", hide_index=True, width="stretch", key=key,
        column_order=["Category", "Staff", "Reason / details", "Amount ₹"],
        column_config={
            "Category": st.column_config.SelectboxColumn("Category", options=cats, required=True, width="medium"),
            "Staff": st.column_config.SelectboxColumn(
                "Staff (advance)", options=sorted(sid_by_name), width="medium",
                help=f"Required for “{config.ADVANCE_CATEGORY}” — posted to that person's advance account"),
            "Reason / details": st.column_config.TextColumn(
                "Reason / details", width="large", help=f"Required when the category is “{config.OTHER_CATEGORY}”"),
            "Amount ₹": st.column_config.NumberColumn("Amount ₹", min_value=0.0, format="%.2f", required=True)})
    items, errors = [], []
    for i, row in out.iterrows():
        amt = num(row.get("Amount ₹"))
        cat = row.get("Category") if isinstance(row.get("Category"), str) else ""
        desc = row.get("Reason / details") if isinstance(row.get("Reason / details"), str) else ""
        staff_name = row.get("Staff") if isinstance(row.get("Staff"), str) else ""
        if not cat and amt <= 0 and not desc.strip():
            continue
        n = len(items) + len(errors) + 1
        if not cat:
            errors.append(f"Expense row {n}: choose a category.")
            continue
        if amt <= 0:
            errors.append(f"Expense row {n}: enter the amount.")
            continue
        if cat == config.OTHER_CATEGORY and not desc.strip():
            errors.append(f"Expense row {n}: enter a reason for “{config.OTHER_CATEGORY}”.")
            continue
        if cat == config.ADVANCE_CATEGORY and staff_name not in sid_by_name:
            errors.append(f"Expense row {n}: pick the staff member who took the advance.")
            continue
        rid = row.get("id")
        items.append({"id": rid if isinstance(rid, str) and rid else None, "category": cat,
                      "description": desc.strip(), "amount": round2(amt),
                      "staff_id": sid_by_name.get(staff_name) if cat == config.ADVANCE_CATEGORY else None})
    return items, errors


def _repay_editor(key, names, rows=None):
    """Customer repayments received during the shift. rows: [{"id", "customer", "paid", "mode"}]."""
    rows = rows or []
    df = pd.DataFrame({
        "id": pd.Series([r.get("id") for r in rows], dtype="object"),
        "Customer": pd.Series([r.get("customer") for r in rows], dtype="object"),
        "Amount ₹": pd.Series([num(r.get("paid")) for r in rows], dtype="float"),
        "Mode": pd.Series([r.get("mode") or "Cash" for r in rows], dtype="object"),
    })
    opts = sorted(set(names) | {r.get("customer") for r in rows if r.get("customer")})
    out = st.data_editor(
        df, num_rows="dynamic", hide_index=True, width="stretch", key=key,
        column_order=["Customer", "Amount ₹", "Mode"],
        column_config={"Customer": st.column_config.SelectboxColumn("Customer", options=opts, required=True),
                       "Amount ₹": st.column_config.NumberColumn("Amount ₹", min_value=0.0,
                                                                 format="%.2f", required=True),
                       "Mode": st.column_config.SelectboxColumn("Mode", options=config.REPAY_MODES,
                                                                default="Cash", required=True)})
    items = []
    for _, row in out.iterrows():
        amt = num(row.get("Amount ₹"))
        if row.get("Customer") and amt > 0:
            rid = row.get("id")
            mode = row.get("Mode") if row.get("Mode") in config.REPAY_MODES else "Cash"
            items.append({"id": rid if isinstance(rid, str) and rid else None,
                          "customer": row["Customer"], "paid": round2(amt), "mode": mode})
    return items


# --------------------------------------------------------- new settlement
def _new_settlement(m, user):
    role = user["role"]
    ver = st.session_state.get("sale_ver", 0)
    flash = st.session_state.pop("sale_flash", None)
    if flash:
        st.success(flash, icon="✅")

    today = util.today()
    pb = calc.PriceBook(m["price_log"], m["products"])
    staff = [s for s in m["staff"] if s.get("status", "Active") == "Active"]
    nz_by_pump = {data.pump_label(n): n for n in m["nozzles"]}
    customers = [c["name"] for c in m["customers"]]

    # ---- 1 · shift
    with st.container(border=True):
        ui.step(1, "Shift", "date, pump boy and the nozzles handled")
        c1, c2, c3 = st.columns([1, 1.2, 3.4])
        if role == "pump_boy":
            d = c1.date_input("Date", value=today, min_value=today - timedelta(days=1),
                              max_value=today, key=f"s_date_{ver}")
            me = next((s for s in staff if s["id"] == user.get("staff_id")), None)
            if not me:
                c2.error("Your login is not linked to an active staff record. Please ask the admin.")
                return
            c2.text_input("Pump boy", value=me["name"], disabled=True, key=f"s_boy_{ver}")
            boy = me
        else:
            if not staff:
                st.warning("No active staff found. Add staff in Setup first.")
                return
            d = c1.date_input("Date", value=today, max_value=today, key=f"s_date_{ver}")
            boy = c2.selectbox("Pump boy", staff, format_func=lambda s: s["name"], key=f"s_boy_{ver}")
        with c3:
            sel = st.pills("Nozzles", list(nz_by_pump), selection_mode="multi", key=f"s_noz_{ver}",
                           format_func=lambda p: f"{p} · {nz_by_pump[p]['product']}") or []
    dstr = d.isoformat()

    # ---- 2 · readings (one compact row per nozzle)
    recent = db.list_docs("daily_sales", (d - timedelta(days=60)).isoformat(), dstr)
    lines = []
    with st.container(border=True):
        ui.step(2, "Meter readings", "opening is pre-filled from the last closing")
        if not sel:
            st.caption("Select the nozzles above to enter readings.")
        else:
            w = [1.3, 1.2, 1.2, 0.9, 0.9, 2.4]
            h = st.columns(w)
            for col, t in zip(h, ("Nozzle", "Opening", "Closing", "Testing L", "2T oil L", "Result")):
                col.caption(t)
        t2_rate = pb.rate(dstr, calc.T2)
        for p in sel:
            n = nz_by_pump[p]
            prod = n["product"]
            rate = pb.rate(dstr, prod)
            last, last_d = _last_close(recent, p)
            c = st.columns(w, vertical_alignment="center")
            cls = "ms" if prod == "MS" else "hsd"
            c[0].markdown(f'**{util.esc(p)}** <span class="afs-pill {cls}">{util.esc(prod)}</span><br>'
                          f'<span class="afs-muted">₹{rate:.2f}/L</span>', unsafe_allow_html=True)
            op = c[1].number_input("Opening", min_value=0.0, value=float(last or 0.0), step=0.01, format="%.2f",
                                   key=f"op_{ver}_{dstr}_{p}", label_visibility="collapsed",
                                   help=(f"Last closing: {fmt(last, 2)} on {last_d}" if last is not None
                                         else "No earlier reading found — enter manually"))
            cl = c[2].number_input("Closing", min_value=0.0, value=None, step=0.01, format="%.2f",
                                   key=f"cl_{ver}_{dstr}_{p}", placeholder="Closing",
                                   label_visibility="collapsed")
            te = c[3].number_input("Testing", min_value=0.0, value=0.0, step=0.5, format="%.2f",
                                   key=f"te_{ver}_{dstr}_{p}", label_visibility="collapsed")
            t2 = c[4].number_input("2T oil L", min_value=0.0, value=0.0, step=0.1, format="%.2f",
                                   key=f"t2_{ver}_{dstr}_{p}", label_visibility="collapsed",
                                   help=(f"2T oil sold at this nozzle, in litres · ₹{t2_rate:.2f}/L" if t2_rate
                                         else "Set the 2T price in Fuel Prices & Margins first"))
            t2_amt = round2(t2 * t2_rate)
            t2_txt = f' · 2T <b>{rupee(t2_amt, 2)}</b>' if t2 else ""
            if rate <= 0:
                c[5].warning(f"No {prod} price on {dstr} — add it in Fuel Prices.")
            elif cl is None:
                c[5].caption("Enter the closing reading")
            elif cl < op:
                c[5].error("Closing < opening")
            else:
                diff = round2(cl - op)
                net_l = round2(diff - te)
                if net_l < 0:
                    c[5].error("Testing > dispensed")
                else:
                    c[5].markdown(f'<div class="afs-calc">{fmt(diff, 2)} L − test = <b>{fmt(net_l, 2)} L</b>'
                                  f' · <b>{rupee(round2(net_l * rate), 2)}</b>{t2_txt}</div>',
                                  unsafe_allow_html=True)
            lines.append(dict(pump=p, prod=prod, rate=rate, open=op, close=cl, test=te, t2=round2(t2),
                              t2_amt=t2_amt))

    # ---- 3..6 · money in / money out, side by side
    left, right = st.columns(2, gap="medium")
    with left:
        with st.container(border=True):
            ui.step(3, "Digital collections", "₹")
            c1, c2, c3, c4 = st.columns(4)
            bpe = c1.number_input("BharatPe", min_value=0.0, value=0.0, step=1.0, key=f"bpe_{ver}")
            ppe = c2.number_input("PhonePe/GPay", min_value=0.0, value=0.0, step=1.0, key=f"ppe_{ver}")
            ptm = c3.number_input("Paytm", min_value=0.0, value=0.0, step=1.0, key=f"ptm_{ver}")
            ong = c4.number_input("ONGO/Card", min_value=0.0, value=0.0, step=1.0, key=f"ong_{ver}")
        with st.container(border=True):
            ui.step(4, "Credit given", "posted to Customer Credit")
            cr_items = _credit_editor(f"cr_{ver}", customers)
            other_cr = st.number_input("Other credit, not itemised (₹)", min_value=0.0, value=0.0,
                                       step=1.0, key=f"ocr_{ver}")
        with st.container(border=True):
            ui.step(5, "Credit repayments received", "reduces the customer's outstanding")
            rp_items = _repay_editor(f"rp_{ver}", customers)
            st.caption("Only **Cash** repayments are added to the cash to hand over.")
    with right:
        with st.container(border=True):
            ui.step(6, "Expenses paid from this cash", "also listed on the Expenses page")
            ex_items, ex_errors = _exp_editor(f"ex_{ver}", m["categories"], staff)
            st.caption(f"“{config.ADVANCE_CATEGORY}” needs the staff name and goes to their advance account; "
                       f"“{config.OTHER_CATEGORY}” needs a reason.")
        with st.container(border=True):
            ui.step(7, "Engine oils sold", "stock is reduced in Engine Oils")
            if m["oils"]:
                oil_items = _oil_editor(f"oil_{ver}", m["oils"])
            else:
                st.caption("No oil products set up (Engine Oils page).")
                oil_items = []

    total_credit = round2(sum(c["given"] for c in cr_items) + other_cr)
    oil_val = round2(sum(o["value"] for o in oil_items))
    exp_val = round2(sum(e["amount"] for e in ex_items))
    rcv_cash = round2(sum(r["paid"] for r in rp_items if r["mode"] == "Cash"))
    rcv_all = round2(sum(r["paid"] for r in rp_items))

    # ---- summary
    ready = [l for l in lines if l["close"] is not None and l["close"] >= l["open"]]
    ms_l = hsd_l = net_amt = gross = test_amt = 0.0
    for l in ready:
        diff = round2(l["close"] - l["open"])
        nl = round2(diff - l["test"])
        if l["prod"] == "MS":
            ms_l += nl
        else:
            hsd_l += nl
        gross += diff * l["rate"]
        test_amt += l["test"] * l["rate"]
        net_amt += nl * l["rate"]
    digital = round2(bpe + ppe + ptm + ong)
    t2_l = round2(sum(l["t2"] for l in lines))
    t2_val = round2(sum(l["t2_amt"] for l in ready))
    cash = round2(gross - test_amt - digital - total_credit - exp_val + oil_val + rcv_cash + t2_val)
    with st.container(border=True):
        ui.step(8, "Settlement summary")
        ui.summary_strip([("Petrol", f"{fmt(ms_l, 2)} L"), ("Diesel", f"{fmt(hsd_l, 2)} L"),
                          ("Net fuel sale", rupee(net_amt)), ("+ 2T oil", rupee(t2_val)), ("+ Oils", rupee(oil_val)),
                          ("+ Cash repaid", rupee(rcv_cash)), ("− Digital", rupee(digital)),
                          ("− Credit", rupee(total_credit)), ("− Expenses", rupee(exp_val)),
                          ("Cash to hand over", rupee(cash), True)])
        if rcv_all > rcv_cash:
            st.caption(f"Non-cash repayments of {rupee(rcv_all - rcv_cash)} (UPI / NEFT / Cheque) are recorded "
                       "against the customers but not added to the cash.")
        todo, problems = [], list(ex_errors)
        if not lines:
            todo.append("Select at least one nozzle.")
        for l in lines:
            if l["close"] is None:
                todo.append(f"{l['pump']}: enter the closing reading.")
            elif l["close"] < l["open"]:
                problems.append(f"{l['pump']}: closing is lower than opening.")
            elif l["test"] > l["close"] - l["open"]:
                problems.append(f"{l['pump']}: testing is more than litres dispensed.")
        if t2_l > 0 and pb.rate(dstr, calc.T2) <= 0:
            problems.append("2T oil entered but no 2T price is set — add it in Fuel Prices & Margins.")
        dup = [l["pump"] for l in lines if any(r.get("pump") == l["pump"] and r.get("date") == dstr for r in recent)]
        allow_dup = True
        if dup:
            st.warning(f"Entries already exist on {dstr} for: {', '.join(dup)}.")
            allow_dup = st.checkbox("Save anyway (this is an additional entry)", key=f"dup_{ver}")
        if cash < 0:
            st.warning("Cash to hand over is negative — please re-check collections, credit and expenses.")
        for pr in problems:
            st.error(pr)
        c1, c2 = st.columns([1, 3], vertical_alignment="center")
        if todo:
            c2.caption("To finish: " + " · ".join(todo))
        else:
            c2.caption(f"Saving also marks **{util.esc(boy['name'])}** present on {dstr} in Attendance "
                       "(an existing H / L mark is kept).")
        if c1.button("✅ Save settlement", type="primary", disabled=bool(problems or todo) or not allow_dup,
                     key=f"save_{ver}", width="stretch"):
            sid = uuid.uuid4().hex[:12]
            ops = []
            for i, l in enumerate(lines):
                first = i == 0
                doc = dict(date=dstr, boy=boy["name"], staff_id=boy["id"], pump=l["pump"], prod=l["prod"],
                           open=l["open"], close=l["close"], test=l["test"], t2=l["t2"], settlement_id=sid,
                           entered_by=user["username"], carrier=first)
                for k, v in (("bpe", bpe), ("ppe", ppe), ("ptm", ptm), ("ong", ong), ("exp", exp_val),
                             ("oexp", 0.0), ("cr", total_credit), ("ocr", other_cr), ("oil", oil_val),
                             ("rcv", rcv_cash)):
                    doc[k] = round2(v) if first else 0.0
                ops.append(("add", "daily_sales", doc))
            row_ops, _, _ = settlement.plan_new_rows(date=dstr, boy=boy["name"], sid=sid, credit_new=cr_items,
                                                     repay_new=rp_items, exp_new=ex_items)
            ops += row_ops
            for o in oil_items:
                ops.append(("add", "oil_sales", dict(date=dstr, name=o["name"], qty=o["qty"], value=o["value"],
                                                     boy=boy["name"], settlement_id=sid)))
            ops += settlement.mark_present_ops(dstr, boy["id"])
            db.batch(ops)
            db.audit("sale_settlement", f"{dstr} {boy['name']} {len(lines)} nozzle(s) sid={sid}")
            st.session_state["sale_ver"] = ver + 1
            st.session_state["sale_flash"] = (
                f"Settlement saved for {boy['name']} — cash to hand over {rupee(cash)}.")
            st.rerun()


# ----------------------------------------------------------------- records
def _records(m, user):
    role = user["role"]
    today = util.today()
    pb = calc.PriceBook(m["price_log"], m["products"])
    if role == "pump_boy":
        start = today - timedelta(days=6)
        rows = [r for r in db.list_docs("daily_sales", start.isoformat(), today.isoformat())
                if r.get("staff_id") == user.get("staff_id") or r.get("entered_by") == user["username"]]
        st.caption("Showing your entries for the last 7 days. Ask a manager to correct a mistake.")
    else:
        c1, c2 = st.columns([2, 2])
        rng = c1.date_input("Period", value=(today.replace(day=1), today), max_value=today, key="rec_rng")
        a, b = (rng if isinstance(rng, (list, tuple)) and len(rng) == 2 else (today, today))
        rows = db.list_docs("daily_sales", a.isoformat(), b.isoformat())
        boys = sorted({r.get("boy") for r in rows if r.get("boy")})
        pick = c2.multiselect("Pump boy", boys, key="rec_boy")
        if pick:
            rows = [r for r in rows if r.get("boy") in pick]
    if not rows:
        ui.empty("No sales entries for this selection.")
        return
    agg = calc.agg_sales(rows, pb)
    ui.kpis([("Petrol litres", f"{fmt(agg['ms'], 2)} L", "", "ms"), ("Diesel litres", f"{fmt(agg['hsd'], 2)} L", "", "hsd"),
             ("Net sale", rupee(agg["net"]), ""), ("Digital", rupee(agg["digital"]), ""),
             ("Credit", rupee(agg["cr"]), ""), ("Oils", rupee(agg["oil"]), ""),
             ("2T oil", rupee(agg["t2Rs"]), f"{fmt(agg['t2'], 2)} L"),
             ("Cash given", rupee(agg["cash"]), "", "good")])

    readonly = role == "pump_boy"
    if readonly:
        view = "By settlement"
    else:
        view = st.radio("View", ["By settlement", "By nozzle line"], horizontal=True, key="rec_view")
    if view == "By settlement":
        _by_settlement(m, rows, pb, readonly)
    else:
        _by_line(m, rows, pb)


def _by_settlement(m, rows, pb, readonly):
    sett = calc.by_settlement(rows, pb)
    df = pd.DataFrame([{"Date": s["date"], "Pump boy": s["boy"], "Nozzles": s["nozzles"],
                        "MS L": s["ms"], "HSD L": s["hsd"], "Net ₹": s["net"], "Digital ₹": s["digital"],
                        "Credit ₹": s["cr"], "Expenses ₹": s["exp"], "Oils ₹": s["oil"], "2T ₹": s["t2Rs"],
                        "Repaid (cash) ₹": s.get("rcv", 0.0), "Cash ₹": s["cash"]}
                       for s in sett])
    ver = st.session_state.get("sett_ver", 0)
    ev = st.dataframe(df, hide_index=True, width="stretch", on_select="ignore" if readonly else "rerun",
                      selection_mode="single-row", key=f"sett_tbl_{ver}")
    ui.export_buttons("sett_exp", "Sales settlements", df)
    if readonly:
        return
    st.caption("Tap a settlement to edit its collections, credit and oil entries, or delete it.")
    sel = ev.selection.rows if ev and getattr(ev, "selection", None) else []
    if not sel or sel[0] >= len(sett):
        return
    s = sett[sel[0]]
    if not s["linked"]:
        st.info("This is an older single-line entry — edit it under “By nozzle line”.")
        return
    _edit_settlement(m, s["settlement_id"], ver)


def _edit_settlement(m, sid, ver):
    b = settlement.load(sid)  # firm-scoped query
    lines = b["lines"]
    if not lines:
        st.warning("This settlement no longer exists.")
        return
    car = settlement.carrier(lines)
    staff = m["staff"]
    names = [s["name"] for s in staff]
    customers = [c["name"] for c in m["customers"]]
    given_rows = [c for c in b["credit"] if not settlement.is_repayment(c)]
    repay_rows = [c for c in b["credit"] if settlement.is_repayment(c)]
    k = f"se_{sid}_{ver}"
    with st.container(border=True):
        ui.section(f"Edit settlement — {car.get('boy', '')}, {car.get('date')}",
                   "nozzles " + ", ".join(str(l.get("pump")) for l in lines))
        c1, c2, *cc = st.columns([1.1, 1.3, 1, 1, 1, 1, 1, 1])
        d = c1.date_input("Date", value=util.parse_date(car.get("date")) or util.today(),
                          max_value=util.today(), key=f"{k}_d")
        boy_opts = names if car.get("boy") in names else [car.get("boy")] + names
        boy = c2.selectbox("Pump boy", boy_opts, index=boy_opts.index(car.get("boy")), key=f"{k}_b")
        money = {}
        for col, (fk, lbl) in zip(cc, (("bpe", "BharatPe"), ("ppe", "PhonePe/GPay"), ("ptm", "Paytm"),
                                       ("ong", "ONGO/Card"), ("ocr", "Other credit"),
                                       ("oexp", "Other exp."))):
            if fk == "ocr":
                cur = settlement.other_credit(car, given_rows)
            elif fk == "oexp":
                cur = settlement.other_exp(car, b["exp"])
            else:
                cur = num(car.get(fk))
            money[fk] = col.number_input(lbl, min_value=0.0, value=float(max(cur, 0.0)), step=1.0,
                                         key=f"{k}_{fk}",
                                         help="Not itemised (older entries)" if fk in ("ocr", "oexp") else None)
        left, right = st.columns(2, gap="medium")
        with left:
            ui.section("Credit given", "select a row and press Delete to remove it")
            cr_new = _credit_editor(f"{k}_cr", customers, given_rows)
            ui.section("Credit repayments received")
            rp_new = _repay_editor(f"{k}_rp", customers, repay_rows)
        with right:
            ui.section("Expenses paid from this cash")
            ex_new, ex_errors = _exp_editor(f"{k}_ex", m["categories"], staff, b["exp"])
            ui.section("Engine oils sold")
            oil_new = _oil_editor(f"{k}_oil", m["oils"], b["oil"])

        tmp = [dict(l) for l in lines]
        for l in tmp:
            for f in settlement.CARRIER_FIELDS:
                l[f] = 0.0
        tmp[0].update({f: money[f] for f in settlement.COLLECTIONS})
        tmp[0]["cr"] = sum(c["given"] for c in cr_new) + money["ocr"]
        tmp[0]["exp"] = sum(e["amount"] for e in ex_new) + money["oexp"]
        tmp[0]["oil"] = sum(o["value"] for o in oil_new)
        tmp[0]["rcv"] = sum(r["paid"] for r in rp_new if r["mode"] == "Cash")
        new_cash = calc.agg_sales(tmp, calc.PriceBook(m["price_log"], m["products"]))["cash"]
        st.markdown(f'<div class="afs-calc">Cash to hand over after changes: <b>{rupee(new_cash)}</b></div>',
                    unsafe_allow_html=True)
        for e in ex_errors:
            st.error(e)

        b1, b2, b3 = st.columns([1, 1, 2])
        if b1.button("💾 Save settlement", type="primary", key=f"{k}_save", disabled=bool(ex_errors)):
            staff_id = next((s["id"] for s in staff if s["name"] == boy), car.get("staff_id"))
            ops = settlement.plan_edit(b, date=d.isoformat(), boy=boy, staff_id=staff_id, money=money,
                                       credit_new=cr_new, oil_new=oil_new, oils=m["oils"], sid=sid,
                                       exp_new=ex_new, repay_new=rp_new)
            if d.isoformat() != car.get("date") or staff_id != car.get("staff_id"):
                ops += settlement.mark_present_ops(d.isoformat(), staff_id)
            settlement.commit(ops)
            db.audit("settlement_edit", f"sid={sid} {d.isoformat()} {boy}")
            st.session_state["sett_ver"] = ver + 1
            st.toast("Settlement updated", icon="✅")
            st.rerun()
        if auth.can_delete(auth.current_user().get("role", "")):
            ok = b3.checkbox("Confirm: delete the whole settlement (nozzle lines, credit, repayments, "
                             "expenses and oil rows)", key=f"{k}_cf")
            if b2.button("🗑 Delete settlement", key=f"{k}_del", disabled=not ok):
                settlement.delete_settlement(sid)
                db.audit("settlement_delete", f"sid={sid} {car.get('date')} {car.get('boy')}")
                st.session_state["sett_ver"] = ver + 1
                st.toast("Settlement deleted", icon="🗑")
                st.rerun()
        else:
            b3.caption("Your role cannot delete records.")


def _by_line(m, rows, pb):
    rows = sorted(rows, key=lambda r: (r.get("date", ""), str(r.get("pump", ""))), reverse=True)
    pumps = [data.pump_label(n) for n in m["nozzles"]]
    nz = {data.pump_label(n): n["product"] for n in m["nozzles"]}
    st.caption("Correct readings here. Date, pump boy, collections, credit and oils are edited per settlement.")
    fields = [
        dict(key="pump", label="Pump / nozzle", type="select", options=pumps),
        dict(key="open", label="Opening reading", type="number", step=0.01),
        dict(key="close", label="Closing reading", type="number", step=0.01),
        dict(key="test", label="Testing (L)", type="number", step=0.5),
        dict(key="t2", label="2T oil sold (L)", type="number", step=0.1),
    ]

    def validate(v, _):
        if v["close"] < v["open"]:
            return "Closing reading cannot be lower than opening."
        if v["test"] > v["close"] - v["open"]:
            return "Testing cannot be more than litres dispensed."
        return None

    def transform(v, _):
        return {**v, "prod": nz.get(v["pump"], "MS")}

    ui.crud(key="sales", label="sale line", collection="daily_sales", rows=rows, add=False,
            fields=fields, validate=validate, transform=transform,
            delete_fn=settlement.delete_line, export_title="Sales lines",
            columns=[("Date", lambda r: r.get("date")), ("Pump boy", lambda r: r.get("boy")),
                     ("Pump", lambda r: r.get("pump")), ("Fuel", lambda r: r.get("prod")),
                     ("Opening", lambda r: num(r.get("open")), "d2"), ("Closing", lambda r: num(r.get("close")), "d2"),
                     ("Net L", lambda r: calc.calc_sale(r, pb)["netL"], "d2"),
                     ("Rate", lambda r: calc.calc_sale(r, pb)["rate"], "d2"),
                     ("Net ₹", lambda r: calc.calc_sale(r, pb)["netAmt"], "money"),
                     ("Digital ₹", lambda r: calc.calc_sale(r, pb)["digital"], "money"),
                     ("Credit ₹", lambda r: num(r.get("cr")), "money"),
                     ("Oils ₹", lambda r: num(r.get("oil")), "money"),
                     ("2T L", lambda r: num(r.get("t2")), "d2"),
                     ("Cash ₹", lambda r: calc.calc_sale(r, pb)["cash"], "money")])
