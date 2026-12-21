"""Fuel Station Operations Console — multi-firm (Streamlit + Firebase Firestore).

Entry point.  Run locally:   streamlit run app.py
Pages are NOT in a /pages folder on purpose: navigation is built per-user from the role
permissions, and every page re-checks access on the server.
"""
import importlib

import streamlit as st

st.set_page_config(page_title="Fuel Station Console", page_icon="⛽", layout="wide",
                   initial_sidebar_state="auto")

from core import auth, config, db, ui  # noqa: E402
from views import login  # noqa: E402

ss = st.session_state

# ---- database connection -------------------------------------------------
try:
    db.client()
except Exception as exc:  # show only the error type (never secret values); full trace goes to the server log
    import logging
    logging.getLogger("afs").exception("Firestore client init failed")
    ui.inject_css(ui.active_theme())
    st.error("Cannot connect to the database. Check the Firebase secrets in the app settings.  \n"
             f"Reason: `{type(exc).__name__}`" + (" — the `[firebase]` section is missing."
                                                  if isinstance(exc, KeyError) else ""))
    st.stop()

# ---- resume a session from the browser cookie (once per connection) --------
if not auth.is_logged_in() and not ss.get("_restore_tried"):
    ss["_restore_tried"] = True
    auth.restore_from_cookie()

user = auth.current_user()
ui.inject_css(ui.active_theme(user.get("theme")))


def _flush_js():
    ui.run_js(ss.pop("_js", []))


# ---- gate: login / first-run setup --------------------------------------
if not auth.is_logged_in():
    _flush_js()
    if auth.needs_setup():
        login.setup_screen()
    else:
        login.login_screen()
    st.stop()

auth.touch()
user = auth.current_user()
role = user["role"]
is_super = role == config.SUPER_ADMIN
allowed = auth.allowed_pages(role)
registry = config.PLATFORM_PAGES if is_super else config.PAGES


def _make_page(page):
    module = page.get("module", page["id"])

    def _run():
        if auth.require_page(page["id"]):
            importlib.import_module(f"views.{module}").render()
    _run.__name__ = f"page_{page['id']}"
    return _run


# Pump boys land on Daily Sales; everyone else on the first allowed page.
landing = "sales" if role == "pump_boy" and "sales" in allowed else None
sections = {}
for p in registry:
    if p["id"] in allowed:
        sections.setdefault(p["group"], []).append(
            st.Page(_make_page(p), title=p["label"], icon=p["icon"], url_path=p["id"],
                    default=(p["id"] == landing) if landing else False))
order = ["Platform"] + config.GROUPS
sections = {g: sections[g] for g in order if g in sections}

# ---- theme: make Streamlit's theme follow the saved per-user preference -----
if ss.pop("_theme_sync", False) and user.get("theme") in ("light", "dark"):
    auth.queue_js(ui.theme_js(user["theme"], [p["id"] for p in registry]))


def _toggle_theme():
    pref = "dark" if ss.get("_dark") else "light"
    auth.set_theme(pref)
    auth.queue_js(ui.theme_js(pref, [p["id"] for p in registry]))


# ---- brand bar -------------------------------------------------------------
role_label = config.ROLE_LABELS.get(role, role)
if is_super:
    ui.brand_bar("Platform Administration", "All firms · logins · audit", user["name"], role_label)
else:
    firm = db.current_firm()
    station = db.get_config("station", {})
    branding = db.get_config("branding", {})
    omc = station.get("omc") or firm.get("omc", "")
    meta = " · ".join(x for x in (f"{omc} dealer" if omc else "", station.get("code", ""),
                                  station.get("address", "")) if x)
    ui.brand_bar(station.get("name") or firm.get("name", "My firm"), meta or "Operations console",
                 user["name"], role_label, branding)
    logo = ui.logo_bytes(branding)
    if logo:
        try:
            st.logo(logo, size="large")
        except Exception:
            pass

if not sections:
    st.warning("No pages are enabled for your role yet. Please contact your admin.")
    if st.sidebar.button("Sign out"):
        auth.logout()
        st.rerun()
    _flush_js()
    st.stop()

nav = st.navigation(sections)

with st.sidebar:
    st.divider()
    st.markdown(f"👤 **{user['name']}**  \n`{role_label}`")
    current = ui.active_theme(user.get("theme"))
    st.toggle("🌙 Dark theme", value=current == "dark", key="_dark", on_change=_toggle_theme)
    if st.button("Sign out", width="stretch"):
        auth.logout()
        st.rerun()

_flush_js()
nav.run()
