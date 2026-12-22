"""End-to-end UI tests: the REAL app (real Streamlit widgets, real core/db/auth code) running
against an in-memory Firestore (tests/fake_firestore.py).

    .venv\\Scripts\\python -m pytest tests -q
"""
import os

import pytest
from streamlit.testing.v1 import AppTest

from core import config, db, util
from tests.fake_firestore import FakeClient

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
KEY = "test-setup-key-0123456789"
PW = "Str0ng-pass!"
TIMEOUT = 60


# ---------------------------------------------------------------- helpers
def _w(seq, label):
    for w in seq:
        if w.label == label:
            return w
    raise AssertionError(f"widget {label!r} not found; have {[w.label for w in seq]}")


def _ok(at):
    assert not at.exception, [e.value for e in at.exception]
    errs = [e.value for e in at.error]
    return errs


def _app():
    at = AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=TIMEOUT)
    at.secrets["app"] = {"setup_key": KEY}
    return at


def _login(at, user, pw=PW):
    _w(at.text_input, "Username").input(user)
    _w(at.text_input, "Password").input(pw)
    _w(at.button, "Sign in").click()
    at.run()


def _page_script():
    import importlib

    import streamlit as st

    from core import auth
    if auth.require_page(st.session_state["_page"]):
        page = st.session_state["_page"]
        mod = {"logins": "users"}.get(page, page)
        importlib.import_module("views." + mod).render()


def _page(user, page):
    at = AppTest.from_function(_page_script, default_timeout=TIMEOUT)
    at.session_state["user"] = user
    at.session_state["_page"] = page
    return at.run()


def _user(username, role, fid, staff_id=None):
    return {"username": username, "name": username.title(), "role": role, "firm_id": fid,
            "staff_id": staff_id, "theme": None}


# ---------------------------------------------------------------- world
@pytest.fixture(scope="module")
def world():
    """Platform set up through the UI: super admin + two firms with sample data."""
    fake = FakeClient()
    orig = db.client
    db.client = lambda: fake
    db.clear_cache()
    try:
        at = _app().run()
        _ok(at)
        assert "First-time platform setup" in str([m.value for m in at.markdown])
        _w(at.text_input, "Setup key").input(KEY)
        _w(at.text_input, "Super admin username").input("root")
        _w(at.text_input, "Your name").input("Root")
        _w(at.text_input, "Password (8–64 chars)").input(PW)
        _w(at.text_input, "Repeat password").input(PW)
        _w(at.button, "Create super admin").click()
        at.run()
        _ok(at)
        assert fake.docs["users/root"]["role"] == config.SUPER_ADMIN

        _login(at, "root")
        assert _ok(at) == []
        assert at.session_state["user"]["role"] == config.SUPER_ADMIN
        assert any(k.startswith("sessions/") for k in fake.docs), "cookie session created"

        for fid, name, admin in (("aditya-fs", "Aditya Filling Station", "aditya"),
                                 ("pradyumna-fs", "Pradyumna Filling Station", "pradyumna")):
            _w(at.text_input, "Firm name").input(name)
            _w(at.text_input, "Firm id (permanent)").input(fid)
            _w(at.text_input, "Admin username").input(admin)
            _w(at.text_input, "Admin name").input(admin.title())
            _w(at.text_input, "Temporary password").input(PW)
            _w(at.text_input, "Repeat password").input(PW)
            _w(at.checkbox, "Also load sample staff, customers and engine oils (demo data)").check()
            _w(at.button, "Create firm").click()
            at.run()
            assert _ok(at) == []
            assert fake.docs[f"firms/{fid}"]["name"] == name
            assert fake.docs[f"users/{admin}"]["firm_id"] == fid
        _seed_transactions(fake)
        yield fake
    finally:
        db.client = orig
        db.clear_cache()


def _first(fake, fid, col):
    p = fake.paths(f"firms/{fid}/{col}/")[0]
    return p.rsplit("/", 1)[1], fake.docs[p]


