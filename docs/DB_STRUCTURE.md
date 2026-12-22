# Database structure — Cloud Firestore (multi-firm)

All access is **server-side** (Firebase Admin SDK from Streamlit / the cron script). `firestore.rules`
denies every direct browser or phone access. Every document the app writes carries
`created_at / created_by` (and `updated_at / updated_by` on edits). Dates are ISO strings
`YYYY-MM-DD` (IST business dates). Timestamps are UTC ISO strings. `id` = Firestore document ID.

```
Firestore
├── firms/{firm_id}                       ← firm record  (PLATFORM)
│   └── <every business collection below> ← ALL data of that firm lives here
│       ├── app_config/{station|settings|expense_categories|permissions|branding|notify}
│       ├── products/{MS|HSD}   nozzles/   staff/   customers/   oils/   compliance/
│       ├── price_log/          fuel_margins/
│       ├── daily_sales/        credit/    oil_sales/   oil_purchases/
│       ├── tanks/              tank_dips/{date_tankId}  loads/          cash_bank/
│       ├── expenses/           attendance/{YYYY-MM_staffId}   advances/
│       ├── fuel_stock/  fuel_purchases/  tanker/   ← legacy, read-only (shown in Stock & Recon)
│       └── audit_log/                    ← firm activity trail
├── users/{username}                      ← all logins  (PLATFORM)
├── sessions/{sha256(token)}              ← "stay signed in" sessions  (PLATFORM)
└── platform_audit/{auto}                 ← sign-ins, lockouts, firm/user admin  (PLATFORM)
```

## Firm isolation rules (enforced in `core/db.py`)
* Firm-scoped functions (`list_docs`, `get_doc`, `add_doc`, `set_doc`, `update_doc`, `delete_doc`,
  `get_config`, `set_config`, `batch`, `audit` …) take **no firm argument**. The firm id is read from the
  signed-in user's server-side session (`st.session_state["user"]["firm_id"]`).
* That firm id is passed explicitly into every cached reader, so it is part of every cache key.
* The super admin has `firm_id = null`; any firm-scoped call made as super admin raises `PermissionError`.
* Collection names are validated (`^[a-z][a-z0-9_]{1,39}$`). Platform collection names are rejected inside a firm.
* Platform collections are reachable only through `db.platform(name)` and the firm/user/session helpers.
* The only code that names a firm explicitly is the super-admin firm management (`core/bootstrap.py`)
  and the nightly summary job (`scripts/daily_summary.py`), which loops over firms.

## firms/{firm_id}
`firm_id`: 3–30 chars, `a-z 0-9 -` (e.g. `aditya-fs`).

| field | type | notes |
|---|---|---|
| name | string | shown in the top brand bar |
| short | string | short label |
| omc | string | e.g. `IOCL` |
| active | bool | `false` = suspended: its users cannot sign in and their sessions are revoked |

## users/{username}
| field | type | notes |
|---|---|---|
| name | string | display name |
| role | string | `super_admin` \| `admin` \| `manager` \| `pump_boy` |
| firm_id | string\|null | null only for `super_admin` |
| staff_id | string\|null | `staff` doc id; **required for pump_boy** (locks the pump-boy name on sales) |
| password_hash | string | bcrypt. Never returned to the UI |
| active | bool | disabled accounts cannot sign in; their sessions are revoked |
| failed_count | int | consecutive failures |
| locked_until | string\|null | UTC; set for 15 min after 5 failures |
| last_login | string | UTC |
| theme | string\|null | `dark` / `light` preference |

## sessions/{sha256(token)}
The browser holds only the random token (cookie `afs_sid`, SameSite=Strict, Secure on https).
The database stores only its SHA-256 hash.

| field | notes |
|---|---|
| username, firm_id | owner |
| remember | bool — 7-day session if true, otherwise 12 h |
| ua | hash of the browser user-agent; a mismatch rejects the session |
| created_at, expires_at | UTC |

Sessions are deleted on sign-out, password reset, user disable, firm suspend and firm delete.

## app_config (per firm)
* **station** `{name, dealer, omc, code, gstin, address}`
* **settings** `{openingCash, oilMarginPct, payroll:{standardDays, otRate, hoursPerDay}}`
* **expense_categories** `{items:[string]}`
* **permissions** `{manager:{pages:[pageId], can_delete:bool}, pump_boy:{pages:[pageId], can_delete:bool}}`.
  Page IDs: `dashboard summary sales prices stock cash credit oils expenses attendance compliance setup`.
  `users` and `access` are admin-only and can never be delegated. The admin always has every page.
* **branding** `{b64, mime:"image/png", w, h}`: the firm logo, re-encoded as PNG and downscaled to ≤256 px (≤2 MB upload).
* **notify** `{emails:"a@x, b@y", phones:"+9198…", auto_email:bool, auto_whatsapp:bool}`: daily-summary recipients.

## Master data
| collection | fields |
|---|---|
| products (id = code) | code `MS/HSD`, name, price (base ₹/L), cost, tanks |
| nozzles | dispenser, nozzle, product |
| staff | name, role, salary, phone, status `Active/Left`, joinDate |
| customers | name, type, opening, limit, phone |
| oils | name, price (selling), **cost** (purchase price, used for the oil margin), qty (opening stock) |
| compliance | item, authority, number, issue, expiry |

