"""Run with:  python -m pytest -q   (or  python tests/test_calc.py)
Pure-Python tests of the business formulas — no Firebase or Streamlit needed."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import calc, util  # noqa: E402

PRODUCTS = [{"code": "MS", "price": 100.0}, {"code": "HSD", "price": 90.0}]


def test_indian_format():
    assert util.fmt(1234567.5, 2) == "12,34,567.50"
    assert util.fmt(999) == "999"
    assert util.fmt(-100000) == "-1,00,000"
    assert util.rupee(-2500) == "-₹2,500"
    assert util.fmt(None) == "—"


def test_month_helpers():
    assert util.month_bounds("2026-02") == ("2026-02-01", "2026-02-28")
    assert util.shift_month("2026-01", -1) == "2025-12"
    assert util.shift_month("2026-12", 1) == "2027-01"


def test_price_effective_date():
    pb = calc.PriceBook([{"date": "2026-03-10", "ms": 110, "hsd": 95}], PRODUCTS)
    assert pb.rate("2026-03-09", "MS") == 100.0      # before first row → product price
    assert pb.rate("2026-03-10", "MS") == 110.0
    assert pb.rate("2026-04-01", "HSD") == 95.0


def test_margin_effective_date():
    mb = calc.MarginBook([{"date": "2026-01-01", "ms": 4, "hsd": 3}, {"date": "2026-06-01", "ms": 4.5, "hsd": 3.2}])
    assert mb.margin("2025-12-01", "MS") == 4          # before first → earliest
    assert mb.margin("2026-05-31", "HSD") == 3
    assert mb.margin("2026-06-01", "HSD") == 3.2


def test_sale_formulas_match_original():
    pb = calc.PriceBook([], PRODUCTS)
    r = dict(date="2026-03-01", prod="MS", open=1000, close=1100, test=5, bpe=1000, ppe=2000,
             ptm=500, ong=500, cr=1500, exp=200)
    c = calc.calc_sale(r, pb)
    assert c["diff"] == 100 and c["netL"] == 95
    assert c["amount"] == 10000 and c["testAmt"] == 500 and c["netAmt"] == 9500
    assert c["digital"] == 4000
    assert c["cash"] == 10000 - (500 + 4000 + 1500 + 200)   # 3800


def test_settlement_cash_is_additive():
    pb = calc.PriceBook([], PRODUCTS)
    l1 = dict(id="a", settlement_id="s", date="2026-03-01", boy="X", pump="M1 N1", prod="MS",
              open=0, close=50, test=0, bpe=1000, cr=500, exp=0)
    l2 = dict(id="b", settlement_id="s", date="2026-03-01", boy="X", pump="M2 N2", prod="HSD",
              open=0, close=100, test=0, bpe=0, cr=0, exp=0)
    agg = calc.agg_sales([l1, l2], pb)
    assert agg["cash"] == (5000 + 9000) - 1000 - 500
    s = calc.by_settlement([l1, l2], pb)
    assert len(s) == 1 and s[0]["cash"] == agg["cash"] and s[0]["lines"] == 2


def test_by_nozzle_includes_idle_and_orphans():
    pb = calc.PriceBook([], PRODUCTS)
    nz = [{"dispenser": "M1", "nozzle": "N1", "product": "MS"}, {"dispenser": "M1", "nozzle": "N2", "product": "MS"}]
    rows = [dict(date="2026-03-01", pump="M1 N1", prod="MS", open=0, close=10, test=0),
            dict(date="2026-03-02", pump="Z9 N9", prod="HSD", open=0, close=5, test=0)]
    out = {o["pump"]: o for o in calc.by_nozzle(rows, pb, nz)}
    assert out["M1 N1"]["litres"] == 10 and out["M1 N2"]["litres"] == 0 and out["Z9 N9"]["litres"] == 5


def test_payroll():
    staff = [{"id": "s1", "name": "A", "salary": 30000, "status": "Active"}]
    att = [{"staff_id": "s1", "month": "2026-03", "marks": {"1": "P", "2": "P", "3": "H", "4": "L"}, "ot": 2, "recovery": 100}]
    adv = [{"staff_id": "s1", "date": "2026-03-05", "amount": 500}, {"staff_id": "s1", "date": "2026-04-05", "amount": 999}]
    p = calc.payroll(staff, att, adv, {"standardDays": 30, "otRate": 50}, "2026-03")[0]
    assert p["payDays"] == 2.5 and p["gross"] == 2500 + 100 and p["adv"] == 500 and p["net"] == 2600 - 500 - 100


def test_payroll_carries_advance_forward_and_counts_repayments():
    staff = [{"id": "s1", "name": "A", "salary": 3000, "status": "Active"}]
    cfg = {"standardDays": 30, "otRate": 0}
    att = [{"staff_id": "s1", "month": "2026-03", "marks": {str(d): "P" for d in range(1, 11)}},  # gross 1000
           {"staff_id": "s1", "month": "2026-04", "marks": {str(d): "P" for d in range(1, 21)}}]  # gross 2000
    adv = [{"staff_id": "s1", "date": "2026-03-02", "amount": 2500},
           {"staff_id": "s1", "date": "2026-04-03", "amount": 300, "kind": "repayment"}]
    mar = calc.payroll(staff, att, adv, cfg, "2026-03")[0]
    assert mar["adv"] == 1000 and mar["net"] == 0 and mar["closing"] == 1500
    apr = calc.payroll(staff, att, adv, cfg, "2026-04")[0]
    assert apr["opening"] == 1500 and apr["repaid"] == 300 and apr["adv"] == 1200
    assert apr["net"] == 800 and apr["closing"] == 0


def test_payroll_manual_deduction_and_net_override():
    staff = [{"id": "s1", "name": "A", "salary": 3000, "status": "Active"}]
    att = [{"staff_id": "s1", "month": "2026-03", "marks": {str(d): "P" for d in range(1, 31)},
            "adv_deduct": 400, "net_override": 2700}]
    adv = [{"staff_id": "s1", "date": "2026-03-02", "amount": 1000}]
    p = calc.payroll(staff, att, adv, {"standardDays": 30, "otRate": 0}, "2026-03")[0]
    assert p["adv"] == 400 and p["closing"] == 600 and p["autoNet"] == 2600
    assert p["net"] == 2700 and p["overridden"]


def test_cash_includes_cash_repayments():
    pb = calc.PriceBook([{"date": "2026-01-01", "ms": 100, "hsd": 90}], [])
    line = {"date": "2026-01-02", "prod": "MS", "open": 0, "close": 10, "test": 0, "exp": 50, "rcv": 300}
    a = calc.agg_sales([line], pb)
    assert a["cash"] == 1000 - 50 + 300 and a["rcv"] == 300
    row = calc.cash_bank_rows([{"date": "2026-01-02", "cashRecd": 1250}], [line], pb, [], [], [], [], 0)[0]
    assert row["variance"] == 0


def test_stock_recon_rolls_forward():
    pb = calc.PriceBook([], PRODUCTS)
    stock = [dict(date="2026-03-01", product="MS", openingDip=1000, physicalDip=950),
             dict(date="2026-03-02", product="MS", openingDip=None, physicalDip=None)]
    sales = [dict(date="2026-03-01", prod="MS", open=0, close=50, test=0)]
    purch = [dict(date="2026-03-02", product="MS", received=200)]
    r = calc.stock_recon("MS", stock, purch, sales, pb)
    assert r[0]["book"] == 950 and r[0]["varL"] == 0
    assert r[1]["opening"] == 950 and r[1]["book"] == 1150


def test_credit_and_cash():
    cust = [{"name": "C", "opening": 100, "limit": 1000}]
    cr = [{"customer": "C", "given": 1200, "paid": 100, "date": "2026-03-01"}]
    s = calc.credit_summary(cust, cr)[0]
    assert s["out"] == 1200 and s["over"] is True
    cash = [{"date": "2026-03-01", "cashRecd": 5000, "deposited": 1000}]
    exp = [{"date": "2026-03-01", "amount": 300, "mode": "Cash"}, {"date": "2026-03-01", "amount": 999, "mode": "Bank"}]
    assert calc.cash_in_hand(cash, exp, 200) == 200 + 5000 - 300 - 1000


def test_2t_oil_in_cash_and_margin():
    pb = calc.PriceBook([{"date": "2026-03-01", "ms": 100, "hsd": 90, "t2": 200},
                         {"date": "2026-03-05", "ms": 101, "hsd": 91}], PRODUCTS)  # no t2 → keeps 200
    assert pb.rate("2026-03-06", "MS") == 101 and pb.rate("2026-03-06", "2T") == 200
    line = {"date": "2026-03-06", "prod": "MS", "open": 0, "close": 10, "test": 0, "t2": 0.5}
    c = calc.calc_sale(line, pb)
    assert c["t2Amt"] == 100 and c["cash"] == 1010 + 100
    mb = calc.MarginBook([{"date": "2026-01-01", "ms": 4, "hsd": 3},
                          {"date": "2026-02-01", "ms": 4, "hsd": 3, "t2": 20}])
    assert calc.fuel_margin([line], pb, mb) == {"ms": 40, "hsd": 0, "t2": 10}
    assert calc.agg_sales([line], pb)["t2Rs"] == 100


def test_tank_recon_multi_tank_with_load():
    tanks = [{"id": "a", "name": "T1", "product": "MS"}, {"id": "b", "name": "T2", "product": "MS"},
             {"id": "c", "name": "T3", "product": "HSD"}, {"id": "x", "name": "Old", "product": "MS",
                                                            "status": "Inactive"}]
    dips = [{"date": "2026-03-01", "tank_id": "a", "dip": 5000}, {"date": "2026-03-01", "tank_id": "b", "dip": 3000},
            {"date": "2026-03-02", "tank_id": "a", "dip": 4000},  # T2 not dipped → day skipped
            {"date": "2026-03-03", "tank_id": "a", "dip": 9000}, {"date": "2026-03-03", "tank_id": "b", "dip": 2000}]
    loads = [{"date": "2026-03-02", "ms_kl": 10, "hsd_kl": 4}]
    sales = [{"date": "2026-03-02", "prod": "MS", "open": 0, "close": 3000, "test": 5},
             {"date": "2026-03-03", "prod": "MS", "open": 3000, "close": 6950, "test": 5},
             {"date": "2026-03-03", "prod": "HSD", "open": 0, "close": 999}]
    r = calc.tank_recon("MS", tanks, dips, loads, sales)
    assert [x["date"] for x in r] == ["2026-03-01", "2026-03-03"] and r[0]["baseline"]
    t = r[1]
    assert (t["opening"], t["receipts"], t["closing"]) == (8000, 10000, 11000)
    assert t["dipSales"] == 7000 and t["meter"] == 6950 and t["testing"] == 10
    assert t["varL"] == 50 and t["varPct"] == round(50 / 6950 * 100, 2)
    assert calc.tally_flag(t["varPct"]) == "🟡 Minor"
    assert calc.last_dips(dips, "2026-03-03")["a"]["dip"] == 4000
    s = calc.load_summary([{"date": "2026-03-02", "tanker_kl": 14, "ms_kl": 10, "hsd_kl": 4, "freight": 500,
                            "ms_rate": 90}, {"date": "2026-03-09", "tanker_kl": 12, "hsd_kl": 12}], "2026-03")
    assert s["count"] == 2 and s["sizes"] == {12: 1, 14: 1} and s["ms_kl"] == 10 and s["hsd_kl"] == 16
    assert s["value"] == 900000 and s["freight"] == 500


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok", n)
