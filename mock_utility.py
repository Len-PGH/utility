"""
Mock implementations for all utility client functions.
All operations hit the local SQLite database.
"""

import random
import string
from datetime import datetime
from mock_utility_db import get_db, ensure_db


def _gen_confirmation():
    return "VE-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=8))


def lookup_customer_by_account(account_number):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM customers WHERE account_number = ?", (account_number,))
    row = c.fetchone()
    conn.close()
    if row:
        return {"success": True, "customer": dict(row)}
    return {"success": False, "error": "Account not found"}


def lookup_customer_by_phone(phone):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    # Normalize phone - strip +1 prefix and non-digits
    clean_phone = "".join(ch for ch in phone if ch.isdigit())
    if len(clean_phone) == 11 and clean_phone.startswith("1"):
        clean_phone = clean_phone[1:]
    c.execute("SELECT * FROM customers WHERE phone = ?", (clean_phone,))
    row = c.fetchone()
    conn.close()
    if row:
        return {"success": True, "customer": dict(row)}
    return {"success": False, "error": "No customer found for this phone number"}


def validate_customer_pin(customer_id, pin):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT pin FROM customers WHERE customer_id = ?", (customer_id,))
    row = c.fetchone()
    conn.close()
    if not row:
        return {"success": False, "error": "Customer not found"}
    if row["pin"] == str(pin):
        return {"success": True, "verified": True}
    return {"success": True, "verified": False, "error": "Incorrect PIN"}


def get_customer_balance(customer_id):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT * FROM billing WHERE customer_id = ? AND status IN ('unpaid', 'overdue', 'partial')
        ORDER BY due_date DESC
    """, (customer_id,))
    unpaid = [dict(r) for r in c.fetchall()]
    total_due = sum(b["amount_due"] for b in unpaid)
    c.execute("SELECT account_status FROM customers WHERE customer_id = ?", (customer_id,))
    cust = c.fetchone()
    conn.close()
    return {
        "success": True,
        "total_due": round(total_due, 2),
        "unpaid_bills": unpaid,
        "account_status": cust["account_status"] if cust else "unknown",
    }


def get_billing_history(customer_id, limit=6):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT * FROM billing WHERE customer_id = ?
        ORDER BY billing_period DESC LIMIT ?
    """, (customer_id, limit))
    bills = [dict(r) for r in c.fetchall()]
    conn.close()
    return {"success": True, "bills": bills}


def record_payment(customer_id, amount, payment_method, bill_id=None):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    conf = _gen_confirmation()
    now = datetime.now().isoformat()

    c.execute("""
        INSERT INTO payments (customer_id, amount, payment_method, confirmation_number, payment_date, bill_id)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (customer_id, amount, payment_method, conf, now, bill_id))

    # Update bill status if bill_id provided
    if bill_id:
        c.execute("UPDATE billing SET status = 'paid' WHERE bill_id = ?", (bill_id,))

    # If all bills are paid, update account status
    c.execute("SELECT COUNT(*) as cnt FROM billing WHERE customer_id = ? AND status IN ('unpaid', 'overdue')", (customer_id,))
    remaining = c.fetchone()["cnt"]
    if remaining == 0:
        c.execute("UPDATE customers SET account_status = 'current', updated_at = ? WHERE customer_id = ?",
                  (now, customer_id))

    conn.commit()
    conn.close()
    return {
        "success": True,
        "confirmation_number": conf,
        "amount": amount,
        "payment_method": payment_method,
    }


def report_outage(customer_id, description=None):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    now = datetime.now().isoformat()

    # Get customer's zone
    c.execute("SELECT zone, service_address FROM customers WHERE customer_id = ?", (customer_id,))
    cust = c.fetchone()
    if not cust:
        conn.close()
        return {"success": False, "error": "Customer not found"}

    zone = cust["zone"]

    # Check if there's already an active outage in this zone
    c.execute("SELECT * FROM outages WHERE zone = ? AND status = 'active'", (zone,))
    existing = c.fetchone()

    outage_id = None
    report_status = "new"
    if existing:
        outage_id = existing["outage_id"]
        report_status = "linked"

    desc = description or f"Power outage reported at {cust['service_address']}"
    c.execute("""
        INSERT INTO outage_reports (customer_id, outage_id, description, reported_at, status)
        VALUES (?, ?, ?, ?, ?)
    """, (customer_id, outage_id, desc, now, report_status))

    conn.commit()
    report_id = c.lastrowid
    conn.close()

    result = {
        "success": True,
        "report_id": report_id,
        "zone": zone,
    }
    if existing:
        result["existing_outage"] = True
        result["outage_description"] = existing["description"]
        result["estimated_restoration"] = existing["estimated_restoration"]
    else:
        result["existing_outage"] = False
        result["message"] = "Your report has been logged. A crew will investigate."

    return result


def check_outage_status(zone=None, customer_id=None):
    ensure_db()
    conn = get_db()
    c = conn.cursor()

    if customer_id and not zone:
        c.execute("SELECT zone FROM customers WHERE customer_id = ?", (customer_id,))
        cust = c.fetchone()
        if cust:
            zone = cust["zone"]

    if zone:
        c.execute("SELECT * FROM outages WHERE zone = ? AND status IN ('active', 'scheduled') ORDER BY reported_at DESC", (zone,))
    else:
        c.execute("SELECT * FROM outages WHERE status IN ('active', 'scheduled') ORDER BY reported_at DESC")

    outages = [dict(r) for r in c.fetchall()]
    conn.close()

    return {
        "success": True,
        "zone": zone,
        "outages": outages,
        "has_active_outage": any(o["status"] == "active" for o in outages),
    }


def get_customer_outage_reports(customer_id):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT or2.*, o.description as outage_description, o.status as outage_status,
               o.estimated_restoration
        FROM outage_reports or2
        LEFT JOIN outages o ON or2.outage_id = o.outage_id
        WHERE or2.customer_id = ?
        ORDER BY or2.reported_at DESC
    """, (customer_id,))
    reports = [dict(r) for r in c.fetchall()]
    conn.close()
    return {"success": True, "reports": reports}


