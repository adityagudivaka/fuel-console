# Fuel Station Operations Console (multi-firm, Streamlit + Firebase)

Back-office console for several independent petrol-pump firms, such as Aditya Filling Station,
Pradyumna Petroleum Products and Pradyumna Filling Station. Each firm's data is fully isolated.

* **Roles**
  * **Super Admin** (platform): firms and every login.
  * **Admin** (one firm): everything in that firm.
  * **Manager**, **Pump Boy**: only the pages the admin allows.
* **Pages**
  * Dashboard, Daily Summary (WhatsApp / e-mail), Daily Sales settlement.
  * Prices & Margins, Stock & Recon (tanks, daily dips tally, tanker loads/purchase log), Cash & Bank, Credit, Engine Oils, Expenses.
  * Attendance & Payroll, Compliance, Setup (incl. logo and backup), Users, Access Control.
* **Sessions:** stay signed in across a refresh (secure cookie session). **Excel / PDF export** on every report table.
* **Themes:** dark (navy + sunset orange) and light (white + orange + dark blue), switchable per user.

Docs: [`docs/WIREFRAME.md`](docs/WIREFRAME.md) · [`docs/DB_STRUCTURE.md`](docs/DB_STRUCTURE.md)

## Folder layout
```
app.py                  login gate → role-based navigation, brand bar, theme
core/                   db.py (firm-isolated Firestore) · auth.py · session.py (cookie sessions)
                        settlement.py (settlement consistency) · calc.py (formulas) · summary.py
                        export.py (Excel/PDF) · branding.py (logo) · bootstrap.py (firms) · ui.py · charts.py
views/                  one file per page
scripts/daily_summary.py + .github/workflows/daily_summary.yml   nightly WhatsApp / e-mail summary
tests/                  pytest: formulas, settlement planner, features, end-to-end UI (Streamlit AppTest + fake Firestore)
firestore.rules         deny-all for browsers (server-only access)
```

---

## Going live for 20–30 staff — step by step

### Which hosting?
| | Streamlit Community Cloud (free) | Google Cloud Run (≈ ₹0–800/month at this size) |
|---|---|---|
| Setup effort | lowest (10 min) | moderate (30–60 min) |
| Sleeps when unused | yes, after ~12 h idle; the first visitor waits ~30 s | no, if `min-instances=1` |
| Resources | ~1 GB RAM shared, best effort | you choose; SLA-backed |
| Custom domain | no (only `*.streamlit.app`) | yes |
| Repo | must be GitHub (private repos allowed) | any |

30 users with mostly form entry and small queries fit comfortably on Community Cloud. Start there and move
to Cloud Run if the sleep or the lack of a custom domain bothers you (steps in 3b). Firestore cost at this scale
is usually within the free daily quota (50k reads / 20k writes per day).

### 1 · Firebase / Firestore
1. <https://console.firebase.google.com> → **Add project** (Analytics not needed).
2. **Build → Firestore Database → Create database** → *Native / Production mode* → region **`asia-south1` (Mumbai)**. The region cannot be changed later.
3. **Rules** tab → paste `firestore.rules` (deny everything) → **Publish**. The app talks to Firestore only from the server, with the Admin SDK.
4. **Project settings → Service accounts → Generate new private key**. Treat this JSON file like a bank password and **never commit it**.
5. Recommended: **Google Cloud console → Firestore → Disaster recovery**. Turn on *point-in-time recovery* and a daily scheduled backup. Backups need the Blaze plan; cost is a few rupees.
6. Google Cloud console → **Billing → Budgets & alerts** → set a ₹500 budget alert so nothing surprises you.

### 2 · Code on GitHub (private repo)
```bash
git remote add origin https://github.com/<you>/<private-repo>.git
git push -u origin main
```
`.gitignore` already excludes `.streamlit/secrets.toml` and `*.json` key files.

### 3a · Deploy on Streamlit Community Cloud
1. <https://share.streamlit.io> → **Create app** → your repo, branch `main`, file `app.py`.
   **Advanced settings → Python 3.12**.
2. **Secrets** → paste `.streamlit/secrets.toml.example`, then fill it in from the JSON key. Keep the `\n` inside `private_key`.
   Set a long random `setup_key`. The `[smtp]` section is optional.
3. **Deploy**. In the app's **Settings → Sharing**, keep it *public*. The app has its own login, and staff
   do not have Streamlit accounts.

### 3b · (Alternative) Google Cloud Run
```bash
# once: install the gcloud CLI, then
gcloud run deploy fuel-console --source . --region asia-south1 \
  --min-instances 1 --max-instances 2 --memory 1Gi --session-affinity \
  --set-secrets /app/.streamlit/secrets.toml=fuel-console-secrets:latest
```
* Add a `Procfile` (or Dockerfile) that runs:
  ```
  streamlit run app.py --server.port $PORT --server.address 0.0.0.0
  ```
* Store `secrets.toml` in **Secret Manager** as `fuel-console-secrets`.
* `--session-affinity` is required: Streamlit keeps a websocket per user.
* Map a custom domain (e.g. `ops.adityafuels.in`) under **Cloud Run → Manage custom domains**. HTTPS is automatic.

