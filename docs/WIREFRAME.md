# Wireframes — Aditya Filling Station Operations Console

Legend: `[ ]` button · `( )` choice · `▼` dropdown · `▓` chart · `🔒` hidden for that role

## 0. Login (everyone)
```
┌──────────────────────────────────────────┐
│                  [AFS]                   │
│        Aditya Filling Station            │
│     Operations console — sign in         │
│  Username  [______________________]      │
│  Password  [______________________]      │
│            [        Sign in       ]      │
│  Forgot your password? Ask the admin.    │
└──────────────────────────────────────────┘
```
First run only (no users yet): "First-time setup" screen → station name, setup key,
admin username/name/password → creates admin + loads master data.

## 1. App shell (after login)
```
┌─Sidebar──────────┬──────────────────────────────────────────────┐
│ OVERVIEW         │  Page title                      [Station chip]│
│  📊 Dashboard    │  one-line subtitle                             │
│ DAILY OPERATIONS │ ────────────────────────────────────────────── │
│  ⛽ Daily Sales  │                                                │
│  💰 Prices&Margin│              page content                      │
│  🛢 Stock&Recon  │                                                │
│  🚚 Purchases    │                                                │
│  💵 Cash & Bank  │                                                │
│ LEDGERS …        │                                                │
│ PEOPLE …         │                                                │
│ CONFIGURATION    │                                                │
│ ADMINISTRATION   │   ← only pages the role may open are listed    │
│ ──────────────── │                                                │
│ 👤 Name  [Role]  │                                                │
│ [ Sign out ]     │                                                │
└──────────────────┴──────────────────────────────────────────────┘
```
Pump boys see a one-item sidebar (Daily Sales) and land straight on it.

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
╭ STEP 5 · Summary & save ─────────────────────────────────────╮
│ [Petrol L] [Diesel L] [Net sale] [Digital] [Credit]          │
│ [ 💵 CASH TO HAND OVER  ₹xx,xxx ]                            │
│ ⚠ validation messages        [ ✅ Save settlement ]          │
╰──────────────────────────────────────────────────────────────╯
```
Records tab: period + pump-boy filter · KPI strip · view toggle
**By settlement** (one row per pump boy per shift) / **By nozzle line (edit)**
(tap a row → inline edit / delete form below the table).
Pump boys see only their own entries for the last 7 days (read-only).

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

## 5. Standard ledger page (Stock, Purchases, Cash, Credit, Oils, Expenses, Tanker, Compliance)
```
[ KPI strip ]
[➕ Add …]  → opens a bordered form INSIDE the page (no modal)
┌ table ───────────────────────────────────────────────────────┐
│ …rows… (tap a row)                                           │
└──────────────────────────────────────────────────────────────┘
╭ Edit … ───────────────╮  [💾 Save changes] [🗑 Delete] ☐ Confirm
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
| | Admin | Manager | Pump boy |
|---|---|---|---|
| Pages | all (always) | chosen by admin | chosen by admin (default: Daily Sales only) |
| Add / edit records | ✅ | ✅ on allowed pages | enters own settlements only |
| Delete records | ✅ | if admin ticks "Allow deleting" | ❌ |
| Users, Access control, Backup | ✅ | 🔒 | 🔒 |
