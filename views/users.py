"""Users & Logins (admin only)."""
import pandas as pd
import streamlit as st

from core import auth, config, data, db, ui


def render():
    me = auth.current_user()
    if me.get("role") != "admin":
        st.error("Admins only.")
        return
    m = data.master()
    ui.header("Users & Logins", "Create logins for managers and pump boys", m["station"].get("name", ""))
    users = auth.list_users()
    staff_names = {s["id"]: s["name"] for s in m["staff"]}

    st.dataframe(pd.DataFrame([{
        "Username": u["username"], "Name": u.get("name"), "Role": config.ROLE_LABELS.get(u.get("role"), u.get("role")),
        "Linked staff": staff_names.get(u.get("staff_id"), "—"),
        "Status": "🟢 Active" if u.get("active", True) else "⚪ Disabled",
        "Last login": (u.get("last_login") or "—")[:16].replace("T", " ")} for u in users]),
        hide_index=True, use_container_width=True)

    t_new, t_edit = st.tabs(["➕ Create login", "✏️ Edit / reset password"])
    with t_new:
        with st.form("new_user"):
            c1, c2 = st.columns(2)
            uname = c1.text_input("Username", max_chars=32, help="lowercase letters, digits, . _ -")
            name = c2.text_input("Display name", max_chars=60)
            role = c1.selectbox("Role", ["manager", "pump_boy", "admin"], format_func=lambda r: config.ROLE_LABELS[r])
            staff_id = c2.selectbox("Linked staff record (required for pump boy)", [None] + list(staff_names),
                                    format_func=lambda x: "—" if x is None else staff_names[x])
            pw = c1.text_input("Temporary password", type="password", max_chars=64)
            pw2 = c2.text_input("Repeat password", type="password", max_chars=64)
            if st.form_submit_button("Create login", type="primary"):
                if pw != pw2:
                    st.error("Passwords do not match.")
                else:
                    err = auth.create_user(uname, name, role, pw, staff_id if role == "pump_boy" else None)
                    if err:
                        st.error(err)
                    else:
                        st.toast("Login created", icon="✅")
                        st.rerun()
    with t_edit:
        pick = st.selectbox("User", [u["username"] for u in users], key="usr_pick")
        u = next((x for x in users if x["username"] == pick), None)
        if u:
            admins = [x for x in users if x.get("role") == "admin" and x.get("active", True)]
            with st.form(f"edit_user_{pick}"):
                c1, c2 = st.columns(2)
                name = c1.text_input("Display name", value=u.get("name", ""), max_chars=60)
                role = c2.selectbox("Role", config.ROLES, index=config.ROLES.index(u.get("role", "pump_boy")),
                                    format_func=lambda r: config.ROLE_LABELS[r])
                opts = [None] + list(staff_names)
                cur = u.get("staff_id") if u.get("staff_id") in staff_names else None
                staff_id = c1.selectbox("Linked staff", opts, index=opts.index(cur),
                                        format_func=lambda x: "—" if x is None else staff_names[x])
                active = c2.checkbox("Account active", value=u.get("active", True))
                if st.form_submit_button("💾 Save changes", type="primary"):
                    last_admin = u.get("role") == "admin" and len(admins) == 1 and admins[0]["username"] == pick
                    if last_admin and (role != "admin" or not active):
                        st.error("You cannot demote or disable the only active admin.")
                    elif pick == me["username"] and not active:
                        st.error("You cannot disable your own account.")
                    elif role == "pump_boy" and not staff_id:
                        st.error("Link a staff record for pump-boy logins.")
                    else:
                        db.update_doc("users", pick, {"name": name.strip()[:60], "role": role,
                                                      "staff_id": staff_id if role == "pump_boy" else None,
                                                      "active": active})
                        db.audit("user_updated", f"{pick} role={role} active={active}")
                        st.toast("Saved", icon="✅")
                        st.rerun()
            with st.form(f"pw_user_{pick}"):
                st.markdown("**Reset password**")
                c1, c2 = st.columns(2)
                p1 = c1.text_input("New password", type="password", max_chars=64)
                p2 = c2.text_input("Repeat", type="password", max_chars=64)
                if st.form_submit_button("Reset password"):
                    if p1 != p2:
                        st.error("Passwords do not match.")
                    else:
                        err = auth.set_password(pick, p1)
                        st.error(err) if err else st.success("Password updated.")