### 4 · First run (platform owner)
1. Open the URL → **First-time platform setup** → enter the `setup_key` and create the **Super Admin** login.
2. Super Admin → **Firms** → add each firm (name, short id like `aditya-fs`, OMC) and its first **Admin** login.
   Each new firm gets its own master data (products, nozzles, staff, customers, oils, licences, opening margins).
3. Optionally rotate `setup_key` in the secrets to a new random value. It is never needed again.

### 5 · Each firm's admin
1. **Setup / Master Data**: correct the station details, nozzles, staff, customers and oils (set the oil **cost price** for the oil margin). Upload the **logo**.
2. **Fuel Prices & Margins**: add today's prices and check the margins.
3. **Users & Logins**: one login per person (don't share logins), so the audit log means something. Link each pump-boy login to his staff record.
4. **Access Control**: choose the manager and pump-boy pages (defaults: manager = all operational pages, pump boy = Daily Sales).
5. **Daily Summary**: enter the owner's e-mail and WhatsApp numbers, and tick the auto-send boxes if wanted.

### 6 · Nightly summary (optional)
Runs at **21:00 IST** from GitHub Actions (`.github/workflows/daily_summary.yml`). It also has a manual **Run workflow**
button with a date and a dry-run switch.
Repo → **Settings → Secrets and variables → Actions** → add:

| secret | value |
|---|---|
| `FIREBASE_SERVICE_ACCOUNT` | the whole service-account JSON (paste the file contents) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME` | e.g. Gmail `smtp.gmail.com`, `465`, plus an **App Password** |
| `WA_TOKEN`, `WA_PHONE_NUMBER_ID`, `WA_TEMPLATE` | only for automatic WhatsApp through the **Meta WhatsApp Cloud API** |

* Without the WhatsApp Cloud API, the Daily Summary page still offers one-tap **"Open in WhatsApp"** links (the user presses Send).
* Business-initiated automatic WhatsApp messages need a Meta-approved message **template**. Messages outside the 24-hour window are rejected otherwise.
* Each firm's summary goes only to the recipients saved in that firm. Suspended firms are skipped.

### 7 · Day-to-day operations
* **Backups:** Firestore scheduled backups (step 1.5), plus each admin's **Setup → Backup (JSON)** of their own firm.
* **Staff leaving:** disable the login in **Users & Logins**. Their sessions end immediately.
* **Forgotten password:** the admin resets it, which signs the user out everywhere.
* **Lock-out:** 5 wrong passwords lock the login for 15 minutes.
* **Updates:** push to `main`. Community Cloud redeploys automatically. Run `pytest` first.

---

## Security model
* **Firm isolation**
  * Every firm's data lives under `firms/{firm_id}/…`.
  * The firm id comes **only** from the signed-in user's server-side session, never from the URL or the browser.
  * The firm id is part of every cache key.
  * The super admin cannot read firm data at all; any attempt raises `PermissionError`.
  * Tests verify that one firm's pages never show another firm's records, and that edits only write under the session's firm.
* **Passwords:** bcrypt, 8–64 characters, generic failure messages, and a 5-try / 15-minute lock-out.
* **"Stay signed in":**
  * A random 256-bit token is kept in the cookie `afs_sid` (SameSite=Strict, Secure on https).
  * Only its SHA-256 hash is stored in `sessions/`, bound to the browser's user-agent.
  * Sessions last 12 h, or 7 days with "Keep me signed in". They also end after 10 h idle.
  * They are revoked on sign-out, password reset, disable, firm suspension and firm deletion.
  * User, firm and session are re-checked every 5 minutes.
  * The cookie is set from page script, so it is not `HttpOnly`. Streamlit cannot set response headers.
    An XSS bug could therefore steal it. No user-supplied HTML is rendered unescaped.
* **Pages:** navigation is built per role, and every page re-checks permission on the server.
* **Firestore:** rules deny all client access. The key lives only in the hosting secrets.
* **Audit trail:**
  * `firms/{id}/audit_log` covers each firm's activity (visible to that firm's admin).
  * `platform_audit` covers sign-ins, lock-outs and firm/user administration.

Known limits:
* No two-factor login.
* Renaming a customer or staff member does not rewrite old ledger rows.
* The setup-key attempt limit is per browser session (rotate the key after first use).

## Run locally
```bash
python -m venv .venv
.venv\Scripts\activate                       # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
copy .streamlit\secrets.toml.example .streamlit\secrets.toml   # then fill it in
streamlit run app.py
```

## Tests
```bash
python -m pytest tests -q
```
* `test_calc.py`: business formulas.
* `test_features.py`: settlement edit/delete planning, cash book, oil margin, logo, summary and cron isolation.
* `test_app.py`: drives the real `app.py` with Streamlit's `AppTest` against an in-memory Firestore fake
  (`fake_firestore.py`). It covers:
  * setup → super admin → two firms;
  * every page for each role;
  * cross-firm isolation;
  * cookie sessions and lock-out;
  * a full settlement save → edit → delete.

No test touches a real Firebase project.