def _seed_transactions(fake):
    today = util.today_iso()
    for fid, cust in (("aditya-fs", None), ("pradyumna-fs", "PRADYUMNA-ONLY")):
        staff_id, staff = _first(fake, fid, "staff")
        oil_id, oil = _first(fake, fid, "oils")
        cust = cust or _first(fake, fid, "customers")[1]["name"]
        base = f"firms/{fid}"
        fake.docs[f"{base}/price_log/p1"] = {"date": "2025-01-01", "ms": 101.5, "hsd": 92.3, "t2": 200}
        sid = f"sid-{fid}"
        fake.docs[f"{base}/daily_sales/l1"] = {
            "date": today, "boy": staff["name"], "staff_id": staff_id, "pump": "M1 N1", "prod": "MS",
            "open": 1000, "close": 1100, "test": 5, "settlement_id": sid, "carrier": True,
            "bpe": 2000, "ppe": 0, "ptm": 0, "ong": 0, "exp": 50, "ocr": 0, "cr": 500, "oil": 300}
        fake.docs[f"{base}/daily_sales/l2"] = {
            "date": today, "boy": staff["name"], "staff_id": staff_id, "pump": "H1 N1", "prod": "HSD",
            "open": 500, "close": 560, "test": 0, "settlement_id": sid}
        fake.docs[f"{base}/credit/c1"] = {"date": today, "customer": cust, "given": 500, "paid": 0,
                                          "settlement_id": sid}
        fake.docs[f"{base}/oil_sales/o1"] = {"date": today, "name": oil["name"], "qty": 2,
                                             "value": 300, "settlement_id": sid}
        fake.docs[f"{base}/cash_bank/b1"] = {"date": today, "cashRecd": 5000}
        fake.docs[f"{base}/expenses/e1"] = {"date": today, "amount": 120, "mode": "Cash",
                                            "category": "Misc"}
    db.clear_cache()


# ---------------------------------------------------------------- tests
def test_every_firm_page_renders_for_admin(world):
    admin = _user("aditya", "admin", "aditya-fs")
    for p in config.PAGES:
        at = _page(admin, p["id"])
        assert _ok(at) == [], p["id"]


@pytest.mark.parametrize("role", ["manager", "pump_boy"])
def test_delegated_roles_see_only_allowed_pages(world, role):
    staff_id, _ = _first(world, "aditya-fs", "staff")
    u = _user("someone", role, "aditya-fs", staff_id)
    allowed = config.DEFAULT_PERMISSIONS[role]["pages"]
    for p in config.PAGES:
        at = _page(u, p["id"])
        assert not at.exception, (p["id"], [e.value for e in at.exception])
        denied = "You do not have access to this page." in [e.value for e in at.error]
        assert denied == (p["id"] not in allowed), p["id"]


def test_platform_pages_render_for_super(world):
    root = _user("root", config.SUPER_ADMIN, None)
    for p in config.PLATFORM_PAGES:
        assert _ok(_page(root, p["id"])) == [], p["id"]
    # the super admin has no firm: firm pages are refused, never rendered against "no firm"
    at = _page(root, "dashboard")
    assert "You do not have access to this page." in [e.value for e in at.error]


def test_firm_isolation_on_screen(world):
    at = _page(_user("aditya", "admin", "aditya-fs"), "credit")
    _ok(at)
    shown = " ".join(str(df.value.to_dict()) for df in at.dataframe)
    assert "PRADYUMNA-ONLY" not in shown
    at = _page(_user("pradyumna", "admin", "pradyumna-fs"), "credit")
    shown = " ".join(str(df.value.to_dict()) for df in at.dataframe)
    assert "PRADYUMNA-ONLY" in shown