## Rate logs (kept separate on purpose)
| collection | fields | rule |
|---|---|---|
| price_log | date, ms, hsd, t2? | the rate for a sale is the latest row with `date ≤ sale date` that has that product's key (a row may leave `t2` blank); falls back to `products.price` |
| fuel_margins | date, ms, hsd, t2?, note | the margin for a sale is the latest row with `date ≤ sale date` that has the key; before the first row, the earliest row |

## daily_sales: one doc per nozzle line of a settlement
| field | type | notes |
|---|---|---|
| date | string | range-queried |
| boy / staff_id | string | pump-boy name and staff doc id |
| pump | string | `"M1 N1"` = dispenser + nozzle (drives the nozzle-wise dashboard) |
| prod | string | `MS` / `HSD` |
| open, close, test | number | readings and testing litres (`test ≤ close − open` is enforced) |
| t2 | number | 2T oil litres sold at that nozzle (valued at the `price_log.t2` rate; adds to cash) |
| settlement_id | string | groups the lines of one pump-boy shift |
| carrier | bool | `true` on exactly one line per settlement, which holds the settlement-level money below |
| bpe, ppe, ptm, ong | number | digital collections (carrier only) |
| exp | number | expenses paid from the cash = Σ linked `expenses.amount` + `oexp` (carrier only, kept in sync) |
| oexp | number | expenses entered as a lump sum without itemised rows (legacy/other) |
| rcv | number | customer repayments received in **cash** during the shift (adds to cash to hand over; kept in sync) |
| cr | number | total credit = sum of linked `credit.given` + `ocr` (carrier only, kept in sync automatically) |
| ocr | number | credit entered as a lump sum without a customer line (legacy/other) |
| oil | number | value of linked `oil_sales` (carrier only, kept in sync automatically) |
| entered_by | string | username |

Computed at read time (never stored): net litres, rate, amount, digital, cash to hand over.
Because `cash = amount − testing₹ − digital − credit + oil − expenses + cash repayments` is additive, summing a settlement's lines is exact.

**Auto-attendance:** saving a settlement marks the pump boy `P` for that date in `attendance/{YYYY-MM_staffId}`
(only if the day is blank; an existing H / L mark is never overwritten).

**Consistency:** every change to a settlement, or to a credit/oil row linked to one (`settlement_id` set),
goes through `core/settlement.py` (`plan_*`). That module returns one batch that edits or deletes the row
**and** re-computes the carrier's `cr` / `oil` / `exp` / `rcv`. Deleting the carrier line moves the carrier fields to the
next line. Deleting the last line also deletes the linked credit and oil rows.

## Other transactional collections
| collection | fields |
|---|---|
| credit | date, customer, particulars, given, paid, mode, kind? (`repayment` for money received back; mode `Cash/UPI/NEFT/Cheque`), settlement_id? |
| oil_sales | date, name, qty, value, settlement_id? |
| oil_purchases | date, name, qty, value (valued at cost when set) |
| tanks | name (unique), product `MS/HSD`, capacity (L), status `Active/Inactive`, remarks. Several tanks per product allowed; a tank with dips can only be made Inactive |
| tank_dips/{date_tankId} | date, tank_id, product, dip_cm?, litres (today's closing dip) |
| loads | date, invoiceNo, tanker_kl, vehicle, ms_kl, hsd_kl (compartments; `ms_kl + hsd_kl ≤ tanker_kl`), ms_rate?, hsd_rate?, freight, depot, remarks. This is the purchase log |
| fuel_stock *(legacy)* | date, product, openingDip?, physicalDip?, remarks |
| fuel_purchases *(legacy)* | date, invoiceNo, product, invoiceQty, rate, dipBefore?, dipAfter?, received, density?, temp?, remarks |
| cash_bank | date, cashRecd, bpe, ppe, gpay, ptm, ong, card, adj, deposited |
| expenses | date, category (incl. `Advance salary`, `Others` + reason), description, amount, mode `Cash/Bank/UPI/Pump cash`, paidTo, staff_id? (advance salary), settlement_id? (entered in Daily Sales → mode `Pump cash`) |
| tanker *(legacy)* | date, depot, product, qty, freight, vehicle, remarks |

**Dip tally (per product):** a day is tallied only when every active tank of the product has a dip.
`dip sales = Σ previous dips + loads received since − Σ today's dips`; `meter = Σ(close − open)` including testing;
variance ≤ 0.5 % ✅, ≤ 1 % 🟡, otherwise 🔴.
| attendance/{YYYY-MM_staffId} | month, staff_id, marks (P / H / L per day), ot, recovery, adv_deduct? / net_override? (manual payroll overrides; null = automatic) |
| advances | date, staff_id, amount, kind `advance`/`repayment` (missing = advance), note?, expense_id? / settlement_id? (mirror of an `Advance salary` expense, id `adv-{expense_id}`) |

Advances form a running ledger per staff member across months: opening balance + given − repaid − deducted from pay = carried forward.
| audit_log | ts, actor, action, detail (append-only; `platform_audit` has the same fields plus firm_id) |

## Indexes
All queries are single-field (`date` ranges, `settlement_id ==`, `ts` order), which Firestore indexes automatically.
If the console reports *"The query requires an index"*, open the link in the error message to create it.
