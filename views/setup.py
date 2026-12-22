"""Setup / Master data — station, products, pumps, staff, customers, categories, payroll, backup."""
import json

import streamlit as st

from core import auth, branding, data, db, ui, util
from core.util import fmt, num, rupee


def render():
    m = data.master()
    role = auth.current_user().get("role")
    ui.header("Setup / Master Data", "Station, products, pumps, staff, customers, categories",
              m["station"].get("name", ""))
    tabs = ["🏪 Station", "🛢️ Products", "⛽ Pumps & nozzles", "👷 Staff", "👥 Customers",
            "🏷️ Categories", "💵 Payroll & cash"]
    if role == "admin":
        tabs.append("💾 Backup")
    T = st.tabs(tabs)

    with T[0]:
        with st.form("station_form"):
            st_ = m["station"]
            c = st.columns(2)
            vals = {}
            for i, (k, l) in enumerate([("name", "Station name"), ("dealer", "Dealer / proprietor"),
                                        ("omc", "OMC (IOCL / BPCL / HPCL)"), ("code", "RO / dealer code"),
                                        ("gstin", "GSTIN"), ("address", "Address")]):
                vals[k] = c[i % 2].text_input(l, value=st_.get(k, ""), max_chars=120, key=f"st_{k}")
            if st.form_submit_button("💾 Save station details", type="primary"):
                if not vals["name"].strip():
                    st.error("Station name is required.")
                else:
                    db.set_config("station", vals)
                    db.audit("station_updated")
                    st.toast("Saved", icon="✅")
                    st.rerun()
        if role == "admin":
            _logo_panel()

    with T[1]:
        st.caption("Two fuel products are supported (MS and HSD). Price here is the base price used until a dated "
                   "row exists in Fuel Prices; dealer margins live in Fuel Prices & Margins.")
        ui.crud(key="prod", label="product", collection="products", rows=m["products"], add=False,
                fields=[dict(key="name", label="Product name", type="text"),
                        dict(key="price", label="Base selling price ₹/L", type="number", step=0.01),
                        dict(key="cost", label="Cost ₹/L", type="number", step=0.01),
                        dict(key="tanks", label="Tank(s)", type="text")],
                columns=[("Code", lambda r: r.get("code")), ("Product", lambda r: r.get("name")),
                         ("Price ₹/L", lambda r: num(r.get("price")), "d2"), ("Cost ₹/L", lambda r: num(r.get("cost")), "d2"),
                         ("Margin ₹/L", lambda r: round(num(r.get("price")) - num(r.get("cost")), 2), "d2"),
                         ("Tanks", lambda r: r.get("tanks"))])

    with T[2]:
        ui.crud(key="noz", label="nozzle", add_label="➕ Add nozzle", collection="nozzles", rows=m["nozzles"],
                defaults={"product": "MS"},
                fields=[dict(key="dispenser", label="Dispenser (e.g. M1)", type="text"),
                        dict(key="nozzle", label="Nozzle (e.g. N1)", type="text"),
                        dict(key="product", label="Product", type="select", options=["MS", "HSD"])],
                validate=lambda v, ex: "Dispenser and nozzle are required." if not (v["dispenser"].strip() and v["nozzle"].strip()) else None,
                columns=[("Dispenser", lambda r: r.get("dispenser")), ("Nozzle", lambda r: r.get("nozzle")),
                         ("Product", lambda r: r.get("product"))])

    with T[3]:
        ui.crud(key="staff", label="staff member", add_label="➕ Add staff", collection="staff", rows=m["staff"],
                defaults={"role": "Pump Boy", "status": "Active"},
                fields=[dict(key="name", label="Name", type="text", wide=True),
                        dict(key="role", label="Role", type="text"),
                        dict(key="salary", label="Monthly salary ₹", type="number"),
                        dict(key="phone", label="Phone", type="text"),
                        dict(key="status", label="Status", type="select", options=["Active", "Left"])],
                validate=lambda v, ex: "Name is required." if not v["name"].strip() else None,
                columns=[("Name", lambda r: r.get("name")), ("Role", lambda r: r.get("role")),
                         ("Salary ₹", lambda r: num(r.get("salary")), "money"), ("Phone", lambda r: r.get("phone")),
                         ("Status", lambda r: "🟢 Active" if r.get("status") == "Active" else "⚪ Left")])

    with T[4]:
        ui.crud(key="cust", label="customer", add_label="➕ Add customer", collection="customers", rows=m["customers"],
                defaults={"type": "Regular"},
                fields=[dict(key="name", label="Customer name", type="text", wide=True),
                        dict(key="type", label="Type", type="text"),
                        dict(key="opening", label="Opening balance ₹", type="number", min=None),
                        dict(key="limit", label="Credit limit ₹ (0 = none)", type="number"),
                        dict(key="phone", label="Phone", type="text")],
                validate=lambda v, ex: "Name is required." if not v["name"].strip() else None,
                columns=[("Name", lambda r: r.get("name")), ("Type", lambda r: r.get("type")),
                         ("Opening ₹", lambda r: num(r.get("opening")), "money"),
                         ("Limit ₹", lambda r: num(r.get("limit")), "money"), ("Phone", lambda r: r.get("phone"))])

    with T[5]:
        with st.form("cat_form"):
            txt = st.text_area("Expense categories (one per line)", value="\n".join(m["categories"]), height=260)
            if st.form_submit_button("💾 Save categories", type="primary"):
                items = [x.strip()[:60] for x in txt.splitlines() if x.strip()]
                if not items:
                    st.error("Keep at least one category.")
                else:
                    db.set_config("expense_categories", {"items": items}, merge=False)
                    st.toast("Saved", icon="✅")
                    st.rerun()

    with T[6]:
        with st.form("pay_form"):
            p = m["payroll"]
            c = st.columns(3)
            sd = c[0].number_input("Standard days / month", min_value=1.0, value=float(p["standardDays"]))
            ot = c[1].number_input("OT rate ₹/hour", min_value=0.0, value=float(p["otRate"]))
            hr = c[2].number_input("Working hours / day", min_value=1.0, value=float(p["hoursPerDay"]))
            if st.form_submit_button("💾 Save payroll settings", type="primary"):
                db.set_config("settings", {"payroll": {"standardDays": sd, "otRate": ot, "hoursPerDay": hr}})
                st.toast("Saved", icon="✅")
                st.rerun()

    if role == "admin":
        with T[7]:
            st.caption("Your live data is stored in Firebase. Download a JSON copy for safekeeping. "
                       "Login accounts and password hashes are never included.")
            cols = ["products", "nozzles", "staff", "customers", "oils", "compliance", "price_log", "fuel_margins",
                    "daily_sales", "credit", "oil_sales", "oil_purchases", "attendance", "advances", "fuel_stock",
                    "fuel_purchases", "expenses", "tanker", "cash_bank", "tanks", "tank_dips", "loads"]
            if st.button("Prepare backup file", key="bk_prep"):
                dump = {c: db.list_docs(c) for c in cols}
                dump["app_config"] = {n: db.get_config(n) for n in
                                      ("station", "settings", "expense_categories", "permissions", "branding")}
                dump["_meta"] = {"firm_id": db.current_firm_id(), "exported_at": util.now_utc_iso()}
                st.session_state["bk_blob"] = (db.current_firm_id(), json.dumps(dump, indent=1, default=str))
                db.audit("backup_exported")
            blob = st.session_state.get("bk_blob")
            if blob and blob[0] == db.current_firm_id():
                st.download_button("⬇ Download backup (JSON)", blob[1], on_click="ignore",
                                   file_name=f"afs_backup_{db.current_firm_id()}_{util.today_iso()}.json",
                                   mime="application/json")


