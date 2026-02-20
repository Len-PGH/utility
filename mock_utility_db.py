import sqlite3
import random
import string
from datetime import datetime, timedelta
from config import DB_PATH, RATE_PER_KWH

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    c.executescript("""
        CREATE TABLE IF NOT EXISTS customers (
            customer_id INTEGER PRIMARY KEY,
            first_name TEXT,
            last_name TEXT,
            email TEXT,
            phone TEXT,
            pin TEXT,
            account_number TEXT UNIQUE,
            service_address TEXT,
            city TEXT,
            state TEXT,
            zip TEXT,
            zone TEXT,
            service_status TEXT,
            new_service_address TEXT,
            new_city TEXT,
            new_state TEXT,
            new_zip TEXT,
            new_zone TEXT,
            rate_plan TEXT,
            account_status TEXT,
            created_at TEXT,
            updated_at TEXT
        );

        CREATE TABLE IF NOT EXISTS billing (
            bill_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            billing_period TEXT,
            usage_kwh REAL,
            rate_per_kwh REAL,
            amount_due REAL,
            due_date TEXT,
            status TEXT,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );

        CREATE TABLE IF NOT EXISTS payments (
            payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            amount REAL,
            payment_method TEXT,
            confirmation_number TEXT,
            payment_date TEXT,
            bill_id INTEGER,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );

        CREATE TABLE IF NOT EXISTS outages (
            outage_id INTEGER PRIMARY KEY AUTOINCREMENT,
            zone TEXT,
            description TEXT,
            status TEXT,
            affected_customers INTEGER,
            reported_at TEXT,
            estimated_restoration TEXT,
            resolved_at TEXT
        );

        CREATE TABLE IF NOT EXISTS outage_reports (
            report_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            outage_id INTEGER,
            description TEXT,
            reported_at TEXT,
            status TEXT,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );

        CREATE TABLE IF NOT EXISTS service_requests (
            request_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            request_type TEXT,
            status TEXT,
            requested_date TEXT,
            current_address TEXT,
            new_address TEXT,
            new_city TEXT,
            new_state TEXT,
            new_zip TEXT,
            notes TEXT,
            created_at TEXT,
            completed_at TEXT,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );

        CREATE TABLE IF NOT EXISTS usage_history (
            reading_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            reading_date TEXT,
            usage_kwh REAL,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );

        CREATE TABLE IF NOT EXISTS commlogs (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            call_id TEXT,
            call_type TEXT,
            intent TEXT,
            outcome TEXT,
            summary TEXT,
            created_at TEXT
        );

        CREATE TABLE IF NOT EXISTS seed_meta (
            seed_date TEXT
        );
    """)

    conn.commit()
    conn.close()


def needs_seed():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='seed_meta'")
    if not c.fetchone():
        conn.close()
        return True
    c.execute("SELECT seed_date FROM seed_meta LIMIT 1")
    row = c.fetchone()
    conn.close()
    if not row:
        return True
    seed_date = row["seed_date"]
    today = datetime.now().strftime("%Y-%m-%d")
    return seed_date != today


