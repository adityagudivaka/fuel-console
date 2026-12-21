"""Offline smoke test: runs every page's render() against a FAKE Streamlit and an
in-memory database, so wiring bugs (NameError, bad keys, bad tuples) show up
without Firebase.  Run:  python tests/smoke_test.py"""
import datetime as dt
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ------------------------------------------------------------ fake streamlit
class SS(dict):
    __getattr__ = dict.get

    def __setattr__(self, k, v):
        self[k] = v


class Ctx:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def __getattr__(self, n): return getattr(ST, n)


class Sel:
    def __init__(self, rows=None): self.selection = types.SimpleNamespace(rows=rows or [])


class Base:
    OV = {}   # key-substring -> forced return value
    CLICK = set()

    def _ov(self, key, default):
        for k, v in Base.OV.items():
            if key and k in key:
                return v
        return default

    def text_input(self, label, value="", key=None, **k): return value
    text_area = text_input
    def number_input(self, label, min_value=None, max_value=None, value=0.0, key=None, **k):
        return self._ov(key, value)
    def date_input(self, label, value=None, **k):
        return value if value is not None else dt.date.today()
    def selectbox(self, label, options=(), index=0, key=None, **k):
        options = list(options)
        return self._ov(key, options[index] if options else None)
    def multiselect(self, label, options=(), default=None, key=None, **k): return self._ov(key, default or [])
    def pills(self, label, options=(), key=None, **k): return self._ov(key, [])
    def radio(self, label, options=(), **k): return list(options)[0]
    def checkbox(self, label, value=False, key=None, **k): return self._ov(key, value)
    def button(self, label, key=None, **k): return bool(key and any(c in key for c in Base.CLICK))
    form_submit_button = download_button = button
    def data_editor(self, df, **k): return df
    def dataframe(self, df, **k): return Sel()
    def columns(self, spec, **k):
        n = spec if isinstance(spec, int) else len(spec)
        return [Ctx() for _ in range(n)]
    def tabs(self, labels): return [Ctx() for _ in labels]
    def container(self, *a, **k): return Ctx()
    expander = form = status = container
    def __getattr__(self, n):
        if n.startswith("_"): raise AttributeError(n)
        return lambda *a, **k: None


class Cache:
    def __call__(self, *a, **k):
        if a and callable(a[0]): return a[0]
        return lambda f: f
    def clear(self): pass


ST = Base()
ST.session_state = SS()
ST.secrets = {}
ST.sidebar = Ctx()
ST.cache_data = Cache()
ST.cache_resource = Cache()
ST.column_config = types.SimpleNamespace(**{n: (lambda *a, **k: {}) for n in
                                            ("NumberColumn", "TextColumn", "SelectboxColumn", "ProgressColumn")})
ST.rerun = lambda: None
st_mod = types.ModuleType("streamlit")
st_mod.__dict__.update({n: getattr(ST, n) for n in dir(Base) if not n.startswith("_")})
for n in ("session_state", "secrets", "sidebar", "cache_data", "cache_resource", "column_config", "rerun"):
    setattr(st_mod, n, getattr(ST, n))
st_mod.__getattr__ = lambda n: (lambda *a, **k: None)
sys.modules["streamlit"] = st_mod

class Anything:
    """Accepts any constructor/method call (stand-in for plotly Figure etc.)."""
    def __init__(self, *a, **k): pass
    def __call__(self, *a, **k): return Anything()
    def __getattr__(self, n):
        if n.startswith("__"): raise AttributeError(n)
        return Anything()


for name in ("firebase_admin", "firebase_admin.credentials", "firebase_admin.firestore", "bcrypt",
             "google", "google.cloud", "google.cloud.firestore_v1", "google.cloud.firestore_v1.base_query",
             "plotly", "plotly.graph_objects"):
    m = types.ModuleType(name)
    m.__getattr__ = lambda n: Anything()
    sys.modules[name] = m
sys.modules["google.cloud.firestore_v1.base_query"].FieldFilter = lambda *a, **k: None

# ------------------------------------------------------------ fake database
from core import auth, db, util  # noqa: E402
from core.seed import SEED  # noqa: E402

