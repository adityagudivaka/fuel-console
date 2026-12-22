# Wireframes — Multi-firm Fuel Station Operations Console

Legend: `[ ]` button · `( )` choice · `▼` dropdown · `▓` chart · `🔒` hidden for that role

## 0. Login (everyone)
```
┌──────────────────────────────────────────┐
│          Fuel Station Console            │
│               Sign in                    │
│  Username  [______________________]      │
│  Password  [______________________]      │
│  ☐ Keep me signed in for 7 days          │
│            [        Sign in       ]      │
│  Forgot your password? Ask your admin.   │
└──────────────────────────────────────────┘
```
* The user's firm is found from the login itself; there is no firm picker.
* A refresh keeps the user signed in: 12 h by default, or 7 days if the box is ticked.
* First run only (no users yet): **First-time platform setup** asks for the setup key and creates the **Super Admin**.

## 0b. Platform pages (Super Admin only; sees no firm data)
```
🏢 Firms        table: id · name · OMC · status · logins     [⬇ Excel] [⬇ PDF]
                [➕ Add firm]  name · id (aditya-fs) · short · OMC · first admin · ☐ sample data
                Selected firm: [Suspend / Reactivate]  [🗑 Delete firm — type the firm id to confirm]
                Recent platform events (sign-ins, lock-outs, firm/user changes)
👥 All Logins   every login of every firm · filter by firm · edit role / disable / reset password / delete
```

## 1. App shell (after login)
```
┌──────────────────────────────────────────────────────────────────────────┐
│ [logo] Aditya Filling Station  · IOCL dealer              Ravi  [Admin]  │ ← brand bar
├─Sidebar──────────┬───────────────────────────────────────────────────────┤
│ OVERVIEW         │  Page title                      [Station chip]│
│  📊 Dashboard    │  one-line subtitle                             │
│  📨 Daily Summary│                                                │
│ DAILY OPERATIONS │ ────────────────────────────────────────────── │
│  ⛽ Daily Sales  │                                                │
│  💰 Prices&Margin│              page content                      │
│  🛢 Stock&Recon  │                                                │
│  💵 Cash & Bank  │                                                │
│                  │                                                │
│ LEDGERS …        │                                                │
│ PEOPLE …         │                                                │
│ CONFIGURATION    │                                                │
│ ADMINISTRATION   │   ← only pages the role may open are listed    │
│ ──────────────── │                                                │
│ 👤 Name  [Role]  │                                                │
│ 🌙 Dark theme [toggle]                                            │
│ [ Sign out ]     │                                                │
└──────────────────┴──────────────────────────────────────────────┘
```
* Pump boys see a one-item sidebar (Daily Sales) and land straight on it.
* The logo is uploaded in **Setup** (per firm). Without one, the firm's initials are shown.
* The theme choice is saved per user.

## 2. Dashboard (admin / manager)
```
Reporting month [Dec 26 (MTD) ▼]
┌────────┬────────┬────────┬────────┬────────┬────────┬────────┬────────┐
│Fuel ₹  │Petrol L│Diesel L│Net     │Cash in │Credit  │Oil     │Staff   │
│        │  ₹     │  ₹     │profit  │hand    │o/s     │stock ₹ │on roll │
└────────┴────────┴────────┴────────┴────────┴────────┴────────┴────────┘
[⛽ Nozzle-wise sales] [📈 Comparison & trend] [🧮 P&L and mix] [🚨 Alerts]

⛽ Nozzle-wise sales
  Period (•) Whole month ( ) Single day   Show (•) Litres ( ) Sales ₹
  M1 N1 ▓▓▓▓▓▓▓▓▓▓▓▓▓▓  12,400 L        ← colour = fuel (blue MS / green HSD)
  M1 N2 ▓▓▓▓▓▓▓▓▓▓      9,100 L
  M2 N2 ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓ 14,950 L
  …every nozzle, idle ones show 0
  [Top nozzle] [Lowest active nozzle] [Idle nozzles]
  Table: Nozzle | Fuel | Litres | Sales ₹ | Share % (bar) | Active days | Avg L/day
  Dispenser summary table

📈 Comparison: last 3 complete months grouped bars + MoM % + all-month trend line
🧮 P&L: monthly P&L table  +  product-mix donut  +  digital / credit
🚨 Alerts: top debtors (over-limit flag) + licence expiry status
```

