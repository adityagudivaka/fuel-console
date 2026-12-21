"""Aditya Filling Station — Operations Console (Streamlit + Firebase).

Entry point.  Run locally:   streamlit run app.py
Pages are NOT in a /pages folder on purpose: navigation is built per-user from
the role permissions, and every page re-checks access on the server.
"""
import importlib

import streamlit as st

st.set_page_config(page_title="Aditya Filling Station", page_icon="⛽", layout="wide",
                   initial_sidebar_state="auto")

from core import auth, config, db, ui  # noqa: E402
from views import login  # noqa: E402

ui.inject_css()

# ---- database connection -------------------------------------------------
try:
    db.client()
except Exception:  # never show internals to end users
    st.error("Cannot connect to the database. Check the Firebase secrets in the app settings.")
    st.stop()

# ---- gate: login / first-run setup --------------------------------------
if not auth.is_logged_in():
    if auth.needs_setup():
        login.setup_screen()
    else:
        login.login_screen()
    st.stop()

auth.touch()
user = auth.current_user()
role = user["role"]
allowed = auth.allowed_pages(role)


def _make_page(page):
    def _run():
        if auth.require_page(page["id"]):
            importlib.import_module(f"views.{page['id']}").render()
    _run.__name__ = f"page_{page['id']}"
    return _run


# Pump boys land on Daily Sales; everyone else on the first allowed page.
landing = "sales" if role == "pump_boy" and "sales" in allowed else None
sections = {}
for group in config.GROUPS:
    items = []
    for p in config.PAGES:
        if p["group"] == group and p["id"] in allowed:
            items.append(st.Page(_make_page(p), title=p["label"], icon=p["icon"], url_path=p["id"],
                                 default=(p["id"] == landing) if landing else False))
    if items:
        sections[group] = items

if not sections:
    st.warning("No pages are enabled for your role yet. Please contact the admin.")
    if st.sidebar.button("Sign out"):
        auth.logout()
        st.rerun()
    st.stop()

nav = st.navigation(sections)

with st.sidebar:
    st.divider()
    st.markdown(f"👤 **{user['name']}**  \n`{config.ROLE_LABELS.get(role, role)}`")
    if st.button("Sign out", use_container_width=True):
        auth.logout()
        st.rerun()

nav.run()
