"""Fuel Stock & Recon — tanks, daily dips tallied against meter sales, and the tanker load (purchase) log."""
import pandas as pd
import streamlit as st

from core import calc, data, db, ui, util
from core.util import fmt, month_key, month_label, num, round2, rupee

PRODUCTS = ["MS", "HSD"]
PROD_NAME = {"MS": "Petrol (MS)", "HSD": "Diesel (HSD)"}


def render():
    m = data.master()
    ui.header("Fuel Stock & Recon", "Tanks · daily dips tallied with sales + testing · tanker loads",
              m["station"].get("name", ""))
    tanks = db.list_docs("tanks")
    dips = db.list_docs("tank_dips")
    loads = db.list_docs("loads")
    t_dip, t_load, t_tank = st.tabs(["📏 Daily dips & tally", "🚚 Loads (purchase log)", "🛢️ Tanks"])
    with t_dip:
        _dips_tab(tanks, dips, loads)
    with t_load:
        _loads_tab(loads)
    with t_tank:
        _tanks_tab(tanks, dips)
    _legacy()


# ------------------------------------------------------------------ tanks
def _tanks_tab(tanks, dips):
    st.caption("Add every underground tank. A product can have several tanks — their dips are added together "
               "when tallying against that product's nozzle sales.")
    last = calc.last_dips(dips, "9999-12-31")
    rows = calc.active_tanks(tanks) + [t for t in tanks if t.get("status") == "Inactive"]
    names = {str(t.get("name", "")).strip().lower(): t["id"] for t in tanks}

    def validate(v, ex):
        n = v["name"].strip()
        if not n:
            return "Tank name is required."
        if names.get(n.lower()) not in (None, ex and ex["id"]):
            return "Another tank already has that name."
        if v["capacity"] <= 0:
            return "Enter the tank capacity in litres."
        return None

    def delete_fn(rec):
        n = sum(1 for d in dips if d.get("tank_id") == rec["id"])
        if n:
            return f"This tank has {n} dip record(s). Set its status to Inactive instead of deleting it."
        db.delete_doc("tanks", rec["id"])
        return None

    def fill(r):
        d = last.get(r["id"])
        cap = num(r.get("capacity"))
        return round2(num(d["dip"]) / cap * 100) if d and cap else None

    ui.crud(
        key="tanks", label="tank", add_label="➕ Add tank", collection="tanks", rows=rows,
        defaults={"product": "MS", "status": "Active", "capacity": 20000.0},
        transform=lambda v, _: {**v, "name": v["name"].strip()}, validate=validate, delete_fn=delete_fn,
        fields=[dict(key="name", label="Tank name / number (e.g. T1 – MS)", type="text"),
                dict(key="product", label="Product", type="select", options=PRODUCTS,
                     labels=PROD_NAME),
                dict(key="capacity", label="Capacity (L)", type="number", step=500.0, format="%.0f"),
                dict(key="status", label="Status", type="select", options=["Active", "Inactive"]),
                dict(key="remarks", label="Remarks", type="text", wide=True)],
        columns=[("Tank", lambda r: r.get("name")), ("Product", lambda r: r.get("product")),
                 ("Capacity (L)", lambda r: num(r.get("capacity")), "money"),
                 ("Last dip (L)", lambda r: num(last[r["id"]]["dip"]) if r["id"] in last else None, "money"),
                 ("Last dip date", lambda r: last[r["id"]]["date"] if r["id"] in last else "—"),
                 ("Fill %", fill, "l1"),
                 ("Status", lambda r: "🟢 Active" if r.get("status", "Active") == "Active" else "⚪ Inactive")],
        empty_msg="No tanks yet — add each MS and HSD tank to start taking dips.")