## 3. Daily Sales — no pop-up, one scrolling page  (key change)
```
[➕ New settlement]  [📋 Records]

╭ STEP 1 · Shift details ──────────────────────────────────────╮
│ Date [20-Dec-2026]        Pump boy [Krishna ▼]  (locked for  │
│                                     pump-boy logins)         │
╰──────────────────────────────────────────────────────────────╯
╭ STEP 2 · Nozzle readings ────────────────────────────────────╮
│ Tap the nozzles handled:  (M1·N1 MS) (M1·N2 MS) (M2·N2 HSD) …│
│ ╭ M1 N1  [MS]   Rate ₹118.28/L ─────────────────────────────╮│
│ │ Opening [12,345.00]  Closing [_______]  Testing [0.00]    ││
│ │ Dispensed 80.00 L · Net 78.00 L · Net sale ₹9,225.84      ││
│ ╰────────────────────────────────────────────────────────────╯│
│  (opening auto-fills from that nozzle's last closing)         │
╰──────────────────────────────────────────────────────────────╯
╭ STEP 3 · Collections ₹ ──────────────────────────────────────╮
│ [BharatPe] [PhonePe/GPay] [Paytm] [ONGO/Card]   [Expenses]   │
╰──────────────────────────────────────────────────────────────╯
╭ STEP 4 · Credit given (optional) ────────────────────────────╮
│ Customer ▼ | Amount ₹   (+ add row)    Other credit [____]   │
╰──────────────────────────────────────────────────────────────╯
╭ STEP 5 · Engine oils sold (optional) ────────────────────────╮
│ Oil ▼ | Qty  (value = qty × price)   (+ add row)              │
╰──────────────────────────────────────────────────────────────╯
╭ STEP 6 · Summary & save ─────────────────────────────────────╮
│ [Petrol L] [Diesel L] [Net sale] [Digital] [Credit] [Oils]   │
│ [ 💵 CASH TO HAND OVER  ₹xx,xxx ]                            │
│ To finish: enter closing for M1 N1 …   [ ✅ Save settlement ] │
╰──────────────────────────────────────────────────────────────╯
```
* Save stays disabled until the form is complete. Hints are neutral, not red errors.
* Hard errors include testing > dispensed and closing < opening.
* Credit rows create `credit` ledger entries, and oil rows create `oil_sales`. Both are linked by `settlement_id`.

Records tab:
* Period and pump-boy filter, KPI strip, and [⬇ Excel] [⬇ PDF].
* One row per settlement (pump boy per shift). Select a row to open the **settlement editor**:
```
╭ Edit settlement · 20-Dec · Krishna ─────────────────────────────╮
│ Nozzle lines   (open / close / test per line, 🗑 per line)       │
│ Collections    BharatPe · PhonePe · Paytm · ONGO · Expenses      │
│ Credit lines   editable table: customer · amount · 🗑            │
│ Oil lines      editable table: oil · qty (value auto) · 🗑       │
│ [💾 Save settlement]    [🗑 Delete settlement ☐ confirm]          │
╰──────────────────────────────────────────────────────────────────╯
```
* Every change rewrites the linked credit and oil docs **and** the settlement's totals in one batch, so the cash figure never drifts.
* The same linked credit or oil rows edited from **Customer Credit** or **Engine Oils** also update the settlement.
* Pump boys see only their own entries for the last 7 days (read-only).