def test_full_app_login_as_firm_admin_and_sign_out(world):
    at = _app().run()
    _login(at, "aditya")
    assert _ok(at) == []
    assert at.session_state["user"]["firm_id"] == "aditya-fs"
    sid = at.session_state["_sid"]
    assert world.docs[f"sessions/{__import__('hashlib').sha256(sid.encode()).hexdigest()}"]["firm_id"] == "aditya-fs"
    _w(at.button, "Sign out").click()
    at.run()
    _ok(at)
    assert "user" not in at.session_state
    assert not any(v.get("username") == "aditya" for k, v in world.docs.items() if k.startswith("sessions/"))


def test_wrong_password_is_generic_and_locks_after_five(world):
    at = _app().run()
    for _ in range(5):
        _login(at, "pradyumna", "wrong-password")
        assert any("Invalid username or password" in e for e in _ok(at))
    assert world.docs["users/pradyumna"].get("locked_until")
    _login(at, "pradyumna", PW)          # correct password, but locked
    assert any("Invalid username or password" in e for e in _ok(at))
    world.docs["users/pradyumna"].update({"locked_until": None, "failed_count": 0})


def test_suspended_firm_cannot_sign_in(world):
    world.docs["firms/pradyumna-fs"]["active"] = False
    db.clear_cache()
    try:
        at = _app().run()
        _login(at, "pradyumna")
        assert any("suspended" in e for e in _ok(at))
    finally:
        world.docs["firms/pradyumna-fs"]["active"] = True
        db.clear_cache()


def test_page_writes_stay_inside_the_firm(world):
    """Delete a linked credit row from the Customer Credit page logic and check paths touched."""
    from core import settlement
    import streamlit as st  # noqa: F401  (bare mode)
    before = {k: dict(v) for k, v in world.docs.items()}
    st.session_state["user"] = _user("aditya", "admin", "aditya-fs")
    try:
        rec = {"id": "c1", **world.docs["firms/aditya-fs/credit/c1"]}
        assert settlement.delete_linked("credit", rec) is None
    finally:
        del st.session_state["user"]
    changed = {k for k in set(before) | set(world.docs) if before.get(k) != world.docs.get(k)}
    assert changed and all(k.startswith("firms/aditya-fs/") for k in changed), changed
    assert "firms/aditya-fs/credit/c1" not in world.docs
    car = world.docs["firms/aditya-fs/daily_sales/l1"]
    assert car["cr"] == 0, "carrier credit follows the ledger"


def _edit_script():
    import streamlit as st

    from core import data
    from views import sales
    sales._edit_settlement(data.master(), st.session_state["_edit_sid"], 0)