def request_start_service(customer_id, address, city, state, zip_code, requested_date, notes=None):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    now = datetime.now().isoformat()

    c.execute("""
        INSERT INTO service_requests (
            customer_id, request_type, status, requested_date,
            current_address, new_address, new_city, new_state, new_zip,
            notes, created_at
        ) VALUES (?, 'start', 'pending', ?, NULL, ?, ?, ?, ?, ?, ?)
    """, (customer_id, requested_date, address, city, state, zip_code,
          notes or "New service request", now))

    c.execute("UPDATE customers SET service_status = 'pending_start', updated_at = ? WHERE customer_id = ?",
              (now, customer_id))

    conn.commit()
    request_id = c.lastrowid
    conn.close()

    return {
        "success": True,
        "request_id": request_id,
        "request_type": "start",
        "status": "pending",
        "requested_date": requested_date,
    }


def request_stop_service(customer_id, requested_date, notes=None):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    now = datetime.now().isoformat()

    c.execute("SELECT service_address FROM customers WHERE customer_id = ?", (customer_id,))
    cust = c.fetchone()
    if not cust:
        conn.close()
        return {"success": False, "error": "Customer not found"}

    c.execute("""
        INSERT INTO service_requests (
            customer_id, request_type, status, requested_date,
            current_address, notes, created_at
        ) VALUES (?, 'stop', 'pending', ?, ?, ?, ?)
    """, (customer_id, requested_date, cust["service_address"],
          notes or "Service disconnection request", now))

    c.execute("UPDATE customers SET service_status = 'pending_stop', updated_at = ? WHERE customer_id = ?",
              (now, customer_id))

    conn.commit()
    request_id = c.lastrowid
    conn.close()

    return {
        "success": True,
        "request_id": request_id,
        "request_type": "stop",
        "status": "pending",
        "requested_date": requested_date,
    }


def request_move_service(customer_id, new_address, new_city, new_state, new_zip, requested_date, notes=None):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    now = datetime.now().isoformat()

    c.execute("SELECT service_address FROM customers WHERE customer_id = ?", (customer_id,))
    cust = c.fetchone()
    if not cust:
        conn.close()
        return {"success": False, "error": "Customer not found"}

    c.execute("""
        INSERT INTO service_requests (
            customer_id, request_type, status, requested_date,
            current_address, new_address, new_city, new_state, new_zip,
            notes, created_at
        ) VALUES (?, 'move', 'pending', ?, ?, ?, ?, ?, ?, ?, ?)
    """, (customer_id, requested_date, cust["service_address"],
          new_address, new_city, new_state, new_zip,
          notes or "Service move request", now))

    c.execute("""
        UPDATE customers SET service_status = 'pending_move',
            new_service_address = ?, new_city = ?, new_state = ?, new_zip = ?,
            updated_at = ?
        WHERE customer_id = ?
    """, (new_address, new_city, new_state, new_zip, now, customer_id))

    conn.commit()
    request_id = c.lastrowid
    conn.close()

    return {
        "success": True,
        "request_id": request_id,
        "request_type": "move",
        "status": "pending",
        "requested_date": requested_date,
        "new_address": f"{new_address}, {new_city}, {new_state} {new_zip}",
    }


