"""Unit tests for the new feature modules (pure logic, no Streamlit runtime needed)."""
import io

import pytest

from core import branding, calc, settlement, summary
from tests.fake_firestore import FakeClient


# ------------------------------------------------------------- settlement
def _sett():
    lines = [{"id": "L1", "carrier": True, "bpe": 100, "ppe": 0, "ptm": 0, "ong": 0, "exp": 10,
              "ocr": 50, "cr": 350, "oil": 200, "created_at": "1"},
             {"id": "L2", "created_at": "2"}]
    credit = [{"id": "C1", "customer": "A", "given": 300}]
    oil = [{"id": "O1", "name": "Servo", "qty": 2, "value": 200}]
    return settlement.bundle(lines, credit, oil, [])


def _ops(ops, kind=None, col=None):
    return [o for o in ops if (kind is None or o[0] == kind) and (col is None or o[1] == col)]


def test_linked_credit_edit_updates_carrier_and_keeps_other_credit():
    ops = settlement.plan_linked_change(_sett(), "credit", "C1", {"given": 120})
    assert ("update", "credit", "C1", {"given": 120}) in ops
    car = _ops(ops, "update", "daily_sales")[0][3]
    assert car["cr"] == 170 and car["ocr"] == 50 and car["oil"] == 200 and car["exp"] == 10


def test_linked_oil_delete_zeroes_oil_on_carrier():
    ops = settlement.plan_linked_change(_sett(), "oil_sales", "O1", None)
    assert ("delete", "oil_sales", "O1") in ops
    assert _ops(ops, "update", "daily_sales")[0][3]["oil"] == 0


def test_legacy_carrier_without_ocr_derives_it():
    car = {"cr": 500}
    assert settlement.other_credit(car, [{"given": 300}]) == 200
    assert settlement.other_credit({"cr": 100}, [{"given": 300}]) == 0
    assert settlement.other_exp({"exp": 80}, [{"amount": 30}]) == 50


def test_deleting_carrier_line_moves_money_to_remaining_line():
    ops = settlement.plan_delete_line(_sett(), "L1")
    assert ops[0] == ("delete", "daily_sales", "L1")
    up = _ops(ops, "update", "daily_sales")[0]
    assert up[2] == "L2" and up[3]["carrier"] and up[3]["bpe"] == 100 and up[3]["cr"] == 350
    assert up[3]["exp"] == 10
    assert not _ops(ops, "delete", "credit")


def test_deleting_last_line_removes_linked_rows():
    b = _sett()
    b["lines"] = [{"id": "L1", "carrier": True}]
    b["exp"] = [{"id": "E1", "category": "Advance salary", "staff_id": "s1", "amount": 100}]
    ops = settlement.plan_delete_line(b, "L1")
    assert ("delete", "credit", "C1") in ops and ("delete", "oil_sales", "O1") in ops
    assert ("delete", "expenses", "E1") in ops and ("delete", "advances", "adv-E1") in ops


def test_plan_edit_adds_updates_deletes_and_reprices():
    oils = [{"name": "Servo", "price": 100}, {"name": "Castrol", "price": 450}]
    ops = settlement.plan_edit(
        _sett(), date="2026-01-02", boy="Ravi", staff_id="s1",
        money={"bpe": 10, "ppe": 0, "ptm": 0, "ong": 0, "ocr": 5, "oexp": 0},
        credit_new=[{"id": None, "customer": "B", "given": 40}],           # C1 removed, B added
        oil_new=[{"id": "O1", "name": "Servo", "qty": 2},                 # unchanged → keep value
                 {"id": None, "name": "Castrol", "qty": 1}], oils=oils, sid="S")
    assert ("delete", "credit", "C1") in ops
    added = _ops(ops, "add", "credit")[0][2]
    assert added["customer"] == "B" and added["settlement_id"] == "S" and added["paid"] == 0
    assert _ops(ops, "update", "oil_sales")[0][3]["value"] == 200
    assert _ops(ops, "add", "oil_sales")[0][2]["value"] == 450
    ds = {o[2]: o[3] for o in _ops(ops, "update", "daily_sales")}
    assert ds["L1"]["cr"] == 45 and ds["L1"]["oil"] == 650 and ds["L1"]["bpe"] == 10
    assert ds["L1"]["exp"] == 0
    assert ds["L2"]["carrier"] is False and ds["L2"]["bpe"] == 0
    assert all(d["date"] == "2026-01-02" and d["boy"] == "Ravi" for d in ds.values())


