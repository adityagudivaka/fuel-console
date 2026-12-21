"""Access Control (admin only) — choose which pages each role can see."""
import pandas as pd
import streamlit as st

from core import auth, config, data, db, ui


def render():
    if auth.current_user().get("role") != "admin":
        st.error("Admins only.")
        return
    m = data.master()
    ui.header("Access Control", "Choose which pages each role can see", m["station"].get("name", ""))
    st.info("Admins always see everything. Users & Logins and Access Control are admin-only and cannot be delegated.",
            icon="🔐")
    perms = auth.permissions()
    labels = {p["id"]: f"{p['icon']} {p['label']}" for p in config.PAGES if p["id"] in config.ASSIGNABLE}
    new = {}
    for role in ("manager", "pump_boy"):
        with st.container(border=True):
            st.markdown(f"### {config.ROLE_LABELS[role]}")
            pages = st.multiselect("Pages this role can open", config.ASSIGNABLE, default=perms[role]["pages"],
                                   format_func=lambda x: labels[x], key=f"perm_pages_{role}")
            cd = st.checkbox("Allow deleting records", value=perms[role]["can_delete"], key=f"perm_del_{role}")
            new[role] = {"pages": pages, "can_delete": cd}
            if role == "pump_boy" and "sales" not in pages:
                st.warning("Pump boys need “Daily Sales” to enter their settlements.")
    if st.button("💾 Save access rules", type="primary"):
        db.set_config("permissions", new, merge=False)
        db.audit("permissions_changed", str({r: v["pages"] for r, v in new.items()}))
        st.toast("Access rules saved — they apply on each user's next click.", icon="✅")
        st.rerun()

    st.markdown("#### Current matrix")
    rows = []
    for pid in config.ASSIGNABLE:
        rows.append({"Page": labels[pid], "Admin": "✅",
                     "Manager": "✅" if pid in perms["manager"]["pages"] else "—",
                     "Pump boy": "✅" if pid in perms["pump_boy"]["pages"] else "—"})
    for p in config.PAGES:
        if p.get("admin_only"):
            rows.append({"Page": f"{p['icon']} {p['label']}", "Admin": "✅", "Manager": "🔒", "Pump boy": "🔒"})
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

    st.markdown("#### Recent security events")
    ev = db.client().collection("audit_log").order_by("ts", direction="DESCENDING").limit(25).stream()
    log = [e.to_dict() for e in ev]
    if log:
        st.dataframe(pd.DataFrame([{"When (UTC)": l.get("ts", "")[:19].replace("T", " "), "User": l.get("actor"),
                                    "Action": l.get("action"), "Detail": l.get("detail")} for l in log]),
                     hide_index=True, use_container_width=True)