today = util.today_iso()
STORE = {
    "products": [{"id": p["code"], **p} for p in SEED["products"]],
    "nozzles": [{"id": f"n{i}", **n} for i, n in enumerate(SEED["nozzles"])],
    "staff": [{"id": f"s{i}", **s} for i, s in enumerate(SEED["staff"])],
    "customers": [{"id": f"c{i}", **c} for i, c in enumerate(SEED["customers"])],
    "oils": [{"id": f"o{i}", **o} for i, o in enumerate(SEED["oils"])],
    "compliance": [{"id": f"k{i}", **c} for i, c in enumerate(SEED["compliance"])],
    "fuel_margins": [{"id": "m1", "date": "2026-01-01", "ms": 4, "hsd": 3}],
    "price_log": [{"id": "p1", "date": "2026-01-01", "ms": 118.28, "hsd": 105.91}],
    "daily_sales": [{"id": f"d{i}", "date": today, "boy": "Krishna", "staff_id": "s6", "pump": "M1 N1", "prod": "MS",
                     "open": 100 * i, "close": 100 * i + 80, "test": 2, "bpe": 500, "cr": 300, "exp": 0,
                     "settlement_id": "sid1", "entered_by": "admin"} for i in range(2)],
    "credit": [{"id": "cr1", "date": today, "customer": "Sampath", "given": 500, "paid": 0}],
    "attendance": [], "advances": [], "fuel_stock": [{"id": "f1", "date": today, "product": "MS", "openingDip": 1000, "physicalDip": 900}],
    "fuel_purchases": [], "expenses": [{"id": "e1", "date": today, "amount": 120, "mode": "Cash", "category": "Misc"}],
    "tanker": [], "cash_bank": [{"id": "b1", "date": today, "cashRecd": 4000}], "oil_sales": [], "oil_purchases": [],
}
CONFIG = {"station": SEED["station"], "settings": {**SEED["settings"], "payroll": SEED["payroll"]},
          "expense_categories": {"items": SEED["expenseCategories"]}, "permissions": {}}
WRITES = []


def list_docs(col, date_from=None, date_to=None, date_field="date"):
    rows = STORE.get(col, [])
    return [dict(r) for r in rows if (not date_from or r.get(date_field, "") >= date_from)
            and (not date_to or r.get(date_field, "") <= date_to)]


db.list_docs = list_docs
db.get_config = lambda name, default=None: dict(CONFIG.get(name, default or {}))
db.add_doc = lambda col, d: WRITES.append((col, d)) or "newid"
db.add_many = lambda ops: WRITES.extend((c, d) for c, _, d in ops) or []
db.update_doc = db.set_doc = db.delete_doc = db.set_config = lambda *a, **k: WRITES.append(a)
db.audit = lambda *a, **k: None


class FakeCol:
    def __init__(self, rows): self.rows = rows
    def order_by(self, *a, **k): return self
    def limit(self, n): return self
    def stream(self): return [types.SimpleNamespace(to_dict=lambda r=r: r, id=r.get("username", "x")) for r in self.rows]
db.client = lambda: types.SimpleNamespace(collection=lambda n: FakeCol(
    [{"username": "admin", "role": "admin", "name": "Boss", "active": True}] if n == "users" else []))

# ------------------------------------------------------------------ run
import importlib  # noqa: E402

PAGES = ["dashboard", "sales", "prices", "stock", "purchases", "cash", "credit", "oils",
         "expenses", "tanker", "attendance", "compliance", "setup", "users", "access"]


def run(role, extra=None):
    ST.session_state.clear()
    ST.session_state["user"] = {"username": "tester", "name": "Tester", "role": role, "staff_id": "s6"}
    for p in PAGES:
        importlib.import_module(f"views.{p}").render()
        print(f"  ok {role:9s} {p}")


for role in ("admin", "manager", "pump_boy"):
    run(role)

# Full sales-save path: two nozzles, closings filled, Save clicked
WRITES.clear()
Base.OV = {"s_noz_": ["M1 N1", "M2 N2"], "cl_": 150.0, "bpe_": 1000.0}
Base.CLICK = {"save_"}
ST.session_state.clear()
ST.session_state["user"] = {"username": "tester", "name": "Tester", "role": "manager", "staff_id": None}
importlib.import_module("views.sales").render()
Base.OV, Base.CLICK = {}, set()
sales = [d for c, d in WRITES if c == "daily_sales"]
assert len(sales) == 2, WRITES
assert sales[0]["bpe"] == 1000.0 and sales[1]["bpe"] == 0.0, "collections only on first line"
assert {s["prod"] for s in sales} == {"MS", "HSD"}
print("  ok settlement save writes", len(sales), "lines; prods", sorted(s["prod"] for s in sales))
print("SMOKE TEST PASSED")
