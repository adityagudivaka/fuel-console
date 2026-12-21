# Database structure — Cloud Firestore

All access is **server-side** (Firebase Admin SDK from Streamlit). `firestore.rules` denies every
direct browser/phone access. Every document written by the app also carries
`created_at / created_by` (and `updated_at / updated_by` on edits). Dates are ISO strings
`YYYY-MM-DD` (IST business dates); timestamps are UTC ISO strings. `id` below = Firestore document ID.

```
Firestore
├── users/{username}                 ← logins
├── app_config/
│   ├── station                      ← station details
│   ├── settings                     ← opening cash, oil margin %, payroll settings
│   ├── expense_categories           ← {items:[...]}
│   └── permissions                  ← which pages each role can open
├── products/{MS|HSD}                ← master
├── nozzles/{auto}                   ← master (pump/nozzle map)
├── staff/{auto}                     ← master
├── customers/{auto}                 ← master (credit customers)
├── oils/{auto}                      ← master (engine-oil products + opening stock)
├── compliance/{auto}                ← licence register
├── price_log/{auto}                 ← fuel SELLING prices (changes often)
├── fuel_margins/{auto}              ← dealer MARGINS (changes rarely)   ← NEW
├── daily_sales/{auto}               ← one doc per nozzle line of a settlement
├── credit/{auto}                    ← customer credit ledger
├── fuel_stock/{auto}                ← tank dips (recon)
├── fuel_purchases/{auto}            ← tanker decantation
├── cash_bank/{auto}                 ← daily cash & bank
├── oil_sales/{auto}   oil_purchases/{auto}
├── expenses/{auto}    tanker/{auto}
├── attendance/{YYYY-MM_staffId}     ← one doc per staff per month
├── advances/{auto}                  ← salary advances
└── audit_log/{auto}                 ← append-only security / activity trail
```

## users/{username}
| field | type | notes |
|---|---|---|
| name | string | display name |
| role | string | `admin` \| `manager` \| `pump_boy` |
| staff_id | string\|null | `staff` doc id — **required for pump_boy** (locks the pump-boy name on sales) |
| password_hash | string | bcrypt (cost 12). Never returned to the UI |
| active | bool | disabled accounts cannot log in; re-checked every 5 min for live sessions |
| failed_count | int | consecutive failures |
| locked_until | string\|null | UTC time; set for 15 min after 5 failures |
| last_login | string | UTC |

## app_config
* **station** `{name, dealer, omc, code, gstin, address}`
* **settings** `{openingCash:number, oilMarginPct:number, payroll:{standardDays, otRate, hoursPerDay}}`
* **expense_categories** `{items:[string]}`
* **permissions** `{manager:{pages:[pageId], can_delete:bool}, pump_boy:{pages:[pageId], can_delete:bool}}`
  Page IDs: `dashboard sales prices stock purchases cash credit oils expenses tanker attendance compliance setup`
  (`users` and `access` are admin-only and can never be delegated; admin is hard-wired to all pages).

## Master data
| collection | fields |
|---|---|
| products (id = code) | code `MS/HSD`, name, price (base ₹/L), cost, tanks |
| nozzles | dispenser, nozzle, product |
| staff | name, role, salary, phone, status `Active/Left`, joinDate |
| customers | name, type, opening, limit, phone |
| oils | name, price, qty (opening stock) |
| compliance | item, authority, number, issue, expiry |

## Rate logs (separate on purpose)
| collection | fields | rule |
|---|---|---|
| price_log | date, ms, hsd | rate for a sale = latest row with `date ≤ sale date`; falls back to `products.price` |
| fuel_margins | date, ms, hsd, note | margin for a sale = latest row with `date ≤ sale date`; before first row → earliest row |

## daily_sales  (one doc per nozzle line)
| field | type | notes |
|---|---|---|
| date | string | indexed (range queries) |
| boy / staff_id | string | pump boy name + staff doc id |
| pump | string | `"M1 N1"` = dispenser + nozzle → drives **nozzle-wise dashboard** |
| prod | string | `MS` / `HSD` |
| open, close, test | number | readings and testing litres |
| bpe, ppe, ptm, ong | number | digital collections — stored on the **first** line of a settlement |
| cr, exp | number | total credit and other expenses — first line only |
| settlement_id | string | groups the lines of one pump-boy shift |
| entered_by | string | username |

Computed at read time (never stored): net litres, rate, net ₹, digital, cash given.
Because `cash = amount − test₹ − digital − credit − expenses` is additive, the sum over a settlement's lines is exact.

## Other transactional collections
| collection | fields |
|---|---|
| credit | date, customer, particulars, given, paid, mode, settlement_id? |
| fuel_stock | date, product, openingDip?, physicalDip?, remarks |
| fuel_purchases | date, invoiceNo, product, invoiceQty, rate, dipBefore?, dipAfter?, received, density?, temp?, remarks |
| cash_bank | date, cashRecd, bpe, ppe, gpay, ptm, ong, card, adj, deposited |
| oil_sales / oil_purchases | date, name, qty, value |
| expenses | date, category, description, amount, mode `Cash/Bank/UPI`, paidTo |
| tanker | date, depot, product, qty, freight, vehicle, remarks |
| advances | date, staff_id, amount |
| attendance (id `2026-12_<staffId>`) | month, staff_id, marks `{ "1":"P", "2":"H", "3":"L" … }`, ot, recovery |
| audit_log | ts, actor, action, detail |

## Indexes
Only single-field range filters on `date` are used, so **no composite indexes are required**
(Firestore creates single-field indexes automatically).

## Cost / scale note
A single station writes a few hundred small documents a day — comfortably inside the Firestore free tier.
Reads are cached for 45 s and dashboards read at most the last 15 months of `daily_sales`.