def _logo_panel():
    st.divider()
    st.markdown("**Firm logo** — shown in the top bar and sidebar for everyone in this firm.")
    cur = db.get_config("branding", {})
    c1, c2 = st.columns([1, 3])
    logo = ui.logo_bytes(cur)
    if logo:
        c1.image(logo, width=96)
    else:
        c1.caption("No logo yet")
    ver = st.session_state.get("logo_ver", 0)
    up = c2.file_uploader("Upload PNG / JPG / WEBP (max 2 MB, resized to 256 px)",
                          type=["png", "jpg", "jpeg", "webp"], key=f"logo_up_{ver}")
    b1, b2, _ = c2.columns([1, 1, 2])
    if b1.button("💾 Save logo", type="primary", disabled=up is None, key="logo_save"):
        try:
            rec = branding.process_logo(up.getvalue())
        except ValueError as e:
            st.error(str(e))
        else:
            db.set_config("branding", rec, merge=False)
            db.audit("logo_updated", f"{rec['w']}x{rec['h']}")
            st.session_state["logo_ver"] = ver + 1
            st.toast("Logo saved", icon="✅")
            st.rerun()
    if logo and b2.button("Remove logo", key="logo_rm"):
        db.set_config("branding", {}, merge=False)
        db.audit("logo_removed")
        st.rerun()
