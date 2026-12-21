# Aditya Filling Station — Operations Console (Streamlit + Firebase)

Revamped version of the browser-only app: same business logic (daily sales, stock recon, credit,
oils, payroll …) now with **logins (Admin / Manager / Pump Boy)**, **admin-controlled page access**,
a **Firebase Firestore** database, **nozzle-wise sales** on the dashboard, a **full-page Daily Sales
settlement form** (no pop-up) and **separate Fuel Prices and Fuel Margins** logs.

Docs: [`docs/WIREFRAME.md`](docs/WIREFRAME.md) · [`docs/DB_STRUCTURE.md`](docs/DB_STRUCTURE.md)

## Folder layout
```
app.py                 entry point (login gate → role-based navigation)
core/                  db.py (Firestore) · auth.py (bcrypt, roles) · calc.py (formulas) · ui.py · charts.py · seed.py
views/                 one file per page + login.py
tests/                 test_calc.py (formulas) · smoke_test.py (offline wiring check)
.streamlit/            config.toml (theme) · secrets.toml.example
firestore.rules        deny-all for browsers (server-only access)
requirements.txt
```

## 1 · Create the Firebase database (≈ 5 min)
1. <https://console.firebase.google.com> → **Add project** (Analytics not needed).
2. **Build → Firestore Database → Create database** → *Production mode* → pick a region near you (e.g. `asia-south1` Mumbai).
3. **Rules** tab → paste the contents of `firestore.rules` → **Publish**. (The app talks to Firestore only from the server, so all direct access is denied.)
4. **Project settings (⚙) → Service accounts → Generate new private key** → a `.json` file downloads.
   Treat it like a password. **Never commit it to GitHub.**

## 2 · Put the code on GitHub
```bash
cd afs_streamlit
git init
git add .
git commit -m "AFS operations console"
git branch -M main
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin main
```
`.gitignore` already excludes `.streamlit/secrets.toml` and any `*.json` key files. Use a **private** repo.

## 3 · Deploy on Streamlit Community Cloud
1. <https://share.streamlit.io> → **New app** → pick the repo, branch `main`, main file `app.py`.
2. **Advanced settings → Secrets** → paste (fill from your downloaded JSON):
```toml
[app]
setup_key = "a-long-random-string-you-make-up"

[firebase]
type = "service_account"
project_id = "..."
private_key_id = "..."
private_key = "-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----\n"
client_email = "firebase-adminsdk-...@....iam.gserviceaccount.com"
client_id = "..."
auth_uri = "https://accounts.google.com/o/oauth2/auth"
token_uri = "https://oauth2.googleapis.com/token"
auth_provider_x509_cert_url = "https://www.googleapis.com/oauth2/v1/certs"
client_x509_cert_url = "..."
universe_domain = "googleapis.com"
```
   (Keep the `\n` sequences inside `private_key` exactly as they appear in the JSON.)
3. **Deploy.**

## 4 · First run
1. Open the app URL → you see **First-time setup**. Enter station name, the `setup_key`, and choose your admin username + password.
   This creates the admin login and loads master data (products, 12 nozzles, 9 staff, 29 customers, 13 oils, licences, opening margins).
2. Sign in → **Users & Logins** → create the manager and one login per pump boy (link each pump-boy login to their staff record).
3. **Access Control** → tick which pages Manager and Pump Boy can open (defaults: manager = all operational pages, pump boy = Daily Sales only).
4. **Fuel Prices & Margins** → add today's prices, and check the margins.

## Run locally (optional)
```bash
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # then fill it in
streamlit run app.py
python tests/test_calc.py && python tests/smoke_test.py       # offline checks
```

## Security model (what is and isn't protected)
* Passwords hashed with **bcrypt**; 8–64 chars; generic "invalid username or password" messages;
  **5 wrong attempts → 15-minute lock**; idle sessions sign out after 10 h; disabled users are cut off within 5 min.
* Pages are **not** in a `pages/` folder; navigation is built per role and each page re-checks permission on the server.
* Firestore rules deny all browser access; the service-account key lives only in Streamlit secrets.
* `audit_log` records logins, failures, lock-outs, user and permission changes, deletes (visible to admin in Access Control).
* Secrets, passwords and hashes are never shown or logged.

Known limits (v1): a browser refresh signs the user out (Streamlit session state); no 2-factor login;
deleting a customer/staff record does not rewrite old ledger entries that mention the name.

## Changing the pinned Streamlit version
`requirements.txt` pins `streamlit==1.45.1` for stability. If you upgrade to a newer release, replace
`use_container_width=True` with `width="stretch"` where Streamlit warns.
