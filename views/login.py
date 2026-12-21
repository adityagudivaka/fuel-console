"""Login and first-run (super admin) setup screens."""
import hmac

import streamlit as st

from core import auth, bootstrap


def _brand(sub):
    st.markdown('<div class="afs-login"><div class="logo">⛽</div></div>'
                "<h2 style='text-align:center;margin:0'>Fuel Station Operations Console</h2>"
                f"<p class='afs-muted' style='text-align:center;margin-top:2px'>{sub}</p>",
                unsafe_allow_html=True)


def login_screen():
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid:
        _brand("Please sign in")
        with st.form("login_form"):
            u = st.text_input("Username", max_chars=32, autocomplete="username")
            p = st.text_input("Password", type="password", max_chars=64, autocomplete="current-password")
            remember = st.checkbox("Keep me signed in for 7 days",
                                   help="Leave unticked on shared or public computers.")
            go = st.form_submit_button("Sign in", type="primary", width="stretch")
        if go:
            ok, msg = auth.login(u, p, remember)
            if ok:
                st.rerun()
            else:
                st.error(msg)
        st.caption("Forgot your password? Ask your firm's admin to reset it.")


def setup_screen():
    _, mid, _ = st.columns([1, 1.6, 1])
    with mid:
        _brand("First-time platform setup")
        st.info("No platform administrator exists yet. Create the **Super Admin** login. "
                "You need the one-time **setup key** stored in the app secrets (`[app] setup_key`). "
                "Firms and their admins are created after you sign in.", icon="🛠️")
        expected = str(st.secrets.get("app", {}).get("setup_key", ""))
        if len(expected) < 12 or expected.startswith("CHANGE-ME"):
            st.error("Set a strong `setup_key` (12+ characters) in the app secrets, then reload this page.")
            return
        with st.form("setup_form"):
            key = st.text_input("Setup key", type="password")
            c1, c2 = st.columns(2)
            uname = c1.text_input("Super admin username", max_chars=32)
            name = c2.text_input("Your name", max_chars=60)
            p1 = c1.text_input("Password (8–64 chars)", type="password", max_chars=64)
            p2 = c2.text_input("Repeat password", type="password", max_chars=64)
            go = st.form_submit_button("Create super admin", type="primary")
        if go:
            tries = st.session_state.get("setup_tries", 0) + 1
            st.session_state["setup_tries"] = tries
            if tries > 8:
                st.error("Too many attempts. Reload the page later.")
            elif not hmac.compare_digest(key.encode(), expected.encode()):
                st.error("Wrong setup key.")
            elif p1 != p2:
                st.error("Passwords do not match.")
            else:
                err = bootstrap.setup_super_admin(uname, name, p1)
                if err:
                    st.error(err)
                else:
                    st.success("Setup complete — please sign in.")
                    st.rerun()