def seed_db():
    conn = get_db()
    c = conn.cursor()

    # Clear existing data
    for table in ["commlogs", "usage_history", "service_requests", "outage_reports",
                  "outages", "payments", "billing", "customers", "seed_meta"]:
        c.execute(f"DELETE FROM {table}")

    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    now_iso = now.isoformat()

    # ── Customers ──────────────────────────────────────────────────
    customers = [
        # Primary test customer
        (100, "Brian", "West", "brian.west@email.com", "9184249378", "1977",
         "VE-10100", "100 Main St", "Springfield", "IL", "62701",
         "Zone A", "active", None, None, None, None, None,
         "residential", "current"),

        # Zone A - Downtown (4 more)
        (1, "Alice", "Morgan", "alice.morgan@email.com", "5551001001", "4821",
         "VE-10001", "201 Main St", "Springfield", "IL", "62701",
         "Zone A", "active", None, None, None, None, None,
         "residential", "current"),
        (2, "Bob", "Chen", "bob.chen@email.com", "5551001002", "7734",
         "VE-10002", "305 Commerce Ave", "Springfield", "IL", "62701",
         "Zone A", "active", None, None, None, None, None,
         "commercial", "current"),
        (3, "Carol", "Davis", "carol.davis@email.com", "5551001003", "5590",
         "VE-10003", "412 Main St", "Springfield", "IL", "62701",
         "Zone A", "active", None, None, None, None, None,
         "residential", "past_due"),
        (4, "David", "Kim", "david.kim@email.com", "5551001004", "3312",
         "VE-10004", "550 Court Sq", "Springfield", "IL", "62701",
         "Zone A", "active", None, None, None, None, None,
         "budget_billing", "current"),

        # Zone B - Northside (5)
        (5, "Elena", "Vasquez", "elena.v@email.com", "5551002001", "6645",
         "VE-10005", "10 Oak Blvd", "Springfield", "IL", "62702",
         "Zone B", "active", None, None, None, None, None,
         "residential", "current"),
        (6, "Frank", "O'Brien", "frank.ob@email.com", "5551002002", "8817",
         "VE-10006", "22 Maple Dr", "Springfield", "IL", "62702",
         "Zone B", "active", None, None, None, None, None,
         "residential", "current"),
        (7, "Grace", "Patel", "grace.p@email.com", "5551002003", "2209",
         "VE-10007", "35 Birch Ln", "Springfield", "IL", "62702",
         "Zone B", "active", None, None, None, None, None,
         "residential", "past_due"),
        (8, "Henry", "Nguyen", "henry.n@email.com", "5551002004", "4456",
         "VE-10008", "48 Elm Way", "Springfield", "IL", "62702",
         "Zone B", "active", None, None, None, None, None,
         "commercial", "current"),
        (9, "Irene", "Thompson", "irene.t@email.com", "5551002005", "7783",
         "VE-10009", "61 Cedar Ct", "Springfield", "IL", "62702",
         "Zone B", "disconnected", None, None, None, None, None,
         "residential", "collections"),

        # Zone C - Riverside (5)
        (10, "James", "Walker", "james.w@email.com", "5551003001", "1190",
         "VE-10010", "5 River Rd", "Springfield", "IL", "62703",
         "Zone C", "active", None, None, None, None, None,
         "residential", "current"),
        (11, "Karen", "Lee", "karen.l@email.com", "5551003002", "3347",
         "VE-10011", "18 Riverside Dr", "Springfield", "IL", "62703",
         "Zone C", "active", None, None, None, None, None,
         "residential", "current"),
        (12, "Leo", "Martinez", "leo.m@email.com", "5551003003", "5574",
         "VE-10012", "31 Water St", "Springfield", "IL", "62703",
         "Zone C", "active", None, None, None, None, None,
         "budget_billing", "past_due"),
        (13, "Monica", "Hall", "monica.h@email.com", "5551003004", "9901",
         "VE-10013", "44 Creek Ln", "Springfield", "IL", "62703",
         "Zone C", "active", None, None, None, None, None,
         "residential", "current"),
        (14, "Nathan", "Scott", "nathan.s@email.com", "5551003005", "2238",
         "VE-10014", "57 Bridge Ave", "Springfield", "IL", "62703",
         "Zone C", "pending_move",
         "120 Westfield Blvd", "Springfield", "IL", "62705", "Zone E",
         "residential", "current"),

        # Zone D - Southgate (4)
        (15, "Olivia", "Brown", "olivia.b@email.com", "5551004001", "6672",
         "VE-10015", "8 Industrial Pkwy", "Springfield", "IL", "62704",
         "Zone D", "active", None, None, None, None, None,
         "commercial", "current"),
        (16, "Peter", "Garcia", "peter.g@email.com", "5551004002", "8809",
         "VE-10016", "21 Factory Rd", "Springfield", "IL", "62704",
         "Zone D", "active", None, None, None, None, None,
         "residential", "past_due"),
        (17, "Quinn", "Wright", "quinn.w@email.com", "5551004003", "1146",
         "VE-10017", "34 Warehouse Dr", "Springfield", "IL", "62704",
         "Zone D", "pending_stop", None, None, None, None, None,
         "residential", "current"),
        (18, "Rachel", "Adams", "rachel.a@email.com", "5551004004", "3373",
         "VE-10018", "47 Mill St", "Springfield", "IL", "62704",
         "Zone D", "disconnected", None, None, None, None, None,
         "residential", "collections"),

        # Zone E - Westfield (4)
        (19, "Sam", "Turner", "sam.t@email.com", "5551005001", "5500",
         "VE-10019", "12 Suburban Way", "Springfield", "IL", "62705",
         "Zone E", "active", None, None, None, None, None,
         "residential", "current"),
        (20, "Tina", "Jackson", "tina.j@email.com", "5551005002", "7737",
         "VE-10020", "25 Meadow Ln", "Springfield", "IL", "62705",
         "Zone E", "active", None, None, None, None, None,
         "residential", "current"),
        (21, "Umar", "Sheikh", "umar.s@email.com", "5551005003", "9964",
         "VE-10021", "38 Willow Ct", "Springfield", "IL", "62705",
         "Zone E", "pending_start", None, None, None, None, None,
         "residential", "current"),
        (22, "Vera", "Collins", "vera.c@email.com", "5551005004", "2291",
         "VE-10022", "51 Park Ave", "Springfield", "IL", "62705",
         "Zone E", "pending_move",
         "77 River Rd", "Springfield", "IL", "62703", "Zone C",
         "residential", "current"),

        # Zone F - Eastbrook (4)
        (23, "Will", "Foster", "will.f@email.com", "5551006001", "4428",
         "VE-10023", "3 Rural Rt 1", "Springfield", "IL", "62706",
         "Zone F", "active", None, None, None, None, None,
         "residential", "current"),
        (24, "Xena", "Romero", "xena.r@email.com", "5551006002", "6655",
         "VE-10024", "16 Farm Rd", "Springfield", "IL", "62706",
         "Zone F", "active", None, None, None, None, None,
         "residential", "current"),
        (25, "Yuri", "Popov", "yuri.p@email.com", "5551006003", "8882",
         "VE-10025", "29 County Line Rd", "Springfield", "IL", "62706",
         "Zone F", "pending_start", None, None, None, None, None,
         "residential", "current"),
        (26, "Zara", "Okafor", "zara.o@email.com", "5551006004", "1119",
         "VE-10026", "42 Hilltop Dr", "Springfield", "IL", "62706",
         "Zone F", "pending_stop", None, None, None, None, None,
         "residential", "current"),
    ]

    for cust in customers:
        c.execute("""
            INSERT INTO customers (
                customer_id, first_name, last_name, email, phone, pin,
                account_number, service_address, city, state, zip, zone,
                service_status, new_service_address, new_city, new_state, new_zip, new_zone,
                rate_plan, account_status, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (*cust, now_iso, now_iso))

    # ── Billing ────────────────────────────────────────────────────
    active_ids = [cust[0] for cust in customers if cust[12] in ("active", "pending_move", "pending_stop")]

    billing_periods = []
    for offset in range(3):
        d = now - timedelta(days=30 * offset)
        billing_periods.append(d.strftime("%Y-%m"))

    random.seed(42)

    for cid in active_ids:
        base_usage = random.uniform(600, 1500)
        for i, period in enumerate(billing_periods):
            usage = round(base_usage + random.uniform(-100, 100), 1)
            amount = round(usage * RATE_PER_KWH, 2)
            due_date_dt = now - timedelta(days=30 * i) + timedelta(days=15)
            due_date = due_date_dt.strftime("%Y-%m-%d")

            # Determine bill status
            if cid == 100:
                # Brian: current month unpaid, older paid
                status = "unpaid" if i == 0 else "paid"
            elif cid in (3, 7, 12, 16):
                # Past-due customers: most recent overdue
                status = "overdue" if i == 0 else ("unpaid" if i == 1 else "paid")
            else:
                status = "paid" if i > 0 else random.choice(["paid", "unpaid"])

            c.execute("""
                INSERT INTO billing (customer_id, billing_period, usage_kwh, rate_per_kwh, amount_due, due_date, status)
                VALUES (?,?,?,?,?,?,?)
            """, (cid, period, usage, RATE_PER_KWH, amount, due_date, status))

    # Make Brian's current bill ~$142.50
    c.execute("""
        UPDATE billing SET usage_kwh=1187.5, amount_due=142.50
        WHERE bill_id = (
            SELECT bill_id FROM billing
            WHERE customer_id=100 AND status='unpaid'
            ORDER BY bill_id DESC LIMIT 1
        )
    """)

    # ── Payments ───────────────────────────────────────────────────
    # Add payments for paid bills
    c.execute("SELECT bill_id, customer_id, amount_due, due_date FROM billing WHERE status='paid'")
    paid_bills = c.fetchall()

    for bill in paid_bills:
        conf = "VE-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
        pay_date_dt = datetime.strptime(bill["due_date"], "%Y-%m-%d") - timedelta(days=random.randint(1, 10))
        c.execute("""
            INSERT INTO payments (customer_id, amount, payment_method, confirmation_number, payment_date, bill_id)
            VALUES (?,?,?,?,?,?)
        """, (bill["customer_id"], bill["amount_due"],
              random.choice(["credit_card", "bank_transfer", "phone_payment"]),
              conf, pay_date_dt.strftime("%Y-%m-%d"), bill["bill_id"]))

    # ── Outages ────────────────────────────────────────────────────
    three_hours_ago = (now - timedelta(hours=3)).isoformat()
    one_hour_ago = (now - timedelta(hours=1)).isoformat()
    four_hours_out = (now + timedelta(hours=4)).isoformat()
    two_hours_out = (now + timedelta(hours=2)).isoformat()
    tomorrow_2am = (now.replace(hour=2, minute=0, second=0) + timedelta(days=1)).isoformat()
    tomorrow_4am = (now.replace(hour=4, minute=0, second=0) + timedelta(days=1)).isoformat()

    outages = [
        ("Zone C", "Storm damage - downed power lines", "active", 5, three_hours_ago, four_hours_out, None),
        ("Zone D", "Transformer failure", "active", 4, one_hour_ago, two_hours_out, None),
        ("Zone A", "Scheduled maintenance", "scheduled", 5, now_iso, tomorrow_2am + " to " + tomorrow_4am, None),
    ]

    for outage in outages:
        c.execute("""
            INSERT INTO outages (zone, description, status, affected_customers, reported_at, estimated_restoration, resolved_at)
            VALUES (?,?,?,?,?,?,?)
        """, outage)

    # ── Service Requests ───────────────────────────────────────────
    service_requests = [
        # Pending starts
        (21, "start", "pending", (now + timedelta(days=5)).strftime("%Y-%m-%d"),
         None, "38 Willow Ct", "Springfield", "IL", "62705",
         "New residential service", now_iso, None),
        (25, "start", "pending", (now + timedelta(days=7)).strftime("%Y-%m-%d"),
         None, "29 County Line Rd", "Springfield", "IL", "62706",
         "New residential service", now_iso, None),
        # Pending moves
        (14, "move", "scheduled", (now + timedelta(days=3)).strftime("%Y-%m-%d"),
         "57 Bridge Ave", "120 Westfield Blvd", "Springfield", "IL", "62705",
         "Moving to Zone E", now_iso, None),
        (22, "move", "pending", (now + timedelta(days=10)).strftime("%Y-%m-%d"),
         "51 Park Ave", "77 River Rd", "Springfield", "IL", "62703",
         "Moving to Zone C", now_iso, None),
        # Pending stops
        (17, "stop", "pending", (now + timedelta(days=14)).strftime("%Y-%m-%d"),
         "34 Warehouse Dr", None, None, None, None,
         "Customer moving out of service area", now_iso, None),
        (26, "stop", "scheduled", (now + timedelta(days=7)).strftime("%Y-%m-%d"),
         "42 Hilltop Dr", None, None, None, None,
         "Customer relocating", now_iso, None),
    ]

    for sr in service_requests:
        c.execute("""
            INSERT INTO service_requests (
                customer_id, request_type, status, requested_date,
                current_address, new_address, new_city, new_state, new_zip,
                notes, created_at, completed_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, sr)

    # ── Usage History (30 days per active customer) ────────────────
    for cid in active_ids:
        base_daily = random.uniform(20, 50)
        for day_offset in range(30):
            reading_date = (now - timedelta(days=day_offset)).strftime("%Y-%m-%d")
            usage = round(base_daily + random.uniform(-8, 8), 1)
            c.execute("""
                INSERT INTO usage_history (customer_id, reading_date, usage_kwh)
                VALUES (?,?,?)
            """, (cid, reading_date, usage))

    # ── Seed meta ──────────────────────────────────────────────────
    c.execute("INSERT INTO seed_meta (seed_date) VALUES (?)", (today,))

    conn.commit()
    conn.close()


def ensure_db():
    init_db()
    if needs_seed():
        seed_db()


if __name__ == "__main__":
    ensure_db()
    print("Database initialized and seeded.")
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) as cnt FROM customers")
    print(f"Customers: {c.fetchone()['cnt']}")
    c.execute("SELECT COUNT(*) as cnt FROM billing")
    print(f"Bills: {c.fetchone()['cnt']}")
    c.execute("SELECT COUNT(*) as cnt FROM payments")
    print(f"Payments: {c.fetchone()['cnt']}")
    c.execute("SELECT COUNT(*) as cnt FROM outages")
    print(f"Outages: {c.fetchone()['cnt']}")
    c.execute("SELECT COUNT(*) as cnt FROM service_requests")
    print(f"Service Requests: {c.fetchone()['cnt']}")
    c.execute("SELECT COUNT(*) as cnt FROM usage_history")
    print(f"Usage Readings: {c.fetchone()['cnt']}")
    conn.close()
