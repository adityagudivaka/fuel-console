"""Business calculations — a faithful port of the original app.js formulas.
Pure Python (no Streamlit) so it can be unit-tested."""
from collections import defaultdict

from .util import month_key, num, round2


# ----------------------------------------------------------- price / margin
class PriceBook:
    """Effective selling price by date (falls back to the product's current price)."""

    def __init__(self, price_log, products):
        self.log = sorted(price_log or [], key=lambda p: p.get("date", ""))
        self.fallback = {p.get("code"): num(p.get("price")) for p in (products or [])}

    def rate(self, d: str, prod: str) -> float:
        best = None
        for p in self.log:
            if p.get("date", "") <= d:
                best = p
            else:
                break
        if best is None:
            return self.fallback.get(prod, 0.0)
        return num(best.get("ms" if prod == "MS" else "hsd"))


class MarginBook:
    """Dealer margin (₹/L) effective by date. Before the first entry → earliest entry."""

    def __init__(self, margin_log):
        self.log = sorted(margin_log or [], key=lambda p: p.get("date", ""))

    def margin(self, d: str, prod: str) -> float:
        if not self.log:
            return 0.0
        best = self.log[0]
        for p in self.log:
            if p.get("date", "") <= d:
                best = p
            else:
                break
        return num(best.get("ms" if prod == "MS" else "hsd"))


# -------------------------------------------------------------------- sales
def calc_sale(r: dict, pb: PriceBook) -> dict:
    has = r.get("close") not in (None, "") and r.get("open") not in (None, "")
    diff = round2(num(r.get("close")) - num(r.get("open"))) if has else 0.0
    rate = pb.rate(r.get("date", ""), r.get("prod"))
    amount = round2(diff * rate)
    test_amt = round2(num(r.get("test")) * rate)
    digital = round2(num(r.get("bpe")) + num(r.get("ppe")) + num(r.get("ptm")) + num(r.get("ong")))
    net_l = round2(diff - num(r.get("test")))
    net_amt = round2(amount - test_amt)
    oil = round2(num(r.get("oil")))  # engine oils sold in the same settlement (cash comes in too)
    rcv = round2(num(r.get("rcv")))  # customer repayments collected in cash during the shift
    cash = round2(amount - (test_amt + digital + num(r.get("cr")) + num(r.get("exp"))) + oil + rcv)
    return dict(diff=diff, rate=rate, amount=amount, testAmt=test_amt, digital=digital,
                netL=net_l, netAmt=net_amt, oil=oil, rcv=rcv, cash=cash)


def agg_sales(rows, pb: PriceBook) -> dict:
    ms = hsd = ms_rs = hsd_rs = net = digital = cr = cash = gross = test_rs = exp = oil = rcv = 0.0
    for r in rows:
        c = calc_sale(r, pb)
        if r.get("prod") == "MS":
            ms += c["netL"]; ms_rs += c["netAmt"]
        else:
            hsd += c["netL"]; hsd_rs += c["netAmt"]
        net += c["netAmt"]; gross += c["amount"]; test_rs += c["testAmt"]; oil += c["oil"]; rcv += c["rcv"]
        digital += c["digital"]; cr += num(r.get("cr")); cash += c["cash"]; exp += num(r.get("exp"))
    return dict(ms=round2(ms), hsd=round2(hsd), msRs=round2(ms_rs), hsdRs=round2(hsd_rs),
                net=round2(net), gross=round2(gross), testRs=round2(test_rs),
                digital=round2(digital), cr=round2(cr), cash=round2(cash), exp=round2(exp),
                oil=round2(oil), rcv=round2(rcv))


def fuel_margin(rows, pb: PriceBook, mb: MarginBook) -> dict:
    """Dealer margin earned = Σ net litres × margin effective on that day."""
    ms = hsd = 0.0
    for r in rows:
        nl = calc_sale(r, pb)["netL"]
        if r.get("prod") == "MS":
            ms += nl * mb.margin(r.get("date", ""), "MS")
        else:
            hsd += nl * mb.margin(r.get("date", ""), "HSD")
    return dict(ms=round2(ms), hsd=round2(hsd))


