#!/usr/bin/env python3
"""Volt Electric — Outbound Call Runner.

Schedules and manages outbound calls for outage notifications and payment reminders.
Uses SignalWire REST API to initiate calls that connect to the OutboundAgent at /outbound.
"""

import json
import logging
import threading
import time
from datetime import datetime
from urllib.parse import urlencode

import requests
from apscheduler.schedulers.background import BackgroundScheduler

import config
from mock_utility_db import ensure_db
from utility_client import (
    get_customers_in_zone,
    get_past_due_customers,
    get_all_outages,
)

logger = logging.getLogger("volt-outbound-runner")

# Queue management
call_queue = []
active_calls = 0
queue_lock = threading.Lock()


def _build_swml_url(entry):
    """Build the SWML URL for an outbound call with query params."""
    base = config.SWML_PROXY_URL_BASE or f"http://{config.HOST}:{config.PORT}"

    if config.SWML_BASIC_AUTH_USER:
        # Inject basic auth into URL
        proto, rest = base.split("://", 1)
        base = f"{proto}://{config.SWML_BASIC_AUTH_USER}:{config.SWML_BASIC_AUTH_PASSWORD}@{rest}"

    params = {
        "call_type": entry["type"],
        "customer_id": entry["customer_id"],
        "first_name": entry.get("first_name", ""),
        "last_name": entry.get("last_name", ""),
        "account_number": entry.get("account_number", ""),
    }

    if entry["type"] == "outage_notification":
        params["outage_description"] = entry.get("outage_description", "")
        params["estimated_restoration"] = entry.get("estimated_restoration", "")
    elif entry["type"] == "payment_reminder":
        params["amount_due"] = str(entry.get("amount_due", 0))
        params["due_date"] = entry.get("due_date", "")

    return f"{base}/outbound?{urlencode(params)}"


def _initiate_call(entry):
    """Place an outbound call via SignalWire REST API."""
    global active_calls

    phone = entry["to"]
    name = f"{entry.get('first_name', '')} {entry.get('last_name', '')}".strip()
    swml_url = _build_swml_url(entry)

    if config.MOCK_MODE:
        logger.info(f"[MOCK] Would call {name} at {phone} — {entry['type']}")
        logger.info(f"[MOCK] SWML URL: {swml_url}")
        return True

    if not config.SIGNALWIRE_PROJECT_ID or not config.SIGNALWIRE_TOKEN:
        logger.warning("SignalWire credentials not configured, skipping outbound call")
        return False

    api_url = f"https://{config.SIGNALWIRE_SPACE}/api/calling/calls"
    payload = {
        "command": "dial",
        "params": {
            "from": config.OUTBOUND_CALLER_ID,
            "to": phone,
            "url": swml_url,
        },
    }

    try:
        with queue_lock:
            active_calls += 1
        logger.info(f"Placing outbound call to {name} at {phone}")
        resp = requests.post(
            api_url,
            json=payload,
            auth=(config.SIGNALWIRE_PROJECT_ID, config.SIGNALWIRE_TOKEN),
            headers={"Content-Type": "application/json"},
            timeout=30,
        )
        resp.raise_for_status()
        logger.info(f"Outbound call placed: {resp.status_code}")
        return True
    except Exception as e:
        logger.error(f"Failed to place outbound call to {phone}: {e}")
        return False
    finally:
        with queue_lock:
            active_calls -= 1


def process_queue():
    """Process queued outbound calls respecting concurrency limits."""
    while True:
        with queue_lock:
            if active_calls >= config.MAX_OUTBOUND_CONCURRENT:
                break
            if not call_queue:
                break
            item = call_queue.pop(0)

        _initiate_call(item)
        time.sleep(1)


def queue_outage_notifications(zone=None):
    """Queue outage notification calls for affected zones."""
    ensure_db()
    result = get_all_outages(status="active")
    if not result["success"]:
        return

    for outage in result["outages"]:
        if zone and outage["zone"] != zone:
            continue

        customers_result = get_customers_in_zone(outage["zone"])
        if not customers_result["success"]:
            continue

        for customer in customers_result["customers"]:
            phone = customer.get("phone")
            if not phone:
                continue

            with queue_lock:
                call_queue.append({
                    "to": phone,
                    "type": "outage_notification",
                    "customer_id": customer["customer_id"],
                    "first_name": customer.get("first_name", ""),
                    "last_name": customer.get("last_name", ""),
                    "account_number": customer.get("account_number", ""),
                    "outage_description": outage.get("description", ""),
                    "estimated_restoration": outage.get("estimated_restoration", ""),
                })
            logger.info(f"Queued outage notification for {customer['first_name']} {customer['last_name']}")

    process_queue()


def queue_payment_reminders():
    """Queue payment reminder calls for past-due customers."""
    ensure_db()
    result = get_past_due_customers(days_overdue=config.PAYMENT_REMINDER_DAYS_OVERDUE)
    if not result["success"]:
        return

    for customer in result["customers"]:
        phone = customer.get("phone")
        if not phone:
            continue

        with queue_lock:
            call_queue.append({
                "to": phone,
                "type": "payment_reminder",
                "customer_id": customer["customer_id"],
                "first_name": customer.get("first_name", ""),
                "last_name": customer.get("last_name", ""),
                "account_number": customer.get("account_number", ""),
                "amount_due": customer.get("amount_due", 0),
                "due_date": customer.get("due_date", ""),
            })
        logger.info(f"Queued payment reminder for {customer['first_name']} {customer['last_name']}")

    process_queue()


def get_queue_status():
    """Return current queue status."""
    with queue_lock:
        return {
            "enabled": config.OUTBOUND_ENABLED,
            "queue_length": len(call_queue),
            "active_calls": active_calls,
            "max_concurrent": config.MAX_OUTBOUND_CONCURRENT,
            "queue": [
                {
                    "type": item["type"],
                    "customer_id": item["customer_id"],
                    "to": item["to"],
                }
                for item in call_queue[:10]
            ],
        }


def start_scheduler():
    """Start APScheduler for automated outbound calls."""
    if not config.OUTBOUND_ENABLED:
        logger.info("Outbound calling is disabled")
        return None

    scheduler = BackgroundScheduler()
    scheduler.add_job(
        queue_payment_reminders,
        "cron",
        hour=10, minute=0,
        id="payment_reminders",
        name="Daily payment reminders",
    )
    scheduler.start()
    logger.info("Outbound scheduler started")
    return scheduler


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    ensure_db()

    print("Outbound Runner - Manual Mode")
    print("1. Queue outage notifications")
    print("2. Queue payment reminders")
    print("3. Show queue status")

    choice = input("Select: ").strip()
    if choice == "1":
        z = input("Zone (or blank for all active): ").strip() or None
        queue_outage_notifications(zone=z)
    elif choice == "2":
        queue_payment_reminders()
    elif choice == "3":
        print(json.dumps(get_queue_status(), indent=2))

    print(f"Queue: {json.dumps(get_queue_status(), indent=2)}")