def get_service_request_status(customer_id):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT * FROM service_requests WHERE customer_id = ?
        ORDER BY created_at DESC LIMIT 5
    """, (customer_id,))
    requests = [dict(r) for r in c.fetchall()]
    conn.close()
    return {"success": True, "requests": requests}


def get_usage_history(customer_id, days=30):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT * FROM usage_history WHERE customer_id = ?
        ORDER BY reading_date DESC LIMIT ?
    """, (customer_id, days))
    readings = [dict(r) for r in c.fetchall()]

    total = sum(r["usage_kwh"] for r in readings)
    avg = round(total / len(readings), 1) if readings else 0

    conn.close()
    return {
        "success": True,
        "readings": readings[:7],  # return last 7 days detail
        "total_kwh": round(total, 1),
        "average_daily_kwh": avg,
        "days_covered": len(readings),
    }


def log_call(customer_id, call_id, call_type, intent, outcome, summary):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    now = datetime.now().isoformat()
    c.execute("""
        INSERT INTO commlogs (customer_id, call_id, call_type, intent, outcome, summary, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (customer_id, call_id, call_type, intent, outcome, summary, now))
    conn.commit()
    log_id = c.lastrowid
    conn.close()
    return {"success": True, "log_id": log_id}


# ── Dashboard API functions ────────────────────────────────────────

def get_all_customers(search=None, status=None):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    query = "SELECT * FROM customers"
    params = []
    conditions = []

    if search:
        conditions.append("(first_name LIKE ? OR last_name LIKE ? OR account_number LIKE ? OR phone LIKE ?)")
        s = f"%{search}%"
        params.extend([s, s, s, s])

    if status:
        conditions.append("service_status = ?")
        params.append(status)

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    query += " ORDER BY customer_id"
    c.execute(query, params)
    customers = [dict(r) for r in c.fetchall()]
    conn.close()
    return {"success": True, "customers": customers}


def get_customer_detail(customer_id):
    ensure_db()
    conn = get_db()
    c = conn.cursor()

    c.execute("SELECT * FROM customers WHERE customer_id = ?", (customer_id,))
    cust = c.fetchone()
    if not cust:
        conn.close()
        return {"success": False, "error": "Customer not found"}

    c.execute("SELECT * FROM billing WHERE customer_id = ? ORDER BY billing_period DESC", (customer_id,))
    bills = [dict(r) for r in c.fetchall()]

    c.execute("SELECT * FROM payments WHERE customer_id = ? ORDER BY payment_date DESC", (customer_id,))
    payments = [dict(r) for r in c.fetchall()]

    c.execute("SELECT * FROM service_requests WHERE customer_id = ? ORDER BY created_at DESC", (customer_id,))
    requests = [dict(r) for r in c.fetchall()]

    c.execute("SELECT * FROM outage_reports WHERE customer_id = ? ORDER BY reported_at DESC", (customer_id,))
    reports = [dict(r) for r in c.fetchall()]

    conn.close()
    return {
        "success": True,
        "customer": dict(cust),
        "billing": bills,
        "payments": payments,
        "service_requests": requests,
        "outage_reports": reports,
    }


def get_all_outages(status=None):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    if status:
        c.execute("SELECT * FROM outages WHERE status = ? ORDER BY reported_at DESC", (status,))
    else:
        c.execute("SELECT * FROM outages ORDER BY reported_at DESC")
    outages = [dict(r) for r in c.fetchall()]
    conn.close()
    return {"success": True, "outages": outages}


def create_outage(zone, description, affected_customers=0, estimated_restoration=None):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    now = datetime.now().isoformat()

    if not affected_customers:
        c.execute("SELECT COUNT(*) as cnt FROM customers WHERE zone = ? AND service_status = 'active'", (zone,))
        affected_customers = c.fetchone()["cnt"]

    c.execute("""
        INSERT INTO outages (zone, description, status, affected_customers, reported_at, estimated_restoration)
        VALUES (?, ?, 'active', ?, ?, ?)
    """, (zone, description, affected_customers, now, estimated_restoration))
    conn.commit()
    outage_id = c.lastrowid
    conn.close()
    return {"success": True, "outage_id": outage_id}


def update_outage(outage_id, status=None, estimated_restoration=None, resolved_at=None):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    updates = []
    params = []

    if status:
        updates.append("status = ?")
        params.append(status)
    if estimated_restoration:
        updates.append("estimated_restoration = ?")
        params.append(estimated_restoration)
    if resolved_at:
        updates.append("resolved_at = ?")
        params.append(resolved_at)
    elif status == "resolved":
        updates.append("resolved_at = ?")
        params.append(datetime.now().isoformat())

    if not updates:
        conn.close()
        return {"success": False, "error": "No updates provided"}

    params.append(outage_id)
    c.execute(f"UPDATE outages SET {', '.join(updates)} WHERE outage_id = ?", params)
    conn.commit()
    conn.close()
    return {"success": True}


def get_all_service_requests(status=None):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    query = """
        SELECT sr.*, c.first_name, c.last_name, c.account_number
        FROM service_requests sr
        JOIN customers c ON sr.customer_id = c.customer_id
    """
    params = []
    if status:
        query += " WHERE sr.status = ?"
        params.append(status)
    query += " ORDER BY sr.created_at DESC"
    c.execute(query, params)
    requests = [dict(r) for r in c.fetchall()]
    conn.close()
    return {"success": True, "requests": requests}


def get_recent_payments(limit=50):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT p.*, c.first_name, c.last_name, c.account_number
        FROM payments p
        JOIN customers c ON p.customer_id = c.customer_id
        ORDER BY p.payment_date DESC LIMIT ?
    """, (limit,))
    payments = [dict(r) for r in c.fetchall()]
    conn.close()
    return {"success": True, "payments": payments}