def test_settlement_save_then_edit_through_the_ui(world):
    admin = _user("aditya", "admin", "aditya-fs")
    at = _page(admin, "sales")
    noz = at.pills(key="s_noz_0")
    picks = list(noz.options)[:2]
    noz.set_value(picks).run()
    _ok(at)
    for w in at.number_input:
        if w.key and w.key.startswith("cl_0_"):
            op = at.number_input(key=w.key.replace("cl_", "op_", 1)).value
            w.set_value(op + 100)
            at.number_input(key=w.key.replace("cl_", "te_", 1)).set_value(5.0)
            at.number_input(key=w.key.replace("cl_", "t2_", 1)).set_value(0.5)
    at.number_input(key="bpe_0").set_value(1000.0)
    at.number_input(key="ocr_0").set_value(250.0)
    at.run()
    assert _ok(at) == []
    if any(w.key == "dup_0" for w in at.checkbox):
        at.checkbox(key="dup_0").check().run()
    save = at.button(key="save_0")
    assert not save.disabled, ([c.value for c in at.caption], [w.value for w in at.warning])
    save.click().run()
    assert _ok(at) == []
    assert any("Settlement saved" in s.value for s in at.success)

    new = [(k, v) for k, v in world.docs.items()
           if k.startswith("firms/aditya-fs/daily_sales/") and v.get("entered_by") == "aditya"]
    assert len(new) == 2
    sids = {v["settlement_id"] for _, v in new}
    assert len(sids) == 1
    sid = sids.pop()
    carriers = [v for _, v in new if v.get("carrier")]
    assert len(carriers) == 1
    c = carriers[0]
    assert (c["bpe"], c["ocr"], c["cr"], c["exp"]) == (1000.0, 250.0, 250.0, 0.0)
    assert all(v["test"] == 5.0 and v["close"] - v["open"] == 100 and v["t2"] == 0.5 for _, v in new)
    att = world.docs.get(f"firms/aditya-fs/attendance/{c['date'][:7]}_{c['staff_id']}")
    assert att and att["marks"][str(int(c["date"][8:]))] == "P", "settlement marks the boy present"

    # edit: change BharatPe and add a non-itemised expense on the saved settlement
    at = AppTest.from_function(_edit_script, default_timeout=TIMEOUT)
    at.session_state["user"] = admin
    at.session_state["_edit_sid"] = sid
    at.run()
    assert _ok(at) == []
    k = f"se_{sid}_0"
    assert at.number_input(key=f"{k}_ocr").value == 250.0
    at.number_input(key=f"{k}_bpe").set_value(700.0)
    at.number_input(key=f"{k}_oexp").set_value(40.0)
    at.button(key=f"{k}_save").click().run()
    assert _ok(at) == []
    lines = [v for k2, v in world.docs.items()
             if k2.startswith("firms/aditya-fs/daily_sales/") and v.get("settlement_id") == sid]
    car = [v for v in lines if v.get("carrier")]
    assert len(car) == 1 and car[0]["bpe"] == 700.0 and car[0]["exp"] == 40.0 and car[0]["cr"] == 250.0
    assert sum(v.get("bpe", 0) for v in lines) == 700.0

    # delete the whole settlement
    at = AppTest.from_function(_edit_script, default_timeout=TIMEOUT)
    at.session_state["user"] = admin
    at.session_state["_edit_sid"] = sid
    at.run()
    at.checkbox(key=f"{k}_cf").check().run()
    at.button(key=f"{k}_del").click().run()
    assert _ok(at) == []
    assert not any(v.get("settlement_id") == sid for k2, v in world.docs.items()
                   if k2.startswith("firms/aditya-fs/"))


def test_stock_page_tanks_dips_and_loads(world):
    from datetime import timedelta
    base = "firms/aditya-fs"
    t = util.today()
    y, d0 = (t - timedelta(days=1)).isoformat(), (t - timedelta(days=2)).isoformat()
    world.docs[f"{base}/tanks/t1"] = {"name": "T1", "product": "MS", "capacity": 20000, "status": "Active"}
    world.docs[f"{base}/tanks/t2"] = {"name": "T2", "product": "MS", "capacity": 15000, "status": "Active"}
    world.docs[f"{base}/tanks/t3"] = {"name": "T3", "product": "HSD", "capacity": 20000, "status": "Active"}
    for tid, a, b in (("t1", 8000, 7000), ("t2", 5000, 14000), ("t3", 9000, 8900)):
        world.docs[f"{base}/tank_dips/{d0}_{tid}"] = {"date": d0, "tank_id": tid, "dip": a}
        world.docs[f"{base}/tank_dips/{y}_{tid}"] = {"date": y, "tank_id": tid, "dip": b}
    world.docs[f"{base}/loads/ld1"] = {"date": y, "tanker_kl": 14, "ms_kl": 10, "hsd_kl": 4, "freight": 900}
    db.clear_cache()
    admin = _user("aditya", "admin", "aditya-fs")
    at = _page(admin, "stock")
    assert _ok(at) == []
    tables = [df.value for df in at.dataframe]
    ms_hist = next(x for x in tables if "Dip sales L" in x.columns and (x["Loads L"] == 10000).any())
    row = ms_hist[ms_hist["Date"] == y].iloc[0]
    assert row["Opening L"] == 13000 and row["Closing L"] == 21000 and row["Dip sales L"] == 2000