def by_nozzle(rows, pb: PriceBook, nozzles):
    """Nozzle-wise totals. Includes nozzles with zero sales; orphan pumps appended."""
    acc = defaultdict(lambda: dict(litres=0.0, amount=0.0, days=set(), prod=None))
    for r in rows:
        k = str(r.get("pump", "")).strip()
        c = calc_sale(r, pb)
        a = acc[k]
        a["litres"] += c["netL"]; a["amount"] += c["netAmt"]
        a["days"].add(r.get("date")); a["prod"] = r.get("prod")
    out, seen = [], set()
    for n in nozzles:
        k = f"{n.get('dispenser', '')} {n.get('nozzle', '')}".strip()
        a = acc.get(k)
        seen.add(k)
        out.append(dict(pump=k, dispenser=n.get("dispenser", ""), nozzle=n.get("nozzle", ""),
                        prod=n.get("product"), litres=round2(a["litres"]) if a else 0.0,
                        amount=round2(a["amount"]) if a else 0.0, days=len(a["days"]) if a else 0))
    for k, a in acc.items():
        if k not in seen:
            out.append(dict(pump=k, dispenser=k.split(" ")[0], nozzle=" ".join(k.split(" ")[1:]),
                            prod=a["prod"], litres=round2(a["litres"]), amount=round2(a["amount"]),
                            days=len(a["days"])))
    return out


def by_settlement(rows, pb: PriceBook):
    """Group nozzle lines into pump-boy settlements (date + boy + settlement_id)."""
    groups = defaultdict(list)
    for r in rows:
        groups[r.get("settlement_id") or r["id"]].append(r)
    out = []
    for sid, lines in groups.items():
        a = agg_sales(lines, pb)
        out.append(dict(
            settlement_id=sid, date=lines[0].get("date"), boy=lines[0].get("boy"),
            staff_id=lines[0].get("staff_id"),
            nozzles=", ".join(sorted({str(x.get("pump")) for x in lines})),
            ms=a["ms"], hsd=a["hsd"], net=a["net"], digital=a["digital"], cr=a["cr"],
            exp=a["exp"], oil=a["oil"], rcv=a["rcv"], cash=a["cash"], lines=len(lines),
            linked=bool(lines[0].get("settlement_id"))))
    return sorted(out, key=lambda x: (x["date"], x["boy"] or ""), reverse=True)


# --------------------------------------------------------------------- oils
def oil_price(oils, name):
    o = next((x for x in oils if x.get("name") == name), None)
    return num(o.get("price")) if o else 0.0


def oil_value(row, oils):
    v = num(row.get("value"))
    return v if v > 0 else round2(num(row.get("qty")) * oil_price(oils, row.get("name")))


def oil_cost(oils, name):
    o = next((x for x in oils if x.get("name") == name), None)
    return num(o.get("cost")) if o else 0.0


def oil_margin(oil_sales, oils):
    """Margin on oils sold = sales value − qty × cost price.
    Returns (margin, unknown_names) — products without a cost price are excluded (margin unknown)."""
    margin, unknown = 0.0, set()
    for s in oil_sales:
        cost = oil_cost(oils, s.get("name"))
        if cost <= 0:
            unknown.add(s.get("name"))
            continue
        margin += oil_value(s, oils) - num(s.get("qty")) * cost
    return round2(margin), sorted(n for n in unknown if n)


def oil_rollup(oils, oil_sales, oil_purchases):
    out = []
    for o in oils:
        pur = sum(num(x.get("qty")) for x in oil_purchases if x.get("name") == o.get("name"))
        sold = sum(num(x.get("qty")) for x in oil_sales if x.get("name") == o.get("name"))
        closing = num(o.get("qty")) + pur - sold
        out.append({**o, "pur": pur, "sold": sold, "closing": closing,
                    "stockVal": round2(closing * num(o.get("price"))),
                    "salesVal": round2(sold * num(o.get("price")))})
    return out


