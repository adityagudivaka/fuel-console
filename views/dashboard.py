"""Dashboard — KPIs, nozzle-wise sales, 3-month comparison, P&L, alerts, monthly report export."""
import pandas as pd
import streamlit as st

from core import calc, charts, config, data, db, ui, util
from core.util import fmt, month_key, month_label, num, round2, rupee

N_MONTHS = 15


def render():
    m = data.master()
    ui.header("Dashboard", "Live snapshot, nozzle-wise sales, P&L and month comparison",
              m["station"].get("name", ""))
    today = util.today()
    today_s = today.isoformat()
    this_mk = month_key(today_s)
    pb = calc.PriceBook(m["price_log"], m["products"])
    mb = calc.MarginBook(m["margin_log"])

    # Every calendar month is offered (not only months that already have sales).
    months = util.recent_months(N_MONTHS)            # newest first
    first_mk = months[-1]
    sales = db.list_docs("daily_sales", util.month_bounds(first_mk)[0], today_s)

    top = st.columns([1.2, 3])
    mk = top[0].selectbox("Reporting month", months, index=0, key="dash_month",
                          format_func=lambda x: month_label(x) + (" (MTD)" if x == this_mk else ""))
    start, end = util.month_bounds(mk)
    rows = [r for r in sales if month_key(r.get("date")) == mk]
    agg = calc.agg_sales(rows, pb)

    oil_sales = db.list_docs("oil_sales", start, end)
    expenses = db.list_docs("expenses", start, end)
    loads = db.list_docs("loads", start, end) + db.list_docs("tanker", start, end)
    oil_sales_m = round2(sum(calc.oil_value(x, m["oils"]) for x in oil_sales))
    fm = calc.fuel_margin(rows, pb, mb)
    oil_margin, oil_no_cost = calc.oil_margin(oil_sales, m["oils"])
    gross_margin = round2(fm["ms"] + fm["hsd"] + fm["t2"] + oil_margin)
    salaries = round2(sum(p["gross"] for p in calc.payroll(
        m["staff"], db.list_docs("attendance"), db.list_docs("advances"), m["payroll"], mk)))
    # Salary advances are part of gross salary already — don't count them twice as expenses.
    other_exp = round2(sum(num(e.get("amount")) for e in expenses
                           if e.get("category") != config.ADVANCE_CATEGORY))
    freight = round2(sum(num(t.get("freight")) for t in loads))
    total_costs = round2(salaries + other_exp + freight)
    net_profit = round2(gross_margin - total_costs)

    credit = db.list_docs("credit")
    csum = calc.credit_summary(m["customers"], credit)
    outstanding = round2(sum(c["out"] for c in csum))
    cash_rows = db.list_docs("cash_bank")
    hand = calc.cash_in_hand(cash_rows, db.list_docs("expenses"), m["settings"].get("openingCash", 0))
    oil_roll = calc.oil_rollup(m["oils"], db.list_docs("oil_sales"), db.list_docs("oil_purchases"))

    kpi_rows = [
        ("Total fuel sales", rupee(agg["net"]), f"{month_label(mk)}"),
        ("Petrol (MS)", f"{fmt(agg['ms'])} L", rupee(agg["msRs"]), "ms"),
        ("Diesel (HSD)", f"{fmt(agg['hsd'])} L", rupee(agg["hsdRs"]), "hsd"),
        ("Net profit (month)", rupee(net_profit), "after payroll, expenses, freight",
         "good" if net_profit >= 0 else "bad"),
        ("Cash in hand", rupee(hand), "current position"),
        ("Credit outstanding", rupee(outstanding), f"{sum(1 for c in csum if c['over'])} over limit",
         "warn" if outstanding > 0 else ""),
        ("Oil stock value", rupee(sum(o["stockVal"] for o in oil_roll)), "at selling price"),
        ("Staff on roll", str(sum(1 for s in m["staff"] if s.get("status") == "Active")), "active employees"),
    ]
    ui.kpis(kpi_rows)

    pl = [("Petrol — sales", agg["msRs"]), ("Diesel — sales", agg["hsdRs"]),
          ("2T oil — sales", agg["t2Rs"]), ("Engine oil — sales", oil_sales_m),
          ("TOTAL SALES", round2(agg["net"] + agg["t2Rs"] + oil_sales_m)),
          ("Petrol margin (dealer)", fm["ms"]), ("Diesel margin (dealer)", fm["hsd"]),
          ("2T margin", fm["t2"]), ("Oil margin", oil_margin), ("GROSS MARGIN", gross_margin),
          ("Salaries (payroll)", salaries), ("Other expenses", other_exp),
          ("Freight (tanker loads)", freight), ("TOTAL COSTS", total_costs), ("NET PROFIT", net_profit)]
    pl_df = pd.DataFrame(pl, columns=["Line", "Amount ₹"])
    items_month = calc.by_nozzle(rows, pb, m["nozzles"])
    deb_all = sorted([c for c in csum if c["out"] > 0], key=lambda c: -c["out"])
    comp = sorted([c for c in calc.compliance_rows(m["compliance"], today) if c.get("expiry")],
                  key=lambda c: c["daysLeft"] if c["daysLeft"] is not None else 10 ** 9)

    with top[1]:
        st.write("")
        ui.export_buttons("dash_exp", f"Monthly report {mk}", {
            "Summary": pd.DataFrame([{"Metric": k[0], "Value": k[1], "Note": k[2]} for k in kpi_rows]),
            "P&L": pl_df,
            "Nozzle-wise": _nozzle_df(items_month),
            "Settlements": pd.DataFrame([{
                "Date": s["date"], "Pump boy": s["boy"], "Nozzles": s["nozzles"], "MS L": s["ms"],
                "HSD L": s["hsd"], "Net ₹": s["net"], "Digital ₹": s["digital"], "Credit ₹": s["cr"],
                "Expenses ₹": s["exp"], "Oils ₹": s["oil"], "Cash ₹": s["cash"]}
                for s in calc.by_settlement(rows, pb)]),
            "Debtors": pd.DataFrame([{"Customer": c["name"], "Outstanding ₹": c["out"], "Limit ₹": c["limit"],
                                      "Over limit": "Yes" if c["over"] else ""} for c in deb_all]),
        }, subtitle=f"{m['station'].get('name', '')} · {month_label(mk)}")

    t_noz, t_cmp, t_pl, t_alert = st.tabs(
        ["⛽ Nozzle-wise sales", "📈 Comparison & trend", "🧮 P&L and mix", "🚨 Alerts"])

    # ------------------------------------------------------ nozzle-wise
    with t_noz:
        c1, c2, c3 = st.columns([1.2, 1.2, 1.6])
        scope = c1.radio("Period", ["Whole month", "Single day"], horizontal=True, key="noz_scope")
        metric = c2.radio("Show", ["Litres", "Sales ₹"], horizontal=True, key="noz_metric")
        nz_rows = rows
        if scope == "Single day":
            days = sorted({r["date"] for r in rows}, reverse=True)
            if days:
                day = c3.selectbox("Day", days, key="noz_day")
                nz_rows = [r for r in rows if r["date"] == day]
            else:
                nz_rows = []
        items = calc.by_nozzle(nz_rows, pb, m["nozzles"])
        if not nz_rows:
            ui.empty("No sales recorded for this selection yet.")
        else:
            key, unit = ("litres", " L") if metric == "Litres" else ("amount", "")
            st.plotly_chart(charts.hbar_nozzles(items, key, unit), width="stretch")
            active = [i for i in items if i["litres"] > 0]
            if active:
                best = max(active, key=lambda i: i["litres"])
                worst = min(active, key=lambda i: i["litres"])
                ui.kpis([("Top nozzle", best["pump"], f"{fmt(best['litres'])} L · {rupee(best['amount'])}", "good"),
                         ("Lowest active nozzle", worst["pump"], f"{fmt(worst['litres'])} L", "warn"),
                         ("Idle nozzles", str(sum(1 for i in items if i["litres"] == 0)), "no sales in period")])
            st.dataframe(_nozzle_df(items), hide_index=True, width="stretch", column_config={
                "Litres": st.column_config.NumberColumn(format="%.1f"),
                "Sales ₹": st.column_config.NumberColumn(format="%.0f"),
                "Share of litres %": st.column_config.ProgressColumn(format="%.1f%%", min_value=0, max_value=100)})
            by_d = {}
            for i in items:
                d = by_d.setdefault(i["dispenser"], dict(litres=0.0, amount=0.0))
                d["litres"] += i["litres"]; d["amount"] += i["amount"]
            st.markdown("**Dispenser summary**")
            st.dataframe(pd.DataFrame([{"Dispenser": k, "Litres": round(v["litres"], 1),
                                        "Sales ₹": round(v["amount"])} for k, v in by_d.items()]),
                         hide_index=True, width="stretch")

    # ------------------------------------------------ comparison + trend
    with t_cmp:
        last3 = [util.shift_month(mk, -i) for i in (2, 1, 0)]
        c3 = [calc.agg_sales([r for r in sales if month_key(r.get("date")) == x], pb) for x in last3]
        st.markdown(f"**Comparative sales — {month_label(last3[0])} to {month_label(last3[-1])}**")
        if not sales:
            ui.empty("No sales entered yet. Save a settlement in Daily Sales and this chart fills in.")
        else:
            st.plotly_chart(charts.grouped_bars([month_label(x) for x in last3], [
                dict(name="Petrol ₹", color=charts.C_MS, data=[x["msRs"] for x in c3]),
                dict(name="Diesel ₹", color=charts.C_HSD, data=[x["hsdRs"] for x in c3]),
                dict(name="Total fuel ₹", color=charts.C_OIL, data=[x["net"] for x in c3])]),
                width="stretch")
            if c3[-2]["net"]:
                dlt = round2((c3[-1]["net"] - c3[-2]["net"]) / c3[-2]["net"] * 100)
                note = "vs previous month" + (" (month to date)" if mk == this_mk else "")
                ui.kpis([("Selected month fuel sales", rupee(c3[-1]["net"]), month_label(last3[-1])),
                         ("Month-on-month", f"{'▲' if dlt >= 0 else '▼'} {fmt(abs(dlt), 1)}%", note,
                          "good" if dlt >= 0 else "bad"),
                         ("Total litres (shown months)", f"{fmt(sum(x['ms'] + x['hsd'] for x in c3))} L", "")])
            with_data = sorted({month_key(r.get("date")) for r in sales if r.get("date")})
            if len(with_data) > 1:
                trend = [x for x in months[::-1] if x >= with_data[0]]
                st.markdown("**Fuel sales trend**")
                allagg = [calc.agg_sales([r for r in sales if month_key(r.get("date")) == x], pb) for x in trend]
                st.plotly_chart(charts.lines([month_label(x) for x in trend], [
                    dict(name="Petrol ₹", color=charts.C_MS, data=[x["msRs"] for x in allagg]),
                    dict(name="Diesel ₹", color=charts.C_HSD, data=[x["hsdRs"] for x in allagg])]),
                    width="stretch")

    # --------------------------------------------------------- P&L + mix
    with t_pl:
        l, r = st.columns([1.6, 1])
        with l:
            st.markdown(f"**Monthly P&L — {month_label(mk)}**")
            st.dataframe(pl_df, hide_index=True, width="stretch", height=38 + 35 * len(pl),
                         column_config={"Amount ₹": st.column_config.NumberColumn(format="%.0f")})
            st.caption("Dealer margin = net litres × the ₹/L margin effective on each sale date "
                       "(set in Fuel Prices & Margins). Oil margin = oil sales − quantity × cost price.")
            if oil_no_cost:
                st.warning("No cost price set for: " + ", ".join(oil_no_cost) +
                           " — their margin is left out. Add cost prices in Engine Oils → Inventory.")
        with r:
            st.markdown("**Product mix (litres)**")
            tot = agg["ms"] + agg["hsd"]
            if tot > 0:
                st.plotly_chart(charts.donut(["Petrol", "Diesel"], [agg["ms"], agg["hsd"]],
                                             [charts.C_MS, charts.C_HSD], f"{fmt(tot)} L"),
                                width="stretch")
            else:
                ui.empty("No litres yet.")
            ui.kpis([("Digital collections", rupee(agg["digital"]), ""), ("Credit given", rupee(agg["cr"]), "")])

    # ------------------------------------------------------------ alerts
    with t_alert:
        a, b = st.columns(2)
        with a:
            st.markdown("**Top outstanding customers**")
            deb = deb_all[:8]
            if deb:
                st.dataframe(pd.DataFrame([{"Customer": c["name"], "Outstanding ₹": c["out"],
                                            "Status": "🔴 OVER LIMIT" if c["over"] else "🟢 OK"} for c in deb]),
                             hide_index=True, width="stretch")
            else:
                ui.empty("No outstanding credit.")
        with b:
            st.markdown("**Compliance alerts**")
            if comp:
                st.dataframe(pd.DataFrame([{"Licence": c["item"], "Expiry": c["expiry"],
                                            "Status": ui.status_text(c["status"])} for c in comp]),
                             hide_index=True, width="stretch")
            else:
                ui.empty("Add expiry dates in Compliance to see alerts.")


def _nozzle_df(items):
    total_l = sum(i["litres"] for i in items) or 0
    return pd.DataFrame([{
        "Nozzle": i["pump"], "Fuel": i["prod"], "Litres": i["litres"], "Sales ₹": i["amount"],
        "Share of litres %": round(i["litres"] / total_l * 100, 1) if total_l else 0.0,
        "Active days": i["days"],
        "Avg L / active day": round(i["litres"] / i["days"], 1) if i["days"] else 0.0} for i in items])
