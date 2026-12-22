"""Static app configuration: roles, page registry, default permissions."""

SUPER_ADMIN = "super_admin"
FIRM_ROLES = ["admin", "manager", "pump_boy"]
ROLES = FIRM_ROLES + [SUPER_ADMIN]
ROLE_LABELS = {"admin": "Admin", "manager": "Manager", "pump_boy": "Pump Boy",
               SUPER_ADMIN: "Super Admin"}

# Order of sidebar sections
GROUPS = ["Overview", "Daily operations", "Ledgers", "People & compliance",
          "Configuration", "Administration"]

# Firm pages.  id -> module inside /views (or `module`).  admin_only pages can never be delegated.
PAGES = [
    dict(id="dashboard", label="Dashboard", icon="📊", group="Overview",
         sub="Live snapshot, nozzle-wise sales, P&L and month comparison"),
    dict(id="summary", label="Daily Summary", icon="📨", group="Overview",
         sub="One-day summary to share on WhatsApp or e-mail"),
    dict(id="sales", label="Daily Sales", icon="⛽", group="Daily operations",
         sub="Pump-boy settlement — readings, testing, digital collections, credit, oils"),
    dict(id="prices", label="Fuel Prices & Margins", icon="💰", group="Daily operations",
         sub="Selling-price log (changes often) and dealer-margin log (changes rarely)"),
    dict(id="stock", label="Fuel Stock & Recon", icon="🛢️", group="Daily operations",
         sub="Wet-stock reconciliation — the audit core"),
    dict(id="purchases", label="Fuel Purchases", icon="🚚", group="Daily operations",
         sub="Tanker decantation log"),
    dict(id="cash", label="Cash & Bank", icon="💵", group="Daily operations",
         sub="Daily collections, deposits and cash-in-hand"),
    dict(id="credit", label="Customer Credit", icon="📒", group="Ledgers",
         sub="Credit given / repayments and outstanding by customer"),
    dict(id="oils", label="Engine Oils", icon="🧴", group="Ledgers",
         sub="Inventory, stock purchases and sales"),
    dict(id="expenses", label="Expenses", icon="🧾", group="Ledgers",
         sub="Daily expense log by category"),
    dict(id="tanker", label="Tanker Log", icon="🛻", group="Ledgers",
         sub="Freight trips and cost"),
    dict(id="attendance", label="Attendance & Payroll", icon="🗓️", group="People & compliance",
         sub="Mark P / H / L, log advances → automatic payroll"),
    dict(id="compliance", label="Compliance", icon="🛡️", group="People & compliance",
         sub="Licences, W&M stamping, expiry alerts"),
    dict(id="setup", label="Setup / Master Data", icon="⚙️", group="Configuration",
         sub="Station, logo, products, pumps, staff, customers, categories"),
    dict(id="users", label="Users & Logins", icon="👥", group="Administration",
         sub="Create logins for managers and pump boys", admin_only=True),
    dict(id="access", label="Access Control", icon="🔐", group="Administration",
         sub="Choose which pages each role can see", admin_only=True),
]
PAGE_BY_ID = {p["id"]: p for p in PAGES}
ASSIGNABLE = [p["id"] for p in PAGES if not p.get("admin_only")]

# Platform pages — only the super admin sees these, and the super admin sees nothing else.
PLATFORM_PAGES = [
    dict(id="firms", label="Firms", icon="🏢", group="Platform",
         sub="Add, suspend and delete firms"),
    dict(id="logins", label="All Logins", icon="👥", group="Platform", module="users",
         sub="Manage or delete any login"),
]
PLATFORM_PAGE_BY_ID = {p["id"]: p for p in PLATFORM_PAGES}

DEFAULT_PERMISSIONS = {
    "manager": {
        "pages": ["dashboard", "summary", "sales", "prices", "stock", "purchases", "cash",
                  "credit", "oils", "expenses", "tanker", "attendance", "compliance"],
        "can_delete": False,
    },
    "pump_boy": {"pages": ["sales"], "can_delete": False},
}

PAYMENT_MODES = ["Cash", "Bank", "UPI"]
CREDIT_MODES = ["", "Cash", "UPI", "NEFT", "Cheque", "Bank"]
REPAY_MODES = ["Cash", "UPI", "NEFT", "Cheque"]

# Expense categories every firm always has (appended at runtime if missing from Setup).
ADVANCE_CATEGORY = "Advance salary"
OTHER_CATEGORY = "Others"
# Expenses paid by a pump boy out of the shift cash (already netted from cash to hand over).
PUMP_CASH = "Pump cash"
