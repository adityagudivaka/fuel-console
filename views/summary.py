"""Daily Summary — one-day summary to share on WhatsApp or e-mail (and recipients for the 9 pm auto-send)."""
from datetime import timedelta

import streamlit as st

from core import auth, data, db, summary, ui, util

MAX_MANUAL_EMAILS = 5  # per browser session — prevents accidental mail floods


def _smtp():
    try:
        cfg = dict(st.secrets["smtp"])
    except (KeyError, FileNotFoundError):
        return None
    need = ("host", "username", "password", "from_email")
    return cfg if all(cfg.get(k) for k in need) else None


def render():
    m = data.master()
    user = auth.current_user()
    firm = db.current_firm()
    ui.header("Daily Summary", "Share a day's sales and cash summary on WhatsApp or e-mail",
              m["station"].get("name", ""))
    today = util.today()
    d = st.date_input("Day", value=today, max_value=today, min_value=today - timedelta(days=400), key="sum_day")
    f = summary.collect(summary.SessionReader(), d.isoformat())
    msg = summary.text(firm.get("name", ""), f)
    notify = db.get_config("notify", {})
    emails, _ = summary.parse_list(notify.get("emails", ""), "email")
    phones, _ = summary.parse_list(notify.get("phones", ""), "phone")

    left, right = st.columns([3, 2])
    with left:
        body = st.text_area("Summary (you can edit before sending)", value=msg, height=430)
    with right:
        st.markdown("**📱 WhatsApp**")
        st.caption("Opens WhatsApp with the text filled in — you press Send.")
        if phones:
            for p in phones[:6]:
                st.link_button(f"Send to {p}", summary.wa_link(body, p), width="stretch")
        st.link_button("Choose a chat…", summary.wa_link(body), width="stretch")

        st.markdown("**✉️ E-mail**")
        smtp = _smtp()
        if not smtp:
            st.caption("E-mail is not configured. The platform owner adds an `[smtp]` section to the app secrets.")
        elif not emails:
            st.caption("No e-mail recipients yet — the admin adds them below.")
        else:
            st.caption("To: " + ", ".join(emails))
            sent = st.session_state.get("_sum_sent", 0)
            if st.button("Send e-mail now", type="primary", disabled=sent >= MAX_MANUAL_EMAILS, key="sum_send"):
                try:
                    summary.send_email(smtp, emails, f"{firm.get('name', '')} — daily summary {d}", body)
                except Exception as e:  # noqa: BLE001 — show the SMTP error class, never credentials
                    st.error(f"Could not send: {type(e).__name__}. Check the SMTP settings.")
                else:
                    st.session_state["_sum_sent"] = sent + 1
                    db.audit("summary_emailed", f"{d} to {len(emails)} recipient(s)")
                    st.success("Sent.")
        ui.export_buttons("sum_exp", f"Daily summary {d}", {"Summary": _as_df(body)})

    if user.get("role") == "admin":
        with st.expander("⚙️ Recipients & automatic sending (admin)"):
            with st.form("notify_form"):
                em = st.text_area("E-mail recipients (comma or one per line)", value=notify.get("emails", ""),
                                  max_chars=1000)
                ph = st.text_area("WhatsApp numbers (with country code, e.g. +9198xxxxxxxx)",
                                  value=notify.get("phones", ""), max_chars=500)
                c1, c2 = st.columns(2)
                auto_e = c1.checkbox("Auto-send e-mail every evening", value=bool(notify.get("auto_email")))
                auto_w = c2.checkbox("Auto-send WhatsApp every evening (needs WhatsApp Cloud API)",
                                     value=bool(notify.get("auto_whatsapp")))
                if st.form_submit_button("💾 Save", type="primary"):
                    ok_e, bad_e = summary.parse_list(em, "email")
                    ok_p, bad_p = summary.parse_list(ph, "phone")
                    if bad_e or bad_p:
                        st.error("Not valid: " + ", ".join(bad_e + bad_p))
                    else:
                        db.set_config("notify", {"emails": ", ".join(ok_e), "phones": ", ".join(ok_p),
                                                 "auto_email": auto_e, "auto_whatsapp": auto_w}, merge=False)
                        db.audit("notify_updated", f"{len(ok_e)} e-mail, {len(ok_p)} phone")
                        st.toast("Saved", icon="✅")
                        st.rerun()
            st.caption("Automatic sending runs from the scheduled job described in README → Daily summary.")


def _as_df(body):
    import pandas as pd
    return pd.DataFrame({"Daily summary": [l.replace("*", "") for l in body.splitlines()]})