def test_plan_edit_itemised_expenses_advances_and_repayments():
    b = _sett()
    b["lines"][0]["oexp"] = 0
    b["exp"] = [{"id": "E1", "category": "Advance salary", "staff_id": "s1", "amount": 100, "description": ""}]
    b["credit"].append({"id": "R1", "customer": "A", "paid": 500, "mode": "Cash", "kind": "repayment"})
    ops = settlement.plan_edit(
        b, date="2026-01-02", boy="Ravi", staff_id="s1",
        money={"bpe": 0, "ppe": 0, "ptm": 0, "ong": 0, "ocr": 0, "oexp": 0},
        credit_new=[{"id": "C1", "customer": "A", "given": 300}],
        oil_new=[], oils=[], sid="S",
        exp_new=[{"id": "E1", "category": "Tea", "description": "tea", "amount": 60},
                 {"id": None, "category": "Advance salary", "staff_id": "s2", "amount": 200}],
        repay_new=[{"id": "R1", "customer": "A", "paid": 400, "mode": "UPI"},
                   {"id": None, "customer": "B", "paid": 150, "mode": "Cash"}])
    assert ("delete", "advances", "adv-E1") in ops                       # no longer an advance
    mirrors = _ops(ops, "set", "advances")
    assert len(mirrors) == 1 and mirrors[0][3]["staff_id"] == "s2" and mirrors[0][3]["amount"] == 200
    new_exp = _ops(ops, "set", "expenses")[0]
    assert mirrors[0][2] == "adv-" + new_exp[2] and new_exp[3]["mode"] == "Pump cash"
    car = {o[2]: o[3] for o in _ops(ops, "update", "daily_sales")}["L1"]
    assert car["exp"] == 260 and car["rcv"] == 150 and car["cr"] == 300


def test_new_settlement_rows_and_auto_attendance():
    ops, cdocs, edocs = settlement.plan_new_rows(
        date="2026-01-05", boy="Ravi", sid="S",
        credit_new=[{"customer": "A", "given": 100}],
        repay_new=[{"customer": "A", "paid": 50, "mode": "NEFT"}],
        exp_new=[{"category": "Others", "description": "bulb", "amount": 40}])
    rep = [d for d in cdocs if d.get("kind") == "repayment"][0]
    assert rep["paid"] == 50 and rep["given"] == 0 and rep["mode"] == "NEFT"
    assert settlement.repay_cash(cdocs) == 0 and settlement.exp_total(edocs) == 40
    assert not _ops(ops, "set", "advances")
    att = settlement.plan_mark_present(None, date="2026-01-05", staff_id="s1")
    assert att == [("update", "attendance", "2026-01_s1",
                    {"month": "2026-01", "staff_id": "s1", "marks": {"5": "P"}, "ot": 0.0, "recovery": 0.0})]
    assert settlement.plan_mark_present({"marks": {"5": "L"}}, date="2026-01-05", staff_id="s1") == []
    keep = settlement.plan_mark_present({"marks": {"4": "H"}}, date="2026-01-05", staff_id="s1")
    assert keep[0][3]["marks"] == {"4": "H", "5": "P"} and "ot" not in keep[0][3]


def test_linked_expense_edit_keeps_advance_mirror_in_step():
    b = _sett()
    b["exp"] = [{"id": "E1", "category": "Advance salary", "staff_id": "s1", "amount": 100, "date": "2026-01-02"}]
    b["lines"][0]["oexp"] = 0
    ops = settlement.plan_linked_change(b, "expenses", "E1", {"amount": 250})
    mirror = _ops(ops, "set", "advances")[0]
    assert mirror[2] == "adv-E1" and mirror[3]["amount"] == 250 and mirror[3]["staff_id"] == "s1"
    assert _ops(ops, "update", "daily_sales")[0][3]["exp"] == 250


