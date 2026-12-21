"""Scheduled daily summary — e-mails / WhatsApps each active firm's summary to that firm's own recipients.

This is a TRUSTED server-side job (not part of the web app). It is the only code that reads
firms by explicit id, because there is no signed-in user. Each firm's summary is built only
from `firms/{firm_id}/...` and sent only to the recipients saved in that same firm's
`app_config/notify`, so data never crosses firms.

Environment variables
  FIREBASE_SERVICE_ACCOUNT   service-account JSON (the same key as [firebase] in secrets)
  SMTP_HOST SMTP_PORT SMTP_USERNAME SMTP_PASSWORD SMTP_FROM_EMAIL [SMTP_FROM_NAME]   (e-mail)
  WA_TOKEN WA_PHONE_NUMBER_ID [WA_TEMPLATE] [WA_LANG]                                (WhatsApp Cloud API)
  SUMMARY_DATE   optional ISO date (default: today in Asia/Kolkata)
  DRY_RUN=1      print instead of sending

Run:  python scripts/daily_summary.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import firebase_admin  # noqa: E402
from firebase_admin import credentials, firestore  # noqa: E402

from core import summary, util  # noqa: E402


def _client():
    raw = os.environ.get("FIREBASE_SERVICE_ACCOUNT", "")
    if not raw:
        sys.exit("FIREBASE_SERVICE_ACCOUNT is not set.")
    info = json.loads(raw)
    info["private_key"] = str(info.get("private_key", "")).replace("\\n", "\n")
    app = firebase_admin.initialize_app(credentials.Certificate(info))
    return firestore.client(app)


def _smtp():
    keys = dict(host="SMTP_HOST", port="SMTP_PORT", username="SMTP_USERNAME", password="SMTP_PASSWORD",
                from_email="SMTP_FROM_EMAIL", from_name="SMTP_FROM_NAME")
    cfg = {k: os.environ.get(v, "") for k, v in keys.items()}
    cfg["port"] = cfg["port"] or "465"
    cfg["from_name"] = cfg["from_name"] or "Fuel Station Console"
    return cfg if all(cfg[k] for k in ("host", "username", "password", "from_email")) else None


def _wa():
    if os.environ.get("WA_TOKEN") and os.environ.get("WA_PHONE_NUMBER_ID"):
        return {"token": os.environ["WA_TOKEN"], "phone_number_id": os.environ["WA_PHONE_NUMBER_ID"],
                "template": os.environ.get("WA_TEMPLATE", ""), "lang": os.environ.get("WA_LANG", "en")}
    return None


def run(c, day, smtp, wa, dry=False, out=print):
    failures = 0
    for snap in c.collection("firms").stream():
        firm = snap.to_dict() or {}
        fid = snap.id
        if not firm.get("active", True):
            continue
        reader = summary.FirmReader(c, fid)
        notify = reader.config("notify")
        emails, _ = summary.parse_list(notify.get("emails", ""), "email")
        phones, _ = summary.parse_list(notify.get("phones", ""), "phone")
        want_e = bool(notify.get("auto_email") and emails)
        want_w = bool(notify.get("auto_whatsapp") and phones)
        if not (want_e or want_w):
            continue
        body = summary.text(firm.get("name", fid), summary.collect(reader, day))
        try:
            if dry:
                out(f"--- {fid} -> e-mail {emails if want_e else []} WhatsApp {phones if want_w else []}\n{body}")
                continue
            if want_e:
                if smtp:
                    summary.send_email(smtp, emails, f"{firm.get('name', fid)} — daily summary {day}", body)
                    out(f"{fid}: e-mailed {len(emails)}")
                else:
                    out(f"{fid}: auto e-mail on but SMTP_* not configured")
            if want_w:
                if wa:
                    summary.send_whatsapp_cloud(wa, phones, body)
                    out(f"{fid}: WhatsApp sent to {len(phones)}")
                else:
                    out(f"{fid}: auto WhatsApp on but WA_* not configured")
        except Exception as e:  # noqa: BLE001 — keep going for the other firms
            failures += 1
            out(f"{fid}: FAILED {type(e).__name__}")
    return failures


def main():
    day = os.environ.get("SUMMARY_DATE") or util.today_iso()
    failures = run(_client(), day, _smtp(), _wa(), dry=os.environ.get("DRY_RUN") == "1")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