def get_dashboard_stats():
    ensure_db()
    conn = get_db()
    c = conn.cursor()

    c.execute("SELECT COUNT(*) as cnt FROM customers")
    total_customers = c.fetchone()["cnt"]

    c.execute("SELECT COUNT(*) as cnt FROM customers WHERE service_status = 'active'")
    active_customers = c.fetchone()["cnt"]

    c.execute("SELECT COUNT(*) as cnt FROM outages WHERE status = 'active'")
    active_outages = c.fetchone()["cnt"]

    c.execute("SELECT COUNT(*) as cnt FROM service_requests WHERE status IN ('pending', 'scheduled')")
    pending_requests = c.fetchone()["cnt"]

    c.execute("SELECT COALESCE(SUM(amount), 0) as total FROM payments")
    total_revenue = round(c.fetchone()["total"], 2)

    c.execute("SELECT COALESCE(SUM(amount_due), 0) as total FROM billing WHERE status IN ('unpaid', 'overdue')")
    outstanding = round(c.fetchone()["total"], 2)

    c.execute("SELECT COUNT(*) as cnt FROM customers WHERE account_status = 'past_due'")
    past_due_count = c.fetchone()["cnt"]

    conn.close()
    return {
        "success": True,
        "total_customers": total_customers,
        "active_customers": active_customers,
        "active_outages": active_outages,
        "pending_requests": pending_requests,
        "total_revenue": total_revenue,
        "outstanding_balance": outstanding,
        "past_due_accounts": past_due_count,
    }


def get_call_logs(limit=50):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT cl.*, c.first_name, c.last_name, c.account_number
        FROM commlogs cl
        LEFT JOIN customers c ON cl.customer_id = c.customer_id
        ORDER BY cl.created_at DESC LIMIT ?
    """, (limit,))
    logs = [dict(r) for r in c.fetchall()]
    conn.close()
    return {"success": True, "logs": logs}


def get_customers_in_zone(zone):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM customers WHERE zone = ? AND service_status = 'active'", (zone,))
    customers = [dict(r) for r in c.fetchall()]
    conn.close()
    return {"success": True, "customers": customers}


def get_past_due_customers(days_overdue=7):
    ensure_db()
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT c.*, b.amount_due, b.due_date, b.bill_id
        FROM customers c
        JOIN billing b ON c.customer_id = b.customer_id
        WHERE b.status IN ('unpaid', 'overdue')
          AND b.due_date <= date('now', ? || ' days')
          AND c.service_status = 'active'
        ORDER BY b.due_date ASC
    """, (f"-{days_overdue}",))
    customers = [dict(r) for r in c.fetchall()]
    conn.close()
    return {"success": True, "customers": customers}


def process_mock_payment(customer_id, amount, card_last_four=None):
    """Mock payment processor callback - simulates credit card charge."""
    result = record_payment(customer_id, amount, "credit_card")
    if card_last_four:
        result["card_last_four"] = card_last_four
    return result