# ------------------------------------------------------------------- credit
def credit_summary(customers, credit):
    by = defaultdict(list)
    for x in credit:
        by[x.get("customer")].append(x)
    out = []
    for c in customers:
        rows = by.get(c.get("name"), [])
        given = sum(num(x.get("given")) for x in rows)
        paid = sum(num(x.get("paid")) for x in rows)
        outstanding = round2(num(c.get("opening")) + given - paid)
        limit = num(c.get("limit"))
        last = max((x.get("date", "") for x in rows), default="")
        out.append(dict(name=c.get("name"), opening=num(c.get("opening")), given=round2(given),
                        paid=round2(paid), out=outstanding, limit=limit,
                        over=limit > 0 and outstanding > limit, last=last))
    return out


# ------------------------------------------------------------------ payroll
def payroll(staff, attendance, advances, cfg, mk):
    """Payroll for month `mk` with a running advance ledger per staff (carried across months).

    attendance: docs {staff_id, month, marks{'1':'P'..}, ot, recovery, adv_deduct?, net_override?}
    advances:   docs {staff_id, date, amount, kind: advance|repayment} — pass ALL months so the
                opening balance is right.
    Each month the outstanding advance is deducted from pay (capped at what is payable) unless the
    admin set `adv_deduct` on that month's attendance doc; whatever is left carries forward.
    `net_override` lets the admin fix the final net payable by hand.
    """
    std = num(cfg.get("standardDays")) or 30
    att_by = defaultdict(dict)
    for a in attendance:
        att_by[a.get("staff_id")][a.get("month")] = a
    adv_by = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
    for a in advances:
        k = month_key(a.get("date")) if a.get("date") else ""
        if k:
            adv_by[a.get("staff_id")][k][1 if a.get("kind") == "repayment" else 0] += num(a.get("amount"))

    def month_pay(s, rec):
        marks = list((rec.get("marks") or {}).values())
        half = marks.count("H")
        pay_days = marks.count("P") + 0.5 * half
        day_rate = num(s.get("salary")) / std
        earned = round2(day_rate * pay_days)
        ot_pay = round2(num(rec.get("ot")) * num(cfg.get("otRate")))
        return dict(marks=marks, half=half, payDays=pay_days, dayRate=day_rate,
                    otPay=ot_pay, gross=round2(earned + ot_pay))

    out = []
    for s in staff:
        if s.get("status") == "Left":
            continue
        sid = s["id"]
        months = sorted({k for k in adv_by[sid] if k <= mk}
                        | {k for k in att_by[sid] if k and k < mk} | {mk})
        bal = 0.0
        for k in months:  # chronological; the last one is mk
            rec = att_by[sid].get(k, {})
            p = month_pay(s, rec)
            given, repaid = (round2(x) for x in adv_by[sid].get(k, (0.0, 0.0)))
            opening = round2(bal)
            available = round2(max(0.0, opening + given - repaid))
            recovery = num(rec.get("recovery"))
            if rec.get("adv_deduct") not in (None, ""):
                deduct = round2(max(0.0, num(rec.get("adv_deduct"))))
            else:
                deduct = round2(max(0.0, min(available, p["gross"] - recovery)))
            bal = round2(opening + given - repaid - deduct)
        auto_net = round2(p["gross"] - deduct - recovery)
        override = rec.get("net_override")
        overridden = override not in (None, "")
        out.append(dict(id=sid, name=s.get("name"), salary=num(s.get("salary")),
                        dayRate=round2(p["dayRate"]), payDays=p["payDays"], half=p["half"],
                        leave=p["marks"].count("L"), ot=num(rec.get("ot")), otPay=p["otPay"],
                        gross=p["gross"], opening=opening, given=given, repaid=repaid, adv=deduct,
                        closing=bal, recovery=recovery, autoNet=auto_net,
                        net=round2(num(override)) if overridden else auto_net, overridden=overridden))
    return out


