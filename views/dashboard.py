"""Dashboard — KPIs, nozzle-wise sales, 3-month comparison, P&L, alerts."""
import pandas as pd
import streamlit as st

from core import calc, charts, data, db, ui, util
from core.util import fmt, month_key, month_label, num, round2, rupee


def render():
    m = data.master()
    ui.header("Dashboard", "Live snapshot, nozzle-wise sales, P&L and month comparison",
              m["station"].get("name", ""))
    today = util.today()
    today_s = today.isoformat()
    pb = calc.PriceBook(m["price_log"], m["products"])
    mb = calc.MarginBook(m["margin_log"])

    first_mk = util.shift_month(month_key(today_s), -14)
    sales = db.list_docs("daily_sales", util.month_bounds(first_mk)[0], today_s)
    months = sorted({month_key(r.get("date")) for r in sales if r.get("date")}) or [month_key(today_s)]
    complete = [mk for mk in months if util.month_bounds(mk)[1] < today_s]

    top = st.columns([1.2, 3])
    mk = top[0].selectbox("Reporting month", months[::-1], index=0, key="dash_month",
                          format_func=lambda x: month_label(x) + ("" if x in complete else " (MTD)"))
    start, end = util.month_bounds(mk)
    rows = [r for r in sales if month_key(r.get("date")) == mk]
    agg = calc.agg_sales(rows, pb)

    oil_sales = db.list_docs("oil_sales", start, end)
    oil_purch = db.list_docs("oil_purchases", start, end)
    expenses = db.list_docs("expenses", start, end)
    tanker = db.list_docs("tanker", start, end)
    oil_sales_m = round2(sum(calc.oil_value(x, m["oils"]) for x in oil_sales))
    oil_pur_m = round2(sum(calc.oil_value(x, m["oils"]) for x in oil_purch))
    fm = calc.fuel_margin(rows, pb, mb)
    oil_margin = round2(oil_sales_m - oil_pur_m)
    gross_margin = round2(fm["ms"] + fm["hsd"] + oil_margin)
    attendance = [a for a in db.list_docs("attendance") if a.get("month") == mk]
    advances = db.list_docs("advances", start, end)
    salaries = round2(sum(p["gross"] for p in calc.payroll(m["staff"], attendance, advances, m["payroll"], mk)))
    other_exp = round2(sum(num(e.get("amount")) for e in expenses))
    freight = round2(sum(num(t.get("freight")) for t in tanker))
    total_costs = round2(salaries + other_exp + freight)
    net_profit = round2(gross_margin - total_costs)

    credit = db.list_docs("credit")
    csum = calc.credit_summary(m["customers"], credit)
    outstanding = round2(sum(c["out"] for c in csum))
    cash_rows = db.list_docs("cash_bank")
    hand = calc.cash_in_hand(cash_rows, db.list_docs("expenses"), m["settings"].get("openingCash", 0))
    oil_roll = calc.oil_rollup(m["oils"], db.list_docs("oil_sales"), db.list_docs("oil_purchases"))

    ui.kpis([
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
    ])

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
        total_l = sum(i["litres"] for i in items) or 0
        total_a = sum(i["amount"] for i in items) or 0
        if not nz_rows:
            ui.empty("No sales recorded for this selection yet.")
        else:
            key, unit = ("litres", " L") if metric == "Litres" else ("amount", "")
            st.plotly_chart(charts.hbar_nozzles(items, key, unit), use_container_width=True)
            active = [i for i in items if i["litres"] > 0]
            if active:
                best = max(active, key=lambda i: i["litres"])
                worst = min(active, key=lambda i: i["litres"])
                ui.kpis([("Top nozzle", best["pump"], f"{fmt(best['litres'])} L · {rupee(best['amount'])}", "good"),
                         ("Lowest active nozzle", worst["pump"], f"{fmt(worst['litres'])} L", "warn"),
                         ("Idle nozzles", str(sum(1 for i in items if i["litres"] == 0)), "no sales in period")])
            df = pd.DataFrame([{
                "Nozzle": i["pump"], "Fuel": i["prod"], "Litres": i["litres"], "Sales ₹": i["amount"],
                "Share of litres %": round(i["litres"] / total_l * 100, 1) if total_l else 0.0,
                "Active days": i["days"],
                "Avg L / active day": round(i["litres"] / i["days"], 1) if i["days"] else 0.0} for i in items])
            st.dataframe(df, hide_index=True, use_container_width=True, column_config={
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
                         hide_index=True, use_container_width=True)

    # ------------------------------------------------ comparison + trend
    with t_cmp:
        last3 = (complete or months)[-3:]
        c3 = [calc.agg_sales([r for r in sales if month_key(r.get("date")) == x], pb) for x in last3]
        st.markdown(f"**Comparative sales — last {len(last3)} month{'s' if len(last3) != 1 else ''}**")
        if not sales:
            ui.empty("No sales entered yet. Save a settlement in Daily Sales and this chart fills in.")
        else:
            st.plotly_chart(charts.grouped_bars([month_label(x) for x in last3], [
                dict(name="Petrol ₹", color=charts.C_MS, data=[x["msRs"] for x in c3]),
                dict(name="Diesel ₹", color=charts.C_HSD, data=[x["hsdRs"] for x in c3]),
                dict(name="Total fuel ₹", color=charts.C_OIL, data=[x["net"] for x in c3])]),
                use_container_width=True)
            if len(c3) >= 2 and c3[-2]["net"]:
                dlt = round2((c3[-1]["net"] - c3[-2]["net"]) / c3[-2]["net"] * 100)
                ui.kpis([("Latest month fuel sales", rupee(c3[-1]["net"]), month_label(last3[-1])),
                         ("Month-on-month", f"{'▲' if dlt >= 0 else '▼'} {fmt(abs(dlt), 1)}%", "vs previous month",
                          "good" if dlt >= 0 else "bad"),
                         ("Total litres (shown months)", f"{fmt(sum(x['ms'] + x['hsd'] for x in c3))} L", "")])
            if len(months) > 1:
                st.markdown("**Fuel sales trend — all months**")
                allagg = [calc.agg_sales([r for r in sales if month_key(r.get("date")) == x], pb) for x in months]
                st.plotly_chart(charts.lines([month_label(x) for x in months], [
                    dict(name="Petrol ₹", color=charts.C_MS, data=[x["msRs"] for x in allagg]),
                    dict(name="Diesel ₹", color=charts.C_HSD, data=[x["hsdRs"] for x in allagg])]),
                    use_container_width=True)

    # --------------------------------------------------------- P&L + mix
    with t_pl:
        l, r = st.columns([1.6, 1])
        with l:
            st.markdown(f"**Monthly P&L — {month_label(mk)}**")
            pl = [("Petrol — sales", agg["msRs"]), ("Diesel — sales", agg["hsdRs"]),
                  ("Engine oil — sales", oil_sales_m), ("TOTAL SALES", round2(agg["net"] + oil_sales_m)),
                  ("Petrol margin (dealer)", fm["ms"]), ("Diesel margin (dealer)", fm["hsd"]),
                  ("Oil margin", oil_margin), ("GROSS MARGIN", gross_margin),
                  ("Salaries (payroll)", salaries), ("Other expenses", other_exp),
                  ("Freight (tanker)", freight), ("TOTAL COSTS", total_costs), ("NET PROFIT", net_profit)]
            st.dataframe(pd.DataFrame(pl, columns=["Line", "Amount ₹"]), hide_index=True,
                         use_container_width=True, height=38 + 35 * len(pl),
                         column_config={"Amount ₹": st.column_config.NumberColumn(format="%.0f")})
            st.caption("Dealer margin = net litres × the ₹/L margin effective on each sale date "
                       "(set in Fuel Prices & Margins).")
        with r:
            st.markdown("**Product mix (litres)**")
            tot = agg["ms"] + agg["hsd"]
            if tot > 0:
                st.plotly_chart(charts.donut(["Petrol", "Diesel"], [agg["ms"], agg["hsd"]],
                                             [charts.C_MS, charts.C_HSD], f"{fmt(tot)} L"),
                                use_container_width=True)
            else:
                ui.empty("No litres yet.")
            ui.kpis([("Digital collections", rupee(agg["digital"]), ""), ("Credit given", rupee(agg["cr"]), "")])

    # ------------------------------------------------------------ alerts
    with t_alert:
        a, b = st.columns(2)
        with a:
            st.markdown("**Top outstanding customers**")
            deb = sorted([c for c in csum if c["out"] > 0], key=lambda c: -c["out"])[:8]
            if deb:
                st.dataframe(pd.DataFrame([{"Customer": c["name"], "Outstanding ₹": c["out"],
                                            "Status": "🔴 OVER LIMIT" if c["over"] else "🟢 OK"} for c in deb]),
                             hide_index=True, use_container_width=True)
            else:
                ui.empty("No outstanding credit.")
        with b:
            st.markdown("**Compliance alerts**")
            comp = sorted([c for c in calc.compliance_rows(m["compliance"], today) if c.get("expiry")],
                          key=lambda c: c["daysLeft"] if c["daysLeft"] is not None else 10 ** 9)
            if comp:
                st.dataframe(pd.DataFrame([{"Licence": c["item"], "Expiry": c["expiry"],
                                            "Status": ui.status_text(c["status"])} for c in comp]),
                             hide_index=True, use_container_width=True)
            else:
                ui.empty("Add expiry dates in Compliance to see alerts.")