def test_settlement_cash_includes_oils():
    pb = calc.PriceBook([{"date": "2026-01-01", "ms": 100, "hsd": 90}], [])
    line = {"date": "2026-01-02", "prod": "MS", "open": 0, "close": 10, "test": 0,
            "bpe": 200, "cr": 100, "exp": 0, "oil": 50}
    assert calc.agg_sales([line], pb)["cash"] == 1000 - 200 - 100 + 50


def test_oil_margin_uses_cost_and_flags_unknown():
    oils = [{"name": "Servo", "price": 100, "cost": 80}, {"name": "X", "price": 50}]
    m, unknown = calc.oil_margin([{"name": "Servo", "qty": 3, "value": 300},
                                  {"name": "X", "qty": 1, "value": 50}], oils)
    assert m == 60 and unknown == ["X"]


def test_cash_book_counts_settlement_expenses():
    pb = calc.PriceBook([{"date": "2026-01-01", "ms": 100, "hsd": 90}], [])
    sales = [{"date": "2026-01-02", "prod": "MS", "open": 0, "close": 10, "test": 0, "exp": 40}]
    row = calc.cash_bank_rows([{"date": "2026-01-02", "cashRecd": 960}], sales, pb, [], [], [], [], 0)[0]
    assert row["variance"] == 0 and row["settExp"] == 40


# --------------------------------------------------------------- branding
def _png(size=(600, 300), fmt="PNG"):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", size, (255, 120, 0)).save(b, fmt)
    return b.getvalue()


def test_logo_is_downscaled_and_reencoded():
    out = branding.process_logo(_png())
    assert out["mime"] == "image/png" and max(out["w"], out["h"]) <= 256


@pytest.mark.parametrize("raw", [b"<svg onload=alert(1)>", b"GIF89a....", b"", b"x" * (3 * 1024 * 1024)])
def test_logo_rejects_bad_input(raw):
    with pytest.raises(ValueError):
        branding.process_logo(raw)


# ---------------------------------------------------------------- summary
def test_parse_lists_and_wa_link():
    ok, bad = summary.parse_list("a@b.com, bad@, c.d@e.in", "email")
    assert ok == ["a@b.com", "c.d@e.in"] and bad == ["bad@"]
    ok, bad = summary.parse_list("98765 43210\n+919876543210; 12", "phone")
    assert ok == ["9876543210", "+919876543210"] and bad == ["12"]
    link = summary.wa_link("Hi *there* & you", "98765-43210")
    assert link.startswith("https://wa.me/919876543210?text=") and "&" not in link.split("text=")[1]


def _cron_world():
    c = FakeClient()
    day = "2026-03-05"
    for fid, active, email in (("aditya-fs", True, "a@x.com"), ("pradyumna-fs", True, "p@x.com"),
                               ("old-fs", False, "o@x.com")):
        c.docs[f"firms/{fid}"] = {"name": fid.upper(), "active": active}
        c.docs[f"firms/{fid}/app_config/notify"] = {"emails": email, "auto_email": True}
        c.docs[f"firms/{fid}/price_log/p"] = {"date": "2026-01-01", "ms": 100, "hsd": 90}
        c.docs[f"firms/{fid}/daily_sales/d"] = {"date": day, "prod": "MS", "open": 0,
                                                "close": 10 if fid == "aditya-fs" else 20, "test": 0,
                                                "boy": "B", "settlement_id": "s", "carrier": True}
    return c, day


def test_cron_sends_each_firm_only_its_own_figures(monkeypatch):
    import importlib.util
    import os
    spec = importlib.util.spec_from_file_location(
        "daily_summary", os.path.join(os.path.dirname(__file__), "..", "scripts", "daily_summary.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    c, day = _cron_world()
    sent = []
    monkeypatch.setattr(summary, "send_email", lambda smtp, to, subj, body: sent.append((to, body)))
    fails = mod.run(c, day, {"host": "h"}, None, dry=False, out=lambda *_: None)
    assert fails == 0
    got = {tuple(to): body for to, body in sent}
    assert set(got) == {("a@x.com",), ("p@x.com",)}          # suspended firm skipped
    assert "₹1,000" in got[("a@x.com",)] and "₹2,000" not in got[("a@x.com",)]
    assert "₹2,000" in got[("p@x.com",)]