def advance_balance(advances, staff_id):
    """Advances given − repaid by the staff member (before salary deductions)."""
    bal = 0.0
    for a in advances:
        if a.get("staff_id") == staff_id:
            bal += -num(a.get("amount")) if a.get("kind") == "repayment" else num(a.get("amount"))
    return round2(bal)


# -------------------------------------------------------------- fuel stock
def stock_recon(prod, stock_rows, purchases, sales_rows, pb):
    rows = sorted([r for r in stock_rows if r.get("product") == prod], key=lambda r: r.get("date", ""))
    prev_phys = None
    out = []
    for r in rows:
        od = r.get("openingDip")
        opening = num(od) if od not in (None, "") else (prev_phys if prev_phys is not None else 0.0)
        receipts = round2(sum(num(p.get("received")) for p in purchases
                              if p.get("date") == r.get("date") and p.get("product") == prod))
        day_sales = [x for x in sales_rows if x.get("date") == r.get("date") and x.get("prod") == prod]
        sales = agg_sales(day_sales, pb)["ms" if prod == "MS" else "hsd"]
        book = round2(opening + receipts - sales)
        pd_ = r.get("physicalDip")
        phys = None if pd_ in (None, "") else num(pd_)
        var_l = None if phys is None else round2(phys - book)
        var_pct = None if (var_l is None or book == 0) else round2(var_l / book * 100)
        prev_phys = phys if phys is not None else book
        out.append({**r, "opening": round2(opening), "receipts": receipts, "sales": sales,
                    "book": book, "phys": phys, "varL": var_l, "varPct": var_pct})
    return out


# ---------------------------------------------------------------- cash/bank
def cash_bank_rows(cash_rows, sales_rows, pb, oil_sales, oils, credit, expenses, opening_cash):
    rows = sorted(cash_rows, key=lambda r: r.get("date", ""))
    hand = num(opening_cash)
    out = []
    for r in rows:
        d = r.get("date")
        day_sales = agg_sales([s for s in sales_rows if s.get("date") == d], pb)
        fuel = day_sales["net"]
        oil = round2(sum(oil_value(x, oils) for x in oil_sales if x.get("date") == d))
        total = round2(fuel + oil)
        credit_given = round2(sum(num(x.get("given")) for x in credit if x.get("date") == d))
        digital = round2(sum(num(r.get(k)) for k in ("bpe", "ppe", "gpay", "ptm", "ong", "card")))
        sett_exp = day_sales["exp"]  # paid out of the pump boys' cash before hand-over
        # cash received also contains credit repayments collected by the pump boys — not sales
        accounted = round2(num(r.get("cashRecd")) + digital + credit_given + sett_exp + num(r.get("adj"))
                           - day_sales["rcv"])
        variance = round2(accounted - total)
        cash_exp = round2(sum(num(e.get("amount")) for e in expenses
                              if e.get("date") == d and e.get("mode") == "Cash"))
        hand = round2(hand + num(r.get("cashRecd")) - cash_exp - num(r.get("deposited")))
        out.append({**r, "fuel": fuel, "oil": oil, "totalSales": total, "creditGiven": credit_given,
                    "digital": digital, "settExp": sett_exp, "accounted": accounted, "variance": variance,
                    "cashExp": cash_exp, "hand": hand})
    return out


def cash_in_hand(cash_rows, expenses, opening_cash):
    hand = num(opening_cash)
    for r in sorted(cash_rows, key=lambda r: r.get("date", "")):
        cash_exp = sum(num(e.get("amount")) for e in expenses
                       if e.get("date") == r.get("date") and e.get("mode") == "Cash")
        hand += num(r.get("cashRecd")) - cash_exp - num(r.get("deposited"))
    return round2(hand)


# --------------------------------------------------------------- compliance
def compliance_rows(items, today_date):
    from .util import parse_date
    out = []
    for c in items:
        days_left, status = None, ""
        exp = parse_date(c.get("expiry"))
        if exp:
            days_left = (exp - today_date).days
            status = "EXPIRED" if days_left < 0 else "DUE SOON" if days_left < 30 else "OK"
        out.append({**c, "daysLeft": days_left, "status": status})
    return out
