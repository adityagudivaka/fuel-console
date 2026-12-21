"""Daily Sales — full-page settlement entry (no pop-ups) + records + settlement editor."""
import uuid
from datetime import timedelta

import pandas as pd
import streamlit as st

from core import auth, calc, data, db, settlement, ui, util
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

    # ---- Step 1 : shift details
    with st.container(border=True):
        ui.step(1, "Shift details")
        c1, c2 = st.columns(2)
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
    dstr = d.isoformat()

    # ---- Step 2 : nozzles + readings
    recent = db.list_docs("daily_sales", (d - timedelta(days=60)).isoformat(), dstr)
    with st.container(border=True):
        ui.step(2, "Nozzle readings")
        sel = st.pills("Tap the nozzles this pump boy handled", list(nz_by_pump),
                       selection_mode="multi", key=f"s_noz_{ver}",
                       format_func=lambda p: f"{p} · {nz_by_pump[p]['product']}") or []
        if not sel:
            st.caption("Select at least one nozzle to enter readings.")
        lines = []
        for p in sel:
            n = nz_by_pump[p]
            prod = n["product"]
            rate = pb.rate(dstr, prod)
            last, last_d = _last_close(recent, p)
            with st.container(border=True):
                cls = "ms" if prod == "MS" else "hsd"
                st.markdown(f'**{util.esc(p)}** <span class="afs-pill {cls}">{util.esc(prod)}</span> '
                            f'&nbsp; Rate ₹{rate:.2f}/L', unsafe_allow_html=True)
                if rate <= 0:
                    st.warning(f"No {prod} price on or before {dstr}. Add it under Fuel Prices.")
                a, b, c = st.columns(3)
                op = a.number_input("Opening reading", min_value=0.0, value=float(last or 0.0),
                                    step=0.01, format="%.2f", key=f"op_{ver}_{dstr}_{p}",
                                    help=(f"Last closing: {fmt(last, 2)} on {last_d}" if last is not None
                                          else "No earlier reading found — enter manually"))
                cl = b.number_input("Closing reading", min_value=0.0, value=None, step=0.01,
                                    format="%.2f", key=f"cl_{ver}_{dstr}_{p}", placeholder="Enter closing")
                te = c.number_input("Testing (L)", min_value=0.0, value=0.0, step=0.5,
                                    format="%.2f", key=f"te_{ver}_{dstr}_{p}")
                if cl is None:
                    st.caption("Enter the closing reading to see the sale.")
                elif cl < op:
                    st.error("Closing reading is lower than opening.")
                else:
                    diff = round2(cl - op)
                    net_l = round2(diff - te)
                    if net_l < 0:
                        st.error("Testing is more than the litres dispensed.")
                    st.markdown(
                        f'<div class="afs-calc">Dispensed <b>{fmt(diff, 2)} L</b> · Net <b>{fmt(net_l, 2)} L</b> '
                        f'· Net sale <b>{rupee(round2(net_l * rate), 2)}</b></div>', unsafe_allow_html=True)
                lines.append(dict(pump=p, prod=prod, rate=rate, open=op, close=cl, test=te))

    # ---- Step 3 : collections
    with st.container(border=True):
        ui.step(3, "Collections (₹)")
        c1, c2, c3, c4 = st.columns(4)
        bpe = c1.number_input("BharatPe", min_value=0.0, value=0.0, step=1.0, key=f"bpe_{ver}")
        ppe = c2.number_input("PhonePe / GPay", min_value=0.0, value=0.0, step=1.0, key=f"ppe_{ver}")
        ptm = c3.number_input("Paytm", min_value=0.0, value=0.0, step=1.0, key=f"ptm_{ver}")
        ong = c4.number_input("ONGO / Card", min_value=0.0, value=0.0, step=1.0, key=f"ong_{ver}")
        exp = st.number_input("Other expenses paid from this cash (₹)", min_value=0.0, value=0.0,
                              step=1.0, key=f"exp_{ver}")

    # ---- Step 4 : credit
    with st.container(border=True):
        ui.step(4, "Credit given (optional)")
        st.caption("One row per customer — also posted to the Customer Credit ledger.")
        cr_items = _credit_editor(f"cr_{ver}", [c["name"] for c in m["customers"]])
        other_cr = st.number_input("Other credit, not itemised (₹)", min_value=0.0, value=0.0,
                                   step=1.0, key=f"ocr_{ver}")
    total_credit = round2(sum(c["given"] for c in cr_items) + other_cr)

    # ---- Step 5 : engine oils
    with st.container(border=True):
        ui.step(5, "Engine oils sold (optional)")
        if m["oils"]:
            st.caption("Cash for oils is added to the cash to hand over; stock is reduced in Engine Oils.")
            oil_items = _oil_editor(f"oil_{ver}", m["oils"])
        else:
            st.caption("No oil products set up (Engine Oils page).")
            oil_items = []
    oil_val = round2(sum(o["value"] for o in oil_items))

    # ---- Summary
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
    digital = bpe + ppe + ptm + ong
    cash = round2(gross - test_amt - digital - total_credit - exp + oil_val)
    with st.container(border=True):
        ui.step(6, "Summary & save")
        ui.kpis([("Petrol net litres", f"{fmt(ms_l, 2)} L", "", "ms"),
                 ("Diesel net litres", f"{fmt(hsd_l, 2)} L", "", "hsd"),
                 ("Net fuel sale", rupee(net_amt), ""),
                 ("Digital", rupee(digital), ""),
                 ("Credit", rupee(total_credit), ""),
                 ("Oils", rupee(oil_val), ""),
                 ("💵 Cash to hand over", rupee(cash), "net sale − digital − credit − expenses + oils",
                  "good big" if cash >= 0 else "bad big")])
        todo, problems = [], []
        if not lines:
            todo.append("Select at least one nozzle.")
        for l in lines:
            if l["close"] is None:
                todo.append(f"{l['pump']}: enter the closing reading.")
            elif l["close"] < l["open"]:
                problems.append(f"{l['pump']}: closing is lower than opening.")
            elif l["test"] > l["close"] - l["open"]:
                problems.append(f"{l['pump']}: testing is more than litres dispensed.")
        dup = [l["pump"] for l in lines if any(r.get("pump") == l["pump"] and r.get("date") == dstr for r in recent)]
        allow_dup = True
        if dup:
            st.warning(f"Entries already exist on {dstr} for: {', '.join(dup)}.")
            allow_dup = st.checkbox("Save anyway (this is an additional entry)", key=f"dup_{ver}")
        if cash < 0:
            st.warning("Cash to hand over is negative — please re-check collections and credit.")
        for pr in problems:
            st.error(pr)
        if todo:
            st.caption("To finish: " + " · ".join(todo))
        if st.button("✅ Save settlement", type="primary", disabled=bool(problems or todo) or not allow_dup,
                     key=f"save_{ver}"):
            sid = uuid.uuid4().hex[:12]
            ops = []
            for i, l in enumerate(lines):
                first = i == 0
                doc = dict(date=dstr, boy=boy["name"], staff_id=boy["id"], pump=l["pump"], prod=l["prod"],
                           open=l["open"], close=l["close"], test=l["test"], settlement_id=sid,
                           entered_by=user["username"], carrier=first)
                for k, v in (("bpe", bpe), ("ppe", ppe), ("ptm", ptm), ("ong", ong), ("exp", exp),
                             ("cr", total_credit), ("ocr", other_cr), ("oil", oil_val)):
                    doc[k] = round2(v) if first else 0.0
                ops.append(("add", "daily_sales", doc))
            for c in cr_items:
                ops.append(("add", "credit", dict(
                    date=dstr, customer=c["customer"], particulars=f"Fuel sale — {boy['name']}",
                    given=c["given"], paid=0.0, mode="", settlement_id=sid)))
            for o in oil_items:
                ops.append(("add", "oil_sales", dict(date=dstr, name=o["name"], qty=o["qty"], value=o["value"],
                                                     boy=boy["name"], settlement_id=sid)))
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
                        "Credit ₹": s["cr"], "Expenses ₹": s["exp"], "Oils ₹": s["oil"], "Cash ₹": s["cash"]}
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
    lines, credit_rows, oil_rows = settlement.load(sid)  # firm-scoped query
    if not lines:
        st.warning("This settlement no longer exists.")
        return
    car = settlement.carrier(lines)
    staff = m["staff"]
    names = [s["name"] for s in staff]
    k = f"se_{sid}_{ver}"
    with st.container(border=True):
        st.markdown(f"**Edit settlement — {util.esc(car.get('boy', ''))}, {car.get('date')}** "
                    f"· nozzles {', '.join(str(l.get('pump')) for l in lines)}")
        c1, c2 = st.columns(2)
        d = c1.date_input("Date", value=util.parse_date(car.get("date")) or util.today(),
                          max_value=util.today(), key=f"{k}_d")
        boy_opts = names if car.get("boy") in names else [car.get("boy")] + names
        boy = c2.selectbox("Pump boy", boy_opts, index=boy_opts.index(car.get("boy")), key=f"{k}_b")
        st.markdown("**Collections (₹)**")
        cc = st.columns(6)
        money = {}
        for col, (fk, lbl) in zip(cc, (("bpe", "BharatPe"), ("ppe", "PhonePe / GPay"), ("ptm", "Paytm"),
                                       ("ong", "ONGO / Card"), ("exp", "Expenses"), ("ocr", "Other credit"))):
            cur = settlement.other_credit(car, credit_rows) if fk == "ocr" else num(car.get(fk))
            money[fk] = col.number_input(lbl, min_value=0.0, value=float(max(cur, 0.0)), step=1.0, key=f"{k}_{fk}")
        st.markdown("**Credit given** — add, change or delete rows (select a row and press Delete)")
        cr_new = _credit_editor(f"{k}_cr", [c["name"] for c in m["customers"]], credit_rows)
        st.markdown("**Engine oils sold**")
        oil_new = _oil_editor(f"{k}_oil", m["oils"], oil_rows)

        tmp = [dict(l) for l in lines]
        for l in tmp:
            for f in settlement.CARRIER_FIELDS:
                l[f] = 0.0
        tmp[0].update({f: money[f] for f in settlement.COLLECTIONS})
        tmp[0]["cr"] = sum(c["given"] for c in cr_new) + money["ocr"]
        tmp[0]["oil"] = sum(o["value"] for o in oil_new)
        new_cash = calc.agg_sales(tmp, calc.PriceBook(m["price_log"], m["products"]))["cash"]
        st.markdown(f'<div class="afs-calc">Cash to hand over after changes: <b>{rupee(new_cash)}</b></div>',
                    unsafe_allow_html=True)

        b1, b2, b3 = st.columns([1, 1, 2])
        if b1.button("💾 Save settlement", type="primary", key=f"{k}_save"):
            staff_id = next((s["id"] for s in staff if s["name"] == boy), car.get("staff_id"))
            ops = settlement.plan_edit(lines, credit_rows, oil_rows, date=d.isoformat(), boy=boy,
                                       staff_id=staff_id, money=money, credit_new=cr_new, oil_new=oil_new,
                                       oils=m["oils"], sid=sid)
            settlement.commit(ops)
            db.audit("settlement_edit", f"sid={sid} {d.isoformat()} {boy}")
            st.session_state["sett_ver"] = ver + 1
            st.toast("Settlement updated", icon="✅")
            st.rerun()
        if auth.can_delete(auth.current_user().get("role", "")):
            ok = b3.checkbox("Confirm: delete the whole settlement (nozzle lines, credit and oil rows)",
                             key=f"{k}_cf")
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
                     ("Cash ₹", lambda r: calc.calc_sale(r, pb)["cash"], "money")])
