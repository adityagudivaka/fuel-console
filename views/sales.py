"""Daily Sales — full-page settlement entry (no pop-ups) + records."""
import uuid
from datetime import timedelta

import pandas as pd
import streamlit as st

from core import auth, calc, data, db, ui, util
from core.util import fmt, num, rupee, round2


def render():
    user = auth.current_user()
    m = data.master()
    ui.header("Daily Sales", "Pump-boy settlement — readings, testing, digital collections, credit",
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
    r = max(c, key=lambda x: (x.get("date", ""), x.get("created_at", "")))
    return num(r["close"]), r["date"]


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
                c2.error("Your login is not linked to a staff record. Please ask the admin.")
                return
            c2.text_input("Pump boy", value=me["name"], disabled=True, key=f"s_boy_{ver}")
            boy = me
        else:
            d = c1.date_input("Date", value=today, max_value=today, key=f"s_date_{ver}")
            boy = c2.selectbox("Pump boy", staff, format_func=lambda s: s["name"], key=f"s_boy_{ver}")
            if not boy:
                st.warning("No active staff found. Add staff in Setup first.")
                return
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
        st.caption("Add one row per customer — these are also posted to the Customer Credit ledger.")
        names = [c["name"] for c in m["customers"]]
        base = pd.DataFrame({"Customer": pd.Series(dtype="object"), "Amount ₹": pd.Series(dtype="float")})
        cr_df = st.data_editor(
            base, num_rows="dynamic", hide_index=True, use_container_width=True, key=f"cr_{ver}",
            column_config={"Customer": st.column_config.SelectboxColumn("Customer", options=names, required=True),
                           "Amount ₹": st.column_config.NumberColumn("Amount ₹", min_value=0.0,
                                                                     format="%.2f", required=True)})
        other_cr = st.number_input("Other credit, not itemised (₹)", min_value=0.0, value=0.0,
                                   step=1.0, key=f"ocr_{ver}")
    cr_items = []
    for _, row in cr_df.iterrows():
        amt = num(row.get("Amount ₹"))
        if row.get("Customer") and amt > 0:
            cr_items.append((row["Customer"], amt))
    total_credit = round2(sum(a for _, a in cr_items) + other_cr)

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
    cash = round2(gross - test_amt - digital - total_credit - exp)
    with st.container(border=True):
        ui.step(5, "Summary & save")
        ui.kpis([("Petrol net litres", f"{fmt(ms_l, 2)} L", "", "ms"),
                 ("Diesel net litres", f"{fmt(hsd_l, 2)} L", "", "hsd"),
                 ("Net fuel sale", rupee(net_amt), ""),
                 ("Digital", rupee(digital), ""),
                 ("Credit", rupee(total_credit), ""),
                 ("💵 Cash to hand over", rupee(cash), "net sale − digital − credit − expenses",
                  "good big" if cash >= 0 else "bad big")])
        problems = []
        if not lines:
            problems.append("Select at least one nozzle.")
        for l in lines:
            if l["close"] is None:
                problems.append(f"{l['pump']}: closing reading missing.")
            elif l["close"] < l["open"]:
                problems.append(f"{l['pump']}: closing is lower than opening.")
        dup = [l["pump"] for l in lines if any(r.get("pump") == l["pump"] and r.get("date") == dstr for r in recent)]
        allow_dup = True
        if dup:
            st.warning(f"Entries already exist today for: {', '.join(dup)}.")
            allow_dup = st.checkbox("Save anyway (this is an additional entry)", key=f"dup_{ver}")
        if cash < 0:
            st.warning("Cash to hand over is negative — please re-check collections and credit.")
        for pr in problems:
            st.error(pr)
        if st.button("✅ Save settlement", type="primary", disabled=bool(problems) or not allow_dup,
                     key=f"save_{ver}"):
            sid = uuid.uuid4().hex[:12]
            ops = []
            for i, l in enumerate(lines):
                first = i == 0
                ops.append(("daily_sales", None, dict(
                    date=dstr, boy=boy["name"], staff_id=boy["id"], pump=l["pump"], prod=l["prod"],
                    open=l["open"], close=l["close"], test=l["test"],
                    bpe=bpe if first else 0.0, ppe=ppe if first else 0.0,
                    ptm=ptm if first else 0.0, ong=ong if first else 0.0,
                    cr=total_credit if first else 0.0, exp=exp if first else 0.0,
                    settlement_id=sid, entered_by=user["username"])))
            for cust, amt in cr_items:
                ops.append(("credit", None, dict(
                    date=dstr, customer=cust, particulars=f"Fuel sale — {boy['name']}",
                    given=amt, paid=0.0, mode="", settlement_id=sid)))
            db.add_many(ops)
            db.audit("sale_settlement", f"{dstr} {boy['name']} {len(lines)} nozzle(s)")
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
             ("Credit", rupee(agg["cr"]), ""), ("Cash given", rupee(agg["cash"]), "", "good")])

    if role == "pump_boy":
        view = "By settlement"
    else:
        view = st.radio("View", ["By settlement", "By nozzle line (edit)"], horizontal=True, key="rec_view")
    if view == "By settlement":
        sett = calc.by_settlement(rows, pb)
        df = pd.DataFrame([{"Date": s["date"], "Pump boy": s["boy"], "Nozzles": s["nozzles"],
                            "MS L": s["ms"], "HSD L": s["hsd"], "Net ₹": s["net"], "Digital ₹": s["digital"],
                            "Credit ₹": s["cr"], "Expenses ₹": s["exp"], "Cash ₹": s["cash"]} for s in sett])
        st.dataframe(df, hide_index=True, use_container_width=True)
        return

    rows = sorted(rows, key=lambda r: (r.get("date", ""), str(r.get("pump", ""))), reverse=True)
    pumps = [data.pump_label(n) for n in m["nozzles"]]
    nz = {data.pump_label(n): n["product"] for n in m["nozzles"]}
    staff_by_name = {s["name"]: s["id"] for s in m["staff"]}
    fields = [
        dict(key="date", label="Date", type="date", max_date=today),
        dict(key="boy", label="Pump boy", type="select", options=[s["name"] for s in m["staff"]]),
        dict(key="pump", label="Pump / nozzle", type="select", options=pumps),
        dict(key="open", label="Opening reading", type="number", step=0.01),
        dict(key="close", label="Closing reading", type="number", step=0.01),
        dict(key="test", label="Testing (L)", type="number", step=0.5),
        dict(key="bpe", label="BharatPe ₹", type="number"), dict(key="ppe", label="PhonePe / GPay ₹", type="number"),
        dict(key="ptm", label="Paytm ₹", type="number"), dict(key="ong", label="ONGO / Card ₹", type="number"),
        dict(key="cr", label="Total credit ₹", type="number"), dict(key="exp", label="Other expenses ₹", type="number"),
    ]

    def validate(v, _):
        return "Closing reading cannot be lower than opening." if v["close"] < v["open"] else None

    def transform(v, _):
        return {**v, "prod": nz.get(v["pump"], "MS"), "staff_id": staff_by_name.get(v["boy"])}

    ui.crud(key="sales", label="sale line", collection="daily_sales", rows=rows, add=False,
            fields=fields, validate=validate, transform=transform,
            columns=[("Date", lambda r: r.get("date")), ("Pump boy", lambda r: r.get("boy")),
                     ("Pump", lambda r: r.get("pump")), ("Fuel", lambda r: r.get("prod")),
                     ("Opening", lambda r: num(r.get("open")), "d2"), ("Closing", lambda r: num(r.get("close")), "d2"),
                     ("Net L", lambda r: calc.calc_sale(r, pb)["netL"], "d2"),
                     ("Rate", lambda r: calc.calc_sale(r, pb)["rate"], "d2"),
                     ("Net ₹", lambda r: calc.calc_sale(r, pb)["netAmt"], "money"),
                     ("Digital ₹", lambda r: calc.calc_sale(r, pb)["digital"], "money"),
                     ("Credit ₹", lambda r: num(r.get("cr")), "money"),
                     ("Cash ₹", lambda r: calc.calc_sale(r, pb)["cash"], "money")])