# ------------------------------------------------------------- daily dips
def _dips_tab(tanks, dips, loads):
    act = calc.active_tanks(tanks)
    if not act:
        ui.empty("Add your tanks first (🛢️ Tanks tab). Then enter today's dip for each tank here.")
        return
    today = util.today()
    c1, c2 = st.columns([1, 4], vertical_alignment="bottom")
    d = c1.date_input("Dip date", value=today, max_value=today, key="dip_date")
    dstr = d.isoformat()
    c2.caption("Enter **today's closing dip** for each tank. The previous dip is picked up automatically, and the "
               "change in stock (plus any loads received) is tallied with the meter sales + testing.")

    prev = calc.last_dips(dips, dstr)
    todays = {x["tank_id"]: x for x in dips if x.get("date") == dstr}
    df = pd.DataFrame({
        "tank_id": pd.Series([t["id"] for t in act], dtype="object"),
        "Tank": pd.Series([t.get("name") for t in act], dtype="object"),
        "Product": pd.Series([t.get("product") for t in act], dtype="object"),
        "Previous dip (L)": pd.Series([num(prev[t["id"]]["dip"]) if t["id"] in prev else None for t in act],
                                      dtype="float"),
        "Previous date": pd.Series([prev[t["id"]]["date"] if t["id"] in prev else "—" for t in act],
                                   dtype="object"),
        "Dip (cm)": pd.Series([todays[t["id"]].get("dip_cm") if t["id"] in todays else None for t in act],
                              dtype="float"),
        "Today's dip (L)": pd.Series([todays[t["id"]].get("dip") if t["id"] in todays else None for t in act],
                                     dtype="float"),
    })
    ver = st.session_state.get("dip_ver", 0)
    ed = st.data_editor(
        df, hide_index=True, width="stretch", key=f"dip_ed_{dstr}_{ver}", num_rows="fixed",
        column_order=["Tank", "Product", "Previous date", "Previous dip (L)", "Dip (cm)", "Today's dip (L)"],
        disabled=["Tank", "Product", "Previous date", "Previous dip (L)"],
        column_config={
            "Previous dip (L)": st.column_config.NumberColumn(format="%.0f"),
            "Dip (cm)": st.column_config.NumberColumn(min_value=0.0, format="%.1f",
                                                      help="Optional — the stick reading, for reference"),
            "Today's dip (L)": st.column_config.NumberColumn(
                min_value=0.0, format="%.0f", help="Volume in litres from the tank's calibration chart")})

    entered = {}
    for _, row in ed.iterrows():
        v = row.get("Today's dip (L)")
        cm = row.get("Dip (cm)")
        entered[row["tank_id"]] = (None if v is None or pd.isna(v) else round2(float(v)),
                                   None if cm is None or pd.isna(cm) else round2(float(cm)))

    # Live tally for this date, using what is typed above (not yet saved).
    trial = [x for x in dips if x.get("date") != dstr] + [
        dict(date=dstr, tank_id=tid, dip=v) for tid, (v, _) in entered.items() if v is not None]
    lo = min([x["date"] for x in trial if x.get("date")] + [dstr])
    sales = db.list_docs("daily_sales", lo, dstr)
    cols = st.columns(2, gap="medium")
    for col, prod in zip(cols, PRODUCTS):
        with col, st.container(border=True):
            ui.section(PROD_NAME[prod], f"{len(calc.active_tanks(tanks, prod))} tank(s)")
            if not calc.active_tanks(tanks, prod):
                st.caption("No active tank for this product.")
                continue
            rec = next((r for r in calc.tank_recon(prod, tanks, trial, loads, sales) if r["date"] == dstr), None)
            if rec is None:
                st.caption("Enter the dip of every tank of this product to see the tally.")
            elif rec["baseline"]:
                st.caption(f"First dip on record — {fmt(rec['closing'])} L becomes the opening stock for the "
                           "next tally.")
            else:
                ui.summary_strip([
                    ("Opening", f"{fmt(rec['opening'])} L"), ("+ Loads", f"{fmt(rec['receipts'])} L"),
                    ("− Closing", f"{fmt(rec['closing'])} L"), ("= Dip sales", f"{fmt(rec['dipSales'])} L"),
                    ("Meter sales + testing", f"{fmt(rec['meter'])} L"),
                    ("Variance", f"{rec['varL']:+,.0f} L", True)])
                pct = "" if rec["varPct"] is None else f" ({rec['varPct']:+.2f} %)"
                st.markdown(f"**{calc.tally_flag(rec['varPct'], rec['varL'])}**{pct} · since {rec['since']}"
                            f" · testing {fmt(rec['testing'], 1)} L")
                if not rec["meter"]:
                    st.caption("No sales entered for this period yet — enter Daily Sales first.")

    can_save = any(v is not None for v, _ in entered.values()) or bool(todays)
    if st.button("💾 Save dips", type="primary", disabled=not can_save, key=f"dip_save_{ver}"):
        tank_by = {t["id"]: t for t in act}
        ops = []
        for tid, (v, cm) in entered.items():
            doc_id = f"{dstr}_{tid}"
            if v is None:
                if tid in todays:
                    ops.append(("delete", "tank_dips", todays[tid]["id"]))
                continue
            t = tank_by[tid]
            ops.append(("set", "tank_dips", doc_id, dict(date=dstr, tank_id=tid, tank=t.get("name"),
                                                        product=t.get("product"), dip=v, dip_cm=cm)))
        db.batch(ops)
        db.audit("tank_dips", f"{dstr} {len(ops)} tank(s)")
        st.session_state["dip_ver"] = ver + 1
        st.toast("Dips saved", icon="✅")
        st.rerun()

    st.divider()
    ui.section("Tally history", "one row per day on which every tank of the product was dipped")
    if not dips:
        ui.empty("No dips saved yet.")
        return
    lo_all = min(x["date"] for x in dips if x.get("date"))
    all_sales = db.list_docs("daily_sales", lo_all, today.isoformat())
    hist = {}
    for prod in PRODUCTS:
        rows = sorted(calc.tank_recon(prod, tanks, dips, loads, all_sales), key=lambda r: r["date"], reverse=True)
        hist[PROD_NAME[prod]] = pd.DataFrame([{
            "Date": r["date"], "Since": r["since"] or "—", "Opening L": r["opening"], "Loads L": r["receipts"],
            "Closing L": r["closing"], "Dip sales L": r["dipSales"], "Meter sales L": r["meter"],
            "Testing L": r["testing"], "Net sales L": r["netSales"], "Variance L": r["varL"],
            "Var %": r["varPct"], "Tally": "Baseline" if r["baseline"] else calc.tally_flag(r["varPct"], r["varL"]),
        } for r in rows])
    num_cfg = {h: st.column_config.NumberColumn(format="%.0f") for h in
               ("Opening L", "Loads L", "Closing L", "Dip sales L", "Meter sales L", "Net sales L")}
    num_cfg.update({"Testing L": st.column_config.NumberColumn(format="%.1f"),
                    "Variance L": st.column_config.NumberColumn(format="%+.0f"),
                    "Var %": st.column_config.NumberColumn(format="%+.2f")})
    for name, hdf in hist.items():
        st.markdown(f"**{name}**")
        if hdf.empty:
            st.caption("No complete dip days yet.")
        else:
            st.dataframe(hdf, hide_index=True, width="stretch", column_config=num_cfg,
                         height=min(420, 38 + 35 * len(hdf)))
    ui.export_buttons("dip_hist", "Dip tally", hist)
    st.caption(f"Dip sales = opening + loads − closing. Meter sales include testing (testing returns to the tank "
               f"only if you pour it back — then record it as a dip). ✅ within ±{calc.TALLY_OK_PCT}% · "
               f"🟡 up to ±{calc.TALLY_WARN_PCT}% · 🔴 beyond. Positive variance = tank stock lower than the meters "
               "explain (possible leak, short delivery or meter error).")