## 3b. Daily Summary
```
Date [20-Dec-2026]
┌ summary text (sales by fuel, collections, credit, oils, expenses, cash) ┐
📱 WhatsApp  [Open for +9198…] [Open for +9197…]   ← opens WhatsApp prefilled; you press Send
✉ E-mail     To: owner@…   [Send e-mail now]        ← needs [smtp] in secrets
[⬇ Excel] [⬇ PDF]
╭ Recipients (admin) ─────────────────────────────────────────╮
│ E-mails [__________]  WhatsApp numbers [__________]          │
│ ☐ Auto-send e-mail every evening  ☐ Auto-send WhatsApp       │
│ [💾 Save recipients]                                          │
╰──────────────────────────────────────────────────────────────╯
```
Auto-send runs at 21:00 IST from GitHub Actions (see README §6).

## 4. Fuel Prices & Margins  (two separate logs, two separate buttons)
```
[💰 Fuel prices]  [📐 Fuel margins]

💰 Fuel prices              [Petrol today ₹/L] [Diesel today ₹/L]
   [➕ Add fuel price]   → inline form: Effective date · Petrol ₹/L · Diesel ₹/L
   History table (tap row to edit/delete)

📐 Fuel margins (rarely changes)   [Petrol margin ₹/L] [Diesel margin ₹/L]
   [➕ Add fuel margin]  → inline form: Effective date · Petrol · Diesel · Note
   History table
```
Each sale uses the price **and** the margin effective on its own date.

## 5. Standard ledger page (Cash, Credit, Oils, Expenses, Compliance)
Stock & Recon has three tabs instead: **📏 Daily dips & tally** (grid of active tanks: previous dip → today's dip,
live per-product tally card, history), **🚚 Loads (purchase log)** (month KPIs + load ledger with MS/HSD KL per tanker),
and **🛢️ Tanks** (several tanks per product).
```
[ KPI strip ]
[➕ Add …]  → opens a bordered form INSIDE the page (no modal)
┌ table ───────────────────────────────────────────────────────┐
│ …rows… (tap a row)                                           │
└──────────────────────────────────────────────────────────────┘
╭ Edit … ───────────────╮  [💾 Save changes] [🗑 Delete] ☐ Confirm
[⬇ Excel] [⬇ PDF]   ← every table exports what is currently shown
```
Engine Oils: tabs **Inventory · Add stock · Sales** (new-product form tucked in an expander).

## 6. Attendance & Payroll
```
Month [Dec 26 ▼]   [🗓 Attendance] [💰 Payroll] [💸 Advances]
Grid: Staff | 1 M | 2 T | … | 31 | OT hrs | Recovery ₹   (cells: P / H / L)
[💾 Save attendance]  [Fill blanks as Present (non-Sundays)]
```

## 7. Users & Logins (admin only)
```
Users table: username · name · role · linked staff · status · last login
[➕ Create login]  username · name · role ▼ · linked staff (pump boy) · temp password
[✏️ Edit / reset password]  rename · change role · disable · link staff · reset password
```

## 8. Access Control (admin only)
```
╭ Manager ─────────────────────────────────────────────╮
│ Pages this role can open  [Dashboard ✕][Daily Sales ✕]… │
│ ☐ Allow deleting records                              │
╰───────────────────────────────────────────────────────╯
╭ Pump Boy ────────────────────────────────────────────╮
│ [Daily Sales ✕]                                       │
╰───────────────────────────────────────────────────────╯
[💾 Save access rules]
Matrix:  Page            Admin  Manager  Pump boy
         Dashboard         ✅      ✅       —
         Daily Sales       ✅      ✅      ✅
         Users & Logins    ✅      🔒      🔒
Recent security events (last 25: logins, failures, lock-outs, rule changes)
```

## Role summary
| | Super Admin | Admin | Manager | Pump boy |
|---|---|---|---|---|
| Scope | platform (all firms) | own firm | own firm | own firm |
| Pages | Firms, All Logins only | all firm pages | chosen by admin | chosen by admin (default: Daily Sales) |
| Firm data | 🔒 none | ✅ | ✅ on allowed pages | enters own settlements only |
| Delete records | firms, logins | ✅ | if admin ticks "Allow deleting" | ❌ |
| Users, Access control, Logo, Backup | all logins | ✅ own firm | 🔒 | 🔒 |
