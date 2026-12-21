"""Firms (super admin only) — add, suspend / re-activate and delete firms."""
import pandas as pd
import streamlit as st

from core import auth, bootstrap, config, db, ui


def render():
    if auth.current_user().get("role") != config.SUPER_ADMIN:
        st.error("Super admin only.")
        return
    ui.header("Firms", "Each firm's data is stored separately under firms/{firm id}/…")
    firms = db.list_firms()
    users = auth.list_users()
    counts = {}
    for u in users:
        counts[u.get("firm_id")] = counts.get(u.get("firm_id"), 0) + 1
    ui.kpis([("Firms", str(len(firms)), "registered"),
             ("Active", str(sum(1 for f in firms if f.get("active", True))), "can sign in", "good"),
             ("Suspended", str(sum(1 for f in firms if not f.get("active", True))), "blocked",
              "warn" if any(not f.get("active", True) for f in firms) else ""),
             ("Logins", str(len(users)), "all firms + platform")])
    if firms:
        df = pd.DataFrame([{"Firm id": f["id"], "Name": f.get("name"), "Short": f.get("short"),
                            "OMC": f.get("omc"), "Status": "🟢 Active" if f.get("active", True) else "⛔ Suspended",
                            "Logins": counts.get(f["id"], 0),
                            "Created": str(f.get("created_at", ""))[:10]} for f in firms])
        st.dataframe(df, hide_index=True, width="stretch")
        ui.export_buttons("firms_exp", "Firms", df)
    else:
        ui.empty("No firms yet — add the first one below.")

    t_add, t_manage, t_audit = st.tabs(["➕ Add firm", "⚙️ Suspend / delete", "📜 Platform audit"])
    with t_add:
        with st.form("new_firm"):
            c1, c2 = st.columns(2)
            name = c1.text_input("Firm name", max_chars=80, placeholder="Pradyumna Filling Station")
            fid = c2.text_input("Firm id (permanent)", max_chars=30, placeholder="pradyumna-fs",
                                help="3–30 chars: lowercase letters, digits, dashes. Cannot be changed later.")
            short = c1.text_input("Short name", max_chars=12, placeholder="PFS")
            omc = c2.selectbox("Oil company", ["IOCL", "BPCL", "HPCL", "Nayara", "Jio-bp", "Shell", "Other"])
            st.markdown("**First admin login for this firm**")
            a1, a2 = st.columns(2)
            au = a1.text_input("Admin username", max_chars=32)
            an = a2.text_input("Admin name", max_chars=60)
            p1 = a1.text_input("Temporary password", type="password", max_chars=64)
            p2 = a2.text_input("Repeat password", type="password", max_chars=64)
            sample = st.checkbox("Also load sample staff, customers and engine oils (demo data)")
            go = st.form_submit_button("Create firm", type="primary")
        if go:
            if p1 != p2:
                st.error("Passwords do not match.")
            else:
                with st.spinner("Creating firm and loading master data…"):
                    err = bootstrap.create_firm(fid, name, short, omc, au, an, p1, sample)
                if err:
                    st.error(err)
                else:
                    st.success(f"Firm “{name}” created. Give the admin login '{au.strip().lower()}' to the owner.")
                    st.rerun()

    with t_manage:
        if not firms:
            ui.empty("No firms.")
        else:
            names = {f["id"]: f"{f.get('name')} ({f['id']})" for f in firms}
            pick = st.selectbox("Firm", list(names), format_func=lambda x: names[x], key="firm_pick")
            f = next(x for x in firms if x["id"] == pick)
            active = f.get("active", True)
            if active:
                st.caption("Suspending blocks every login of this firm immediately (open sessions are revoked).")
                if st.button("⛔ Suspend firm", key=f"susp_{pick}"):
                    _done(bootstrap.set_firm_active(pick, False), "Firm suspended")
            else:
                if st.button("✅ Re-activate firm", key=f"act_{pick}", type="primary"):
                    _done(bootstrap.set_firm_active(pick, True), "Firm re-activated")
                with st.container(border=True):
                    st.markdown("**Delete firm permanently** — removes ALL of its data and logins. "
                                "Download a backup first (the firm admin can do this from Setup → Backup).")
                    with st.form(f"del_firm_{pick}"):
                        txt = st.text_input(f"Type the firm id “{pick}” to confirm")
                        go = st.form_submit_button("🗑 Delete firm and all its data")
                    if go:
                        with st.spinner("Deleting…"):
                            _done(bootstrap.delete_firm(pick, txt), "Firm deleted")

    with t_audit:
        log = db.recent_platform_audit(60)
        if log:
            df = pd.DataFrame([{"When (UTC)": str(x.get("ts", ""))[:19].replace("T", " "), "Firm": x.get("firm_id"),
                                "User": x.get("actor"), "Action": x.get("action"), "Detail": x.get("detail")}
                               for x in log])
            st.dataframe(df, hide_index=True, width="stretch")
            ui.export_buttons("paudit_exp", "Platform audit", df)
        else:
            ui.empty("No platform events yet.")


def _done(err, msg):
    if err:
        st.error(err)
    else:
        st.toast(msg, icon="✅")
        st.rerun()
