"""Users & Logins.

* Firm admin  → logins of their OWN firm only (admin / manager / pump boy).
* Super admin → "All Logins": every login on the platform; creates firm admins and other
  super admins; can reset, disable or delete any login.
Every action is re-authorised on the server in core.auth (can_manage).
"""
import pandas as pd
import streamlit as st

from core import auth, config, data, db, ui


def _fmt_ts(s):
    return (s or "—")[:16].replace("T", " ")


def render():
    me = auth.current_user()
    role = me.get("role")
    if role not in ("admin", config.SUPER_ADMIN):
        st.error("Admins only.")
        return
    is_super = role == config.SUPER_ADMIN
    if is_super:
        ui.header("All Logins", "Every login on the platform — create firm admins, reset, disable or delete")
        firms = {f["id"]: f.get("name", f["id"]) for f in db.list_firms()}
        staff_names = {}
    else:
        m = data.master()
        ui.header("Users & Logins", "Create logins for managers and pump boys of your firm")
        firms = {}
        staff_names = {s["id"]: s.get("name", s["id"]) for s in m["staff"]}

    users = auth.list_users()
    rows = [{
        "Username": u["username"], "Name": u.get("name"),
        **({"Firm": firms.get(u.get("firm_id"), u.get("firm_id") or "— platform —")} if is_super else {}),
        "Role": config.ROLE_LABELS.get(u.get("role"), u.get("role")),
        **({} if is_super else {"Linked staff": staff_names.get(u.get("staff_id"), "—")}),
        "Status": "🟢 Active" if u.get("active", True) else "⚪ Disabled",
        "Last login": _fmt_ts(u.get("last_login"))} for u in users]
    df = pd.DataFrame(rows)
    st.dataframe(df, hide_index=True, width="stretch")
    ui.export_buttons("users_exp", "Logins", df)

    t_new, t_edit = st.tabs(["➕ Create login", "✏️ Edit / reset / delete"])
    with t_new:
        _create_form(is_super, firms, staff_names)
    with t_edit:
        _edit_panel(me, is_super, users, firms, staff_names)


def _create_form(is_super, firms, staff_names):
    if is_super:
        st.caption("The super admin creates each firm's **admin** (or another super admin). "
                   "Firm admins then create their own managers and pump boys.")
        if not firms:
            st.info("Create a firm first (Firms page).", icon="🏢")
    with st.form("new_user", clear_on_submit=False):
        c1, c2 = st.columns(2)
        uname = c1.text_input("Username", max_chars=32, help="lowercase letters, digits, . _ -")
        name = c2.text_input("Display name", max_chars=60)
        firm_id, staff_id = None, None
        if is_super:
            role = c1.selectbox("Role", ["admin", config.SUPER_ADMIN],
                                format_func=lambda r: config.ROLE_LABELS[r])
            firm_id = c2.selectbox("Firm (for firm admins)", list(firms) or [None],
                                   format_func=lambda f: firms.get(f, "—"))
        else:
            role = c1.selectbox("Role", ["manager", "pump_boy", "admin"],
                                format_func=lambda r: config.ROLE_LABELS[r])
            staff_id = c2.selectbox("Linked staff record (required for pump boy)", [None] + list(staff_names),
                                    format_func=lambda x: "—" if x is None else staff_names[x])
        pw = c1.text_input("Temporary password", type="password", max_chars=64)
        pw2 = c2.text_input("Repeat password", type="password", max_chars=64)
        go = st.form_submit_button("Create login", type="primary")
    if go:
        if pw != pw2:
            st.error("Passwords do not match.")
            return
        err = auth.create_user(uname, name, role, pw,
                               staff_id=staff_id if role == "pump_boy" else None, firm_id=firm_id)
        if err:
            st.error(err)
        else:
            st.toast("Login created", icon="✅")
            st.rerun()


def _edit_panel(me, is_super, users, firms, staff_names):
    if not users:
        ui.empty("No logins yet.")
        return
    label = {u["username"]: f"{u['username']} — {u.get('name', '')}"
             + (f" ({firms.get(u.get('firm_id'), 'platform')})" if is_super else "") for u in users}
    pick = st.selectbox("Login", list(label), format_func=lambda x: label[x], key="usr_pick")
    u = next((x for x in users if x["username"] == pick), None)
    if not u:
        return
    urole = u.get("role", "pump_boy")
    with st.form(f"edit_user_{pick}"):
        c1, c2 = st.columns(2)
        name = c1.text_input("Display name", value=u.get("name", ""), max_chars=60)
        if is_super or urole == config.SUPER_ADMIN:
            # the super admin does not re-role firm staff; that is the firm admin's call
            c2.text_input("Role", value=config.ROLE_LABELS.get(urole, urole), disabled=True)
            new_role, staff_id = urole, u.get("staff_id")
        else:
            roles = list(config.FIRM_ROLES)
            new_role = c2.selectbox("Role", roles, index=roles.index(urole) if urole in roles else 0,
                                    format_func=lambda r: config.ROLE_LABELS.get(r, r))
            opts = [None] + list(staff_names)
            cur = u.get("staff_id") if u.get("staff_id") in staff_names else None
            staff_id = c1.selectbox("Linked staff", opts, index=opts.index(cur),
                                    format_func=lambda x: "—" if x is None else staff_names[x])
        active = c2.checkbox("Account active", value=u.get("active", True))
        save = st.form_submit_button("💾 Save changes", type="primary")
    if save:
        err = auth.update_user(pick, name=name, role=new_role, staff_id=staff_id, active=active)
        if err:
            st.error(err)
        else:
            st.toast("Saved", icon="✅")
            st.rerun()

    with st.form(f"pw_user_{pick}"):
        st.markdown("**Reset password** (signs the user out everywhere)")
        c1, c2 = st.columns(2)
        p1 = c1.text_input("New password", type="password", max_chars=64)
        p2 = c2.text_input("Repeat", type="password", max_chars=64)
        reset = st.form_submit_button("Reset password")
    if reset:
        if p1 != p2:
            st.error("Passwords do not match.")
        else:
            err = auth.set_password(pick, p1)
            if err:
                st.error(err)
            else:
                st.success("Password updated.")

    if pick != me.get("username"):
        with st.form(f"del_user_{pick}"):
            st.markdown("**Delete login** — permanent. Business records they entered are kept.")
            ok = st.checkbox(f"Yes, delete “{pick}”")
            delete = st.form_submit_button("🗑 Delete login")
        if delete:
            if not ok:
                st.warning("Tick the confirmation first.")
            else:
                err = auth.delete_user(pick)
                if err:
                    st.error(err)
                else:
                    st.toast("Login deleted", icon="🗑")
                    st.rerun()