# ------------------------------------------------------------------ loads
def _loads_tab(loads):
    months = util.recent_months(15)
    c1, _ = st.columns([1, 4])
    mk = c1.selectbox("Month", months, format_func=month_label, key="load_month")
    s = calc.load_summary(loads, mk)
    sizes = " · ".join(f"{fmt(k, 0)} KL × {v}" for k, v in s["sizes"].items()) or "—"
    ui.kpis([("Loads this month", str(s["count"]), sizes),
             ("Petrol (MS) received", f"{fmt(s['ms_kl'], 2)} KL", "", "ms"),
             ("Diesel (HSD) received", f"{fmt(s['hsd_kl'], 2)} KL", "", "hsd"),
             ("Purchase value", rupee(s["value"]), "where purchase rates are entered"),
             ("Freight", rupee(s["freight"]), "")])
    st.caption("One row per tanker load. A load can carry both products in its compartments — e.g. a 14 KL "
               "tanker with 10 KL MS + 4 KL HSD. Received quantities feed the dip tally automatically.")
    rows = sorted([l for l in loads if month_key(l.get("date", "")) == mk],
                  key=lambda r: (r.get("date", ""), str(r.get("created_at", ""))), reverse=True)

    def validate(v, _):
        tot = num(v["ms_kl"]) + num(v["hsd_kl"])
        if tot <= 0:
            return "Enter the MS and / or HSD quantity of this load."
        if num(v["tanker_kl"]) > 0 and tot > num(v["tanker_kl"]) + 0.001:
            return f"MS + HSD ({fmt(tot, 2)} KL) is more than the tanker capacity ({fmt(v['tanker_kl'], 0)} KL)."
        return None

    def value(r):
        return round2(num(r.get("ms_kl")) * 1000 * num(r.get("ms_rate")) +
                      num(r.get("hsd_kl")) * 1000 * num(r.get("hsd_rate")))

    ui.crud(
        key="loads", label="tanker load", add_label="➕ Add load", collection="loads", rows=rows,
        defaults={"date": util.today_iso(), "tanker_kl": 12.0}, validate=validate,
        fields=[dict(key="date", label="Date received", type="date", max_date=util.today()),
                dict(key="invoiceNo", label="Invoice no", type="text"),
                dict(key="tanker_kl", label="Tanker capacity (KL)", type="number", step=1.0, format="%.0f",
                     help="e.g. 12, 14 or 20 KL"),
                dict(key="vehicle", label="Tanker / vehicle no", type="text"),
                dict(key="ms_kl", label="Petrol (MS) KL", type="number", step=0.5, format="%.3f"),
                dict(key="hsd_kl", label="Diesel (HSD) KL", type="number", step=0.5, format="%.3f"),
                dict(key="ms_rate", label="MS purchase rate ₹/L (optional)", type="num_opt"),
                dict(key="hsd_rate", label="HSD purchase rate ₹/L (optional)", type="num_opt"),
                dict(key="freight", label="Freight ₹", type="number", step=1.0),
                dict(key="depot", label="Depot / terminal", type="text"),
                dict(key="remarks", label="Remarks (density, temperature, shortage…)", type="text", wide=True)],
        columns=[("Date", lambda r: r.get("date")), ("Invoice", lambda r: r.get("invoiceNo")),
                 ("Tanker KL", lambda r: num(r.get("tanker_kl")), "int"),
                 ("Vehicle", lambda r: r.get("vehicle")),
                 ("MS KL", lambda r: num(r.get("ms_kl")), "d2"), ("HSD KL", lambda r: num(r.get("hsd_kl")), "d2"),
                 ("Value ₹", value, "money"), ("Freight ₹", lambda r: num(r.get("freight")), "money"),
                 ("Depot", lambda r: r.get("depot")), ("Remarks", lambda r: r.get("remarks"))],
        export_title=f"Tanker loads {mk}", empty_msg=f"No loads entered for {month_label(mk)}.")


# ----------------------------------------------------------------- legacy
def _legacy():
    old_stock = db.list_docs("fuel_stock")
    old_purch = db.list_docs("fuel_purchases")
    old_tanker = db.list_docs("tanker")
    if not (old_stock or old_purch or old_tanker):
        return
    with st.expander("Older records (before tank-wise dips and the load log)"):
        st.caption("Kept for reference only. New dips and loads go in the tabs above.")
        for title, rows, cols in (
                ("Old dips", old_stock, ["date", "product", "openingDip", "physicalDip", "remarks"]),
                ("Old fuel purchases", old_purch, ["date", "invoiceNo", "product", "invoiceQty", "rate", "received"]),
                ("Old tanker log", old_tanker, ["date", "depot", "product", "qty", "freight", "vehicle"])):
            if rows:
                st.markdown(f"**{title}**")
                st.dataframe(pd.DataFrame([{c: r.get(c) for c in cols} for r in
                                           sorted(rows, key=lambda r: r.get("date", ""), reverse=True)]),
                             hide_index=True, width="stretch")
