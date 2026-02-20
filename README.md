# Volt Electric — Voice AI Agent

A voice-powered electric utility customer service agent built on [SignalWire AI Agents](https://github.com/signalwire/signalwire-agents). Customers call in to pay bills (via PAY verb with credit card DTMF), report and check outages, manage service requests (start/stop/move), and check usage. An outbound agent proactively calls customers for outage notifications and payment reminders. A web dashboard shows customers, outages, service requests, and payments.

## Table of Contents

- [Architecture](#architecture)
- [Setup](#setup)
  - [Mock Mode](#mock-mode)
- [Inbound Agent](#inbound-agent)
  - [Caller Recognition and Identity Verification](#caller-recognition-and-identity-verification)
  - [Flow 1: Pay Bill](#flow-1-pay-bill)
  - [Flow 2: Report Outage](#flow-2-report-outage)
  - [Flow 3: Check Outage Status](#flow-3-check-outage-status)
  - [Flow 4: Start Service](#flow-4-start-service)
  - [Flow 5: Stop Service](#flow-5-stop-service)
  - [Flow 6: Move Service](#flow-6-move-service)
  - [Flow 7: Check Usage](#flow-7-check-usage)
  - [Flow 8: Check Service Request Status](#flow-8-check-service-request-status)
  - [Error Recovery and Wrap Up](#error-recovery-and-wrap-up)
  - [Complete Inbound State Machine](#complete-inbound-state-machine)
- [Outbound Agent](#outbound-agent)
  - [Outbound Runner](#outbound-runner)
  - [Outage Notification Flow](#outage-notification-flow)
  - [Payment Reminder Flow](#payment-reminder-flow)
  - [Complete Outbound State Machine](#complete-outbound-state-machine)
- [State Machine Reference](#state-machine-reference)
  - [Inbound Steps](#inbound-steps)
  - [Outbound Steps](#outbound-steps)
- [SWAIG Tools Reference](#swaig-tools-reference)
  - [Inbound Tools (14)](#inbound-tools)
  - [Outbound Tools (6)](#outbound-tools)
- [Utility API Functions](#utility-api-functions)
- [Configuration](#configuration)
- [Dashboard API](#dashboard-api)
- [Testing](#testing)
- [AWS Lambda Deployment](#aws-lambda-deployment)
  - [Prerequisites](#prerequisites)
  - [Quick Deploy](#quick-deploy)
  - [What the Script Does](#what-the-script-does)
  - [Environment Variables on Lambda](#environment-variables-on-lambda)
  - [Lambda-Specific Considerations](#lambda-specific-considerations)
  - [Verifying the Deployment](#verifying-the-deployment)
  - [Connecting to SignalWire](#connecting-to-signalwire)
  - [Updating an Existing Deployment](#updating-an-existing-deployment)
  - [Teardown](#teardown)

## Architecture

```
                     ┌─────────────────────────────────────────────────────┐
                     │                   agent.py                          │
Inbound              │                                                     │
Caller  ──▶  SignalWire  ──▶  VoltElectricAgent (/swml)                    │
                     │              │                                      │
                     │              ├──▶ utility_client.py ──▶ Utility API │
                     │              │         │                            │
                     │              │         └── (or mock_utility.py)     │
                     │              │                                      │
                     │              └──▶ state_store.py (SQLite)           │
                     │                                                     │
                     │  VoltOutboundAgent (/outbound)                      │
                     │              │                                      │
                     │  outbound_runner.py                                 │
                     │     │  APScheduler / manual trigger                 │
                     │     │  Queries outages + past-due customers         │
                     │     └──▶ SignalWire Calls API ──▶ outbound calls    │
                     │                                                     │
                     │  Dashboard API                                      │
                     │     GET  /api/customers, /api/outages, etc.         │
                     │     POST /api/outbound/run                          │
                     │                                                     │
                     │  Web Dashboard                                      │
                     │     Static files from web/                          │
                     └─────────────────────────────────────────────────────┘
```

| File | Purpose |
|------|---------|
| `agent.py` | Main entry point. Defines `VoltElectricAgent` (14 SWAIG tools, state machine, per-call config), registers `VoltOutboundAgent`, dashboard API endpoints, payment processor, and the HTTP server. |
| `outbound_agent.py` | `VoltOutboundAgent` — agent for outbound outage notifications and payment reminder calls. 6 SWAIG tools, simpler state machine. |
| `outbound_runner.py` | Scheduler that queries active outages and past-due customers, builds a call queue, and initiates outbound calls via the SignalWire Calls API. |
| `utility_client.py` | All utility API interactions. 27 API functions. In mock mode, functions are transparently replaced by SQLite equivalents. |
| `config.py` | Environment variable loader. |
| `state_store.py` | SQLite store for transient per-call state (balance lookups, bill selections) and call logs for dashboard. |
| `mock_utility_db.py` | SQLite schema and seed data for mock mode. 9 tables, auto-seeds 27 customers, billing, payments, outages, usage, service requests. |
| `mock_utility.py` | 27 mock functions matching `utility_client.py` signatures. |

## Setup

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Fill in .env values
python agent.py
```

### Mock Mode

Set `MOCK_MODE=true` in `.env` to run entirely against a local SQLite database with no external dependencies. The mock pre-seeds:

- **Brian West** (customer_id 100) — phone `9184249378`, PIN `1977`, account `VE-10100`, $142.50 unpaid balance, Zone A, residential
- **27 customers** across 6 geographic zones (A-F)
- **3 active outages** — Zone C storm damage, Zone D transformer failure, Zone A scheduled maintenance
- **3 months billing history** per active customer (600-1500 kWh/month at $0.12/kWh)
- **30 days daily usage readings** per active customer (20-50 kWh/day)
- **6 service requests** — 2 pending start, 2 pending move, 2 pending stop
- **49 payments** — mix of credit card, bank transfer, phone payments

### Customer Scenarios

| Count | Scenario |
|-------|----------|
| 15 | Active, current accounts (varied balances $0-$300) |
| 4 | Past-due accounts (balances $200-$800, overdue bills) |
| 2 | Disconnected accounts |
| 2 | Pending service start |
| 2 | Pending service move |
| 2 | Pending service stop |

The mock DB auto-refreshes daily so dates never go stale. Delete `volt_electric.db` to force a clean re-seed.

---

## Inbound Agent

The `VoltElectricAgent` handles all inbound customer calls at the `/swml` endpoint.

### Caller Recognition and Identity Verification

Every inbound call hits `_per_call_config()` before the conversation starts. Returning callers are identified by phone number and must verify their identity via 4-digit PIN before proceeding.

```
                         ┌──────────────────┐
                         │   Inbound Call   │
                         └────────┬─────────┘
                                  │
                                  ▼
                    ┌─────────────────────────────┐
                    │ Extract caller phone number │
                    │ from SIP "from" header      │
                    └──────────────┬──────────────┘
                                   │
                                   ▼
                    ┌─────────────────────────────┐
                    │ lookup_customer_by_phone()  │
                    └──────────────┬──────────────┘
                                   │
                          ┌────────┴────────┐
                          │ Customer found? │
                          └────────┬────────┘
                           yes /       \ no
                              /         \
                             ▼           ▼
              ┌──────────────────┐  ┌───────────────────┐
              │ Returning Caller │  │   New Caller      │
              │                  │  │                   │
              │ - Load profile   │  │ - Set is_new=true │
              │ - Greet by name  │  │ - Route to        │
              │ - Skip account   │  │   collect_account │
              │   collection     │  │                   │
              └────────┬─────────┘  └─────────┬─────────┘
                       │                      │
                       ▼                      ▼
              ┌────────────────┐     ┌─────────────────────┐
              │ verify_pin     │     │ collect_account     │
              │                │     │ (gather_info)       │
              │"Can you provide│     │                     │
              │ your 4-digit   │     │ "What's your        │
              │ PIN?"          │     │  account number?"   │
              │                │     │                     │
              │ validate_pin   │     └──────────┬──────────┘
              └────────┬───────┘                │
                       │                        ▼
               match /     \ mismatch  ┌─────────────────┐
                    /       \          │ lookup_account  │
                   ▼         ▼         │                 │
          ┌────────────────┐  ┌──────────────────┐       │
          │ identify_intent│  │ verify_pin       │       │ lookup_customer
          └────────────────┘  │ (retry, max 3)   │       └────────┬────────┘
                              └──────────────────┘                │
                                                                  ▼
                                                         ┌────────────────┐
                                                         │ verify_pin     │
                                                         └────────────────┘
```

### Flow 1: Pay Bill

Check balance, present unpaid bills, and process credit card payment via DTMF.

```
┌──────────────────┐     ┌────────────────────────────────────────────────┐
│ identify_intent  │────▶│ check_balance                                  │
│                  │     │                                                │
│ route_intent     │     │ get_balance                                    │
│ (intent=         │     │ "Your current balance is $142.50.              │
│  "pay_bill" or   │     │  You have 1 unpaid bill.                       │
│  "check_balance")│     │  Would you like to make a payment?"            │
└──────────────────┘     └───────────────────┬────────────────────────────┘
                                             │
                                    yes /         \ no
                                       /           \
                                      ▼             ▼
                        ┌──────────────────┐  ┌──────────────────┐
                        │ process_payment  │  │ wrap_up          │
                        │                  │  └──────────────────┘
                        │ PAY verb:        │
                        │ - Credit card    │
                        │   via DTMF       │
                        │ - Card number    │
                        │ - Security code  │
                        │ - Postal code    │
                        │ - Connector URL: │
                        │   /payment-      │
                        │   processor      │
                        └────────┬─────────┘
                                 │
                                 ▼
                        ┌──────────────────┐
                        │ wrap_up          │
                        └──────────────────┘
```

### Flow 2: Report Outage

File an outage report. If there's already an active outage in the customer's zone, the report is linked to it.

```
┌──────────────────┐     ┌─────────────────────────────────────────────┐
│ identify_intent  │────▶│ report_outage                               │
│                  │     │                                             │
│ route_intent     │     │ report_outage tool                          │
│ (intent=         │     │ "What's happening? Complete outage,         │
│  "report_outage")│     │  flickering...?"                            │
└──────────────────┘     └───────────────────┬─────────────────────────┘
                                             │
                                  ┌──────────┴──────────┐
                                  │  Existing outage?   │
                                  └──────────┬──────────┘
                                   yes /         \ no
                                      /           \
                                     ▼             ▼
                      ┌──────────────────┐  ┌──────────────────┐
                      │ "We already have │  │ "Your report     │
                      │  an active outage│  │  #123 has been   │
                      │  in your area:   │  │  filed for       │
                      │  Storm damage.   │  │  Zone B."        │
                      │  Your report has │  └────────┬─────────┘
                      │  been linked."   │           │
                      └────────┬─────────┘           │
                               │                     │
                               └──────────┬──────────┘
                                          │
                                          ▼
                                 ┌──────────────────┐
                                 │ wrap_up          │
                                 └──────────────────┘
```

### Flow 3: Check Outage Status

Check for active outages in the customer's geographic zone.

```
┌──────────────────┐     ┌─────────────────────────────────────────────┐
│ identify_intent  │────▶│ check_outage                                │
│                  │     │                                             │
│ route_intent     │     │ check_outage_status tool                    │
│ (intent=         │     └───────────────────┬─────────────────────────┘
│  "check_outage") │                         │
└──────────────────┘              ┌──────────┴──────────┐
                                  │  Active outages?    │
                                  └──────────┬──────────┘
                                   yes /         \ no
                                      /           \
                                     ▼             ▼
                      ┌──────────────────┐  ┌──────────────────────┐
                      │ "Storm damage —  │  │ "No active outages   │
                      │  downed power    │  │  in Zone B. Want to  │
                      │  lines. ETA:     │  │  file a report?"     │
                      │  4 hours."       │  └──────────┬───────────┘
                      └────────┬─────────┘             │
                               │                       │
                               └──────────┬────────────┘
                                          │
                                          ▼
                               ┌──────────────────┐
                               │ wrap_up (or      │
                               │ report_outage)   │
                               └──────────────────┘
```

### Flow 4: Start Service

Collect new address via `gather_info`, then submit a service start request.

```
┌──────────────────┐     ┌──────────────────────────────────┐     ┌──────────────────┐
│ identify_intent  │────▶│ collect_start_details (gather)   │────▶│ submit_start     │
│                  │     │                                  │     │                  │
│ route_intent     │     │ Questions:                       │     │ request_start_   │
│ (intent=         │     │  1. Address                      │     │ service          │
│  "start_service")│     │  2. City                         │     │                  │
└──────────────────┘     │  3. State (2-letter abbrev)      │     │ "Request #7      │
                         │  4. ZIP code                     │     │  submitted.      │
                         │  5. Requested date (confirm)     │     │  Service starts  │
                         └──────────────────────────────────┘     │  at 99 Test St   │
                                                                  │  on 2026-04-01." │
                                                                  └────────┬─────────┘
                                                                           │
                                                                           ▼
                                                                  ┌──────────────────┐
                                                                  │ wrap_up          │
                                                                  └──────────────────┘
```

### Flow 5: Stop Service

Collect disconnection date and optional reason, then submit.

```
┌──────────────────┐     ┌──────────────────────────────────┐     ┌──────────────────┐
│ identify_intent  │────▶│ collect_stop_details (gather)    │────▶│ submit_stop      │
│                  │     │                                  │     │                  │
│ route_intent     │     │ Questions:                       │     │ request_stop_    │
│ (intent=         │     │  1. Requested date (confirm)     │     │ service          │
│  "stop_service") │     │  2. Reason (optional)            │     └────────┬─────────┘
└──────────────────┘     └──────────────────────────────────┘              │
                                                                           ▼
                                                                  ┌──────────────────┐
                                                                  │ wrap_up          │
                                                                  └──────────────────┘
```

### Flow 6: Move Service

Collect new address and move date, then submit.

```
┌──────────────────┐     ┌──────────────────────────────────┐     ┌──────────────────┐
│ identify_intent  │────▶│ collect_move_details (gather)    │────▶│ submit_move      │
│                  │     │                                  │     │                  │
│ route_intent     │     │ Questions:                       │     │ request_move_    │
│ (intent=         │     │  1. New address                  │     │ service          │
│  "move_service") │     │  2. New city                     │     │                  │
└──────────────────┘     │  3. New state (2-letter abbrev)  │     │ "Request #8      │
                         │  4. New ZIP                      │     │  submitted.      │
                         │  5. Move date (confirm)          │     │  Service moves   │
                         └──────────────────────────────────┘     │  to 800 Elm St." │
                                                                  └────────┬─────────┘
                                                                           │
                                                                           ▼
                                                                  ┌──────────────────┐
                                                                  │ wrap_up          │
                                                                  └──────────────────┘
```

### Flow 7: Check Usage

Pull recent usage data and present a summary.

```
┌──────────────────┐     ┌───────────────────────────────────────────────┐
│ identify_intent  │────▶│ check_usage                                   │
│                  │     │                                               │
│ route_intent     │     │ get_usage_history                             │
│ (intent=         │     │ "Your usage over the last 30 days:            │
│  "check_usage")  │     │  Total: 852.4 kWh.                            │
│                  │     │  Average: 28.4 kWh/day.                       │
└──────────────────┘     │  Recent: Feb 19: 33 kWh, Feb 18: 28.7 kWh..." │
                         └───────────────────┬───────────────────────────┘
                                             │
                                             ▼
                                    ┌──────────────────┐
                                    │ wrap_up          │
                                    └──────────────────┘
```

### Flow 8: Check Service Request Status

Check pending service requests for the customer.

```
┌──────────────────┐     ┌──────────────────────────────────────────────┐
│ identify_intent  │────▶│ check_service_status                         │
│                  │     │                                              │
│ (from wrap_up    │     │ get_service_request_status                   │
│  or restart)     │     │ "You have 1 service request:                 │
│                  │     │  Start (#7): Pending, scheduled for          │
└──────────────────┘     │  2026-04-01."                                │
                         └───────────────────┬──────────────────────────┘
                                             │
                                             ▼
                                    ┌──────────────────┐
                                    │ wrap_up          │
                                    └──────────────────┘
```

### Error Recovery and Wrap Up

Every flow ends at `wrap_up`. The `restart` tool returns to intent identification for multi-task calls.

```
┌────────────────────────┐          ┌────────────────────────┐
│   wrap_up              │          │   identify_intent      │
│                        │          │                        │
│ "Is there anything     │          │ "How can I help you    │
│  else I can help       │◀─restart─│  today?"               │
│  you with?"            │          │                        │
│                        │          │ route_intent           │
│ log_call → end call    │          └────────────────────────┘
└────────────────────────┘
```

### Complete Inbound State Machine

```
                                    ┌──────────┐
                                    │ greeting │
                                    └────┬─────┘
                              new /      \ returning
                                 /        \
                                ▼          ▼
              ┌──────────────────────┐  ┌──────────────────┐
              │ collect_account      │  │ verify_pin       │
              │ (gather_info:        │  │ (gather_info:    │
              │  account_number)     │  │  4-digit PIN)    │
              └──────────┬───────────┘  └────────┬─────────┘
                         │                       │
                         ▼                       │
              ┌──────────────────┐               │
              │ lookup_account   │               │
              │ lookup_customer  │               │
              └──────────┬───────┘               │
                         │                       │
                         ▼                       │
              ┌──────────────────┐               │
              │ verify_pin       │               │
              └──────────┬───────┘               │
                         │                       │
                         ▼                       │
              ┌──────────────────┐               │
              │ validate_pin_step│               │
              │ validate_pin     │               │
              └──────────┬───────┘               │
                         │                       │
                         └──────────┬────────────┘
                                    │
                                    ▼
                  ┌───────────────────────────────────┐
                  │         identify_intent           │◀─────────────────────┐
                  │                                   │                      │
                  │  route_intent                     │                      │
                  └──┬─────┬──────┬──────┬────────────┘                      │
                     │     │      │      │                                   │
                   bill  outage  svc   usage                                 │
                     │     │      │      │                                   │
                     ▼     ▼      ▼      ▼                                   │
      ┌──────────────┐ ┌────────┐ ┌──────────┐ ┌──────────┐                  │
      │check_balance │ │report_ │ │collect_  │ │check_    │                  │
      │              │ │outage  │ │start/    │ │usage     │                  │
      │get_balance   │ │        │ │stop/move │ │          │                  │
      │process_      │ │check_  │ │_details  │ │check_    │                  │
      │payment (PAY) │ │outage  │ │(gather)  │ │service_  │                  │
      └──────┬───────┘ └───┬────┘ └────┬─────┘ │status    │                  │
             │             │           │       └─────┬────┘                  │
             │             │           ▼             │                       │
             │             │   ┌────────────────┐    │                       │
             │             │   │ submit_start/  │    │                       │
             │             │   │ stop/move      │    │                       │
             │             │   │ request_*_     │    │                       │
             │             │   │ service        │    │                       │
             │             │   └──────┬─────────┘    │                       │
             │             │          │              │                       │
             ▼             ▼          ▼              ▼                       │
           ┌──────────────────────────────────────────────┐                  │
           │                    wrap_up                   │── restart ───────┘
           │                                              │
           │  log_call → end call                         │
           └──────────────────────────────────────────────┘
```

---

## Outbound Agent

The `VoltOutboundAgent` handles proactive outbound calls to customers at the `/outbound` endpoint. It notifies customers about outages and reminds them about past-due payments.

### Outbound Runner

The `outbound_runner.py` manages the outbound call queue:

```
┌─────────────────────────────────────────────────────────────────────┐
│  outbound_runner.py                                                 │
│                                                                     │
│  ┌────────────────────┐                                             │
│  │ APScheduler        │  Cron: daily at 10:00 AM                    │
│  │ (or manual trigger │  POST /api/outbound/run                     │
│  │  via dashboard)    │                                             │
│  └─────────┬──────────┘                                             │
│            │                                                        │
│            ▼                                                        │
│  ┌───────────────────────────────────────────┐                      │
│  │ 1. Build outage notification queue        │                      │
│  │    get_all_outages(status="active")       │                      │
│  │    get_customers_in_zone(zone)            │                      │
│  └─────────┬─────────────────────────────────┘                      │
│            │                                                        │
│            ▼                                                        │
│  ┌───────────────────────────────────────────┐                      │
│  │ 2. Build payment reminder queue           │                      │
│  │    get_past_due_customers(days_overdue=7) │                      │
│  └─────────┬─────────────────────────────────┘                      │
│            │                                                        │
│            ▼                                                        │
│  ┌───────────────────────────────────────────┐                      │
│  │ 3. For each entry (max concurrent: 2)     │                      │
│  │    POST SignalWire Calls API              │                      │
│  │    {"command":"dial", "params":{          │                      │
│  │      "to": customer_phone,                │                      │
│  │      "url": "https://u:p@host/outbound    │                      │
│  │             ?call_type=outage_notification │                     │
│  │             &customer_id=10&first_name=..."│                     │
│  │    }}                                     │                      │
│  └───────────────────────────────────────────┘                      │
└─────────────────────────────────────────────────────────────────────┘
```

The SWML URL includes basic auth credentials so SignalWire can authenticate when fetching the agent configuration. Query parameters (`call_type`, `customer_id`, `first_name`, `outage_description`, `amount_due`, etc.) inject context into the outbound agent's `_per_call_config()`.

In mock mode, calls are logged instead of actually initiated.

### Outage Notification Flow

```
┌────────────────────────┐
│ greeting               │
│                        │
│ "Hi {name}, this is    │
│  Volt Electric calling │
│  about an outage in    │
│  your area."           │
└───────────┬────────────┘
            │
            ▼
┌────────────────────────────────────────────┐
│ outage_notification                        │
│                                            │
│ deliver_outage_info                        │
│ "Our crews are working to resolve          │
│  {description}. Estimated restoration:     │
│  {eta}. We apologize for the               │
│  inconvenience."                           │
└───────────┬────────────────────────────────┘
            │
            ▼
┌───────────────────────┐
│ log_and_end           │
│                       │
│ log_outbound_call     │
│ "Thank you for your   │
│  time. Goodbye!"      │
└───────────────────────┘
```

### Payment Reminder Flow

```
┌────────────────────────┐
│ greeting               │
│                        │
│ "Hi {name}, this is    │
│  Volt Electric calling │
│  regarding your        │
│  account balance."     │
└───────────┬────────────┘
            │
            ▼
┌──────────────────────────────────────────────┐
│ payment_reminder                             │
│                                              │
│ offer_payment_outbound                       │
│ "Your current outstanding balance is         │
│  $292.33. Would you like to make a           │
│  payment over the phone?"                    │
└───────────┬──────────────────────────────────┘
            │
            ├─── "Yes" ──▶ process_payment_outbound ──────┐
            │              (PAY verb via DTMF)            │
            │                                             │
            └─── "No" ──▶ decline_payment ───────────┐    │
                          "No problem. You can pay   │    │
                           online, call back, or     │    │
                           mail a check."            │    │
                                                     │    │
                                                     └────┘
                                                       │
                                                       ▼
                                         ┌───────────────────────┐
                                         │ log_and_end           │
                                         │                       │
                                         │ log_outbound_call     │
                                         │ "Thank you. Goodbye!" │
                                         └───────────────────────┘
```

### Complete Outbound State Machine

```
                                    ┌──────────┐
                                    │ greeting │
                                    └────┬─────┘
                    outage_notification /    \ payment_reminder
                                       /      \
                                      ▼        ▼
                     ┌──────────────────┐  ┌────────────────────┐
                     │outage_           │  │ payment_reminder   │
                     │notification      │  │                    │
                     │                  │  │ offer_payment_     │
                     │ deliver_outage_  │  │ outbound           │
                     │ info             │  │                    │
                     └──────┬───────────┘  └──┬─────┬───────────┘
                            │                 │     │
                            │           process  decline
                            │           payment  payment
                            │                 │     │
                            └─────────────────┴─────┘
                                       │
                                       ▼
                          ┌────────────────────────┐
                          │     log_and_end        │
                          │                        │
                          │ log_outbound_call      │
                          └────────────────────────┘

                          ┌───────────────────┐
                          │ unable_to_reach   │ (reachable from any step
                          │                   │  if voicemail/no answer)
                          │ → log_and_end     │
                          └───────────────────┘
```

---

## State Machine Reference

### Inbound Steps

| Step | Mode | Functions Available | Valid Next Steps |
|------|------|--------------------|-----------------|
| `greeting` | -- | none | `collect_account`, `verify_pin` |
| `collect_account` | gather_info | none | `lookup_account` |
| `lookup_account` | tool | `lookup_customer` | `verify_pin` |
| `verify_pin` | gather_info | none | `validate_pin_step` |
| `validate_pin_step` | tool | `validate_pin` | `identify_intent`, `verify_pin` |
| `identify_intent` | tool | `route_intent` | `check_balance`, `report_outage`, `check_outage`, `collect_start_details`, `collect_stop_details`, `collect_move_details`, `check_usage`, `check_service_status` |
| `check_balance` | tool | `get_balance`, `process_payment` | `wrap_up`, `identify_intent` |
| `report_outage` | tool | `report_outage` | `wrap_up`, `identify_intent` |
| `check_outage` | tool | `check_outage_status` | `report_outage`, `wrap_up`, `identify_intent` |
| `collect_start_details` | gather_info | none | `submit_start` |
| `submit_start` | tool | `request_start_service` | `wrap_up`, `identify_intent` |
| `collect_stop_details` | gather_info | none | `submit_stop` |
| `submit_stop` | tool | `request_stop_service` | `wrap_up`, `identify_intent` |
| `collect_move_details` | gather_info | none | `submit_move` |
| `submit_move` | tool | `request_move_service` | `wrap_up`, `identify_intent` |
| `check_usage` | tool | `get_usage_history` | `wrap_up`, `identify_intent` |
| `check_service_status` | tool | `get_service_request_status` | `wrap_up`, `identify_intent` |
| `wrap_up` | tool | `log_call`, `restart` | `identify_intent` |

### Outbound Steps

| Step | Mode | Functions Available | Valid Next Steps |
|------|------|--------------------|-----------------|
| `greeting` | -- | none | `outage_notification`, `payment_reminder` |
| `outage_notification` | tool | `deliver_outage_info` | `log_and_end` |
| `payment_reminder` | tool | `offer_payment_outbound`, `process_payment_outbound`, `decline_payment` | `log_and_end` |
| `log_and_end` | tool | `log_outbound_call`, `unable_to_reach` | -- |

---

## SWAIG Tools Reference

### Inbound Tools

| # | Tool | Parameters | What It Does |
|---|------|-----------|--------------|
| 1 | `route_intent` | `intent` (pay_bill/report_outage/check_outage/start_service/stop_service/move_service/check_balance/check_usage) | Classifies intent, routes to correct flow |
| 2 | `lookup_customer` | `account_number` (VE-XXXXX) | Finds customer by account number |
| 3 | `validate_pin` | `customer_id`, `pin` | Verifies 4-digit security PIN |
| 4 | `get_balance` | `customer_id` | Returns balance, unpaid bills, account status |
| 5 | `process_payment` | `customer_id`, `amount`, `bill_id` (opt) | PAY verb — credit card via DTMF |
| 6 | `report_outage` | `customer_id`, `description` (opt) | Files outage report, links to existing outage if any |
| 7 | `check_outage_status` | `customer_id` | Checks active/scheduled outages in customer's zone |
| 8 | `request_start_service` | `customer_id`, `address`, `city`, `state`, `zip_code`, `requested_date` | Submits new service start request |
| 9 | `request_stop_service` | `customer_id`, `requested_date`, `notes` (opt) | Submits service disconnection request |
| 10 | `request_move_service` | `customer_id`, `new_address`, `new_city`, `new_state`, `new_zip`, `requested_date` | Submits service move request |
| 11 | `get_usage_history` | `customer_id` | Returns 30-day usage summary and daily readings |
| 12 | `get_service_request_status` | `customer_id` | Checks pending service requests |
| 13 | `log_call` | `customer_id`, `intent`, `outcome`, `summary` | Logs call to commlogs + local DB |
| 14 | `restart` | -- | Returns to intent identification for multi-task calls |

### Outbound Tools

| # | Tool | Parameters | What It Does |
|---|------|-----------|--------------|
| 1 | `deliver_outage_info` | `customer_id`, `outage_description`, `estimated_restoration` | Presents outage details and ETA |
| 2 | `offer_payment_outbound` | `customer_id` | Presents balance, offers to take payment |
| 3 | `process_payment_outbound` | `customer_id`, `amount` | PAY verb for outbound payment collection |
| 4 | `decline_payment` | `customer_id`, `reason` | Logs declined payment, offers alternatives |
| 5 | `unable_to_reach` | `customer_id`, `reason` (voicemail/no_answer/wrong_number) | Logs failed contact attempt |
| 6 | `log_outbound_call` | `customer_id`, `outcome`, `summary` | Records call result |

---

## Utility API Functions

All functions in `utility_client.py`. In mock mode, functions are replaced by SQLite equivalents in `mock_utility.py`.

### Customer

| Function | Description |
|----------|-------------|
| `lookup_customer_by_account(account_number)` | Find customer by account number (VE-XXXXX) |
| `lookup_customer_by_phone(phone)` | Find customer by phone number |
| `validate_customer_pin(customer_id, pin)` | Verify 4-digit security PIN |

### Billing & Payments

| Function | Description |
|----------|-------------|
| `get_customer_balance(customer_id)` | Total due, unpaid bills, account status |
| `get_billing_history(customer_id, limit)` | Past billing records |
| `record_payment(customer_id, amount, method, bill_id)` | Record a payment |
| `process_mock_payment(customer_id, amount, card_last_four)` | Mock payment processor |

### Outages

| Function | Description |
|----------|-------------|
| `report_outage(customer_id, description)` | File outage report, link to existing if found |
| `check_outage_status(zone, customer_id)` | Active/scheduled outages for a zone |
| `get_customer_outage_reports(customer_id)` | Customer's filed outage reports |

### Service Requests

| Function | Description |
|----------|-------------|
| `request_start_service(customer_id, address, ...)` | Submit service start request |
| `request_stop_service(customer_id, date, notes)` | Submit disconnection request |
| `request_move_service(customer_id, new_addr, ...)` | Submit move request |
| `get_service_request_status(customer_id)` | Check pending requests |

### Usage

| Function | Description |
|----------|-------------|
| `get_usage_history(customer_id, days)` | Daily readings, totals, averages |

### Communication

| Function | Description |
|----------|-------------|
| `log_call(customer_id, call_id, type, intent, outcome, summary)` | Log interaction to commlogs |

### Dashboard / Admin

| Function | Description |
|----------|-------------|
| `get_all_customers(search, status)` | All customers (filterable) |
| `get_customer_detail(customer_id)` | Customer + billing + payments + requests |
| `get_all_outages(status)` | All outages |
| `create_outage(zone, description, ...)` | Create outage manually |
| `update_outage(outage_id, status, ...)` | Update/resolve outage |
| `get_all_service_requests(status)` | All service requests |
| `get_recent_payments(limit)` | Recent payment log |
| `get_dashboard_stats()` | Aggregate statistics |
| `get_call_logs(limit)` | Call log history |
| `get_customers_in_zone(zone)` | Customers in a geographic zone |
| `get_past_due_customers(days_overdue)` | Customers with overdue balances |

---

## Configuration

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `MOCK_MODE` | No | `true` | Use local SQLite instead of real API |
| `SIGNALWIRE_PROJECT_ID` | Yes | -- | SignalWire project ID |
| `SIGNALWIRE_TOKEN` | Yes | -- | SignalWire API token |
| `SIGNALWIRE_SPACE` | Yes | -- | SignalWire space (e.g., `yourspace.signalwire.com`) |
| `SIGNALWIRE_PHONE_NUMBER` | Yes | -- | Inbound phone number |
| `SWML_BASIC_AUTH_USER` | No | `admin` | Basic auth user for SWML webhook |
| `SWML_BASIC_AUTH_PASSWORD` | No | `admin` | Basic auth password for SWML webhook |
| `SWML_PROXY_URL_BASE` | No | -- | Proxy/tunnel URL (e.g., ngrok) |
| `COMPANY_NAME` | No | `Volt Electric` | Company name used in greetings |
| `RATE_PER_KWH` | No | `0.12` | Electricity rate per kWh |
| `AI_MODEL` | No | `gpt-oss-120b` | AI model for conversation |
| `AI_TOP_P` | No | `0.5` | Top-p sampling parameter |
| `AI_TEMPERATURE` | No | `0.5` | Temperature parameter |
| `HOST` | No | `0.0.0.0` | Server bind address |
| `PORT` | No | `3000` | Server port |
| `OUTBOUND_ENABLED` | No | `false` | Enable the outbound call scheduler |
| `OUTBOUND_CALLER_ID` | No | -- | Caller ID for outbound (defaults to `SIGNALWIRE_PHONE_NUMBER`) |
| `MAX_OUTBOUND_CONCURRENT` | No | `2` | Max simultaneous outbound calls |
| `PAYMENT_REMINDER_DAYS_OVERDUE` | No | `7` | Days overdue before payment reminder |

*SignalWire credentials not required when `MOCK_MODE=true`*

---

## Dashboard API

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/stats` | GET | Dashboard statistics (totals, revenue, active outages) |
| `/api/customers` | GET | Customer list (supports `?search=` and `?status=`) |
| `/api/customers/{id}` | GET | Customer detail + billing + payments + requests |
| `/api/outages` | GET | All outages (active + resolved) |
| `/api/outages` | POST | Create new outage |
| `/api/outages/{id}` | PUT | Update/resolve outage |
| `/api/service-requests` | GET | Service requests (filterable by `?status=`) |
| `/api/payments` | GET | Recent payments |
| `/api/calls` | GET | Call log history |
| `/api/phone` | GET | Inbound phone number |
| `/api/outbound/status` | GET | Outbound runner queue status |
| `/api/outbound/run` | POST | Manually trigger outbound calls |
| `/payment-processor` | POST | Mock payment processor for PAY verb callback |
| `/health` | GET | Health check |

---

## Testing

Run the SWAIG flow test harness to verify all 20 tools across both agents:

```bash
./test_flow.sh           # run all tests
./test_flow.sh --debug   # verbose output showing swaig-test commands and responses
```

The test harness uses `swaig-test` with persistent call state (`--call-id`) and injected global data (`--custom-data`) to simulate complete conversation flows:

| Section | What It Tests |
|---------|--------------|
| 1 | `route_intent` — all 8 intents with step transitions |
| 2 | `lookup_customer` — valid account, invalid, empty |
| 3 | `validate_pin` — correct, wrong, short, via global_data |
| 4 | `get_balance` — Brian ($142.50), Alice, Carol (past due), via global_data |
| 5 | `process_payment` — PAY verb invocation with connector URL |
| 6 | `report_outage` — existing outage zone, new outage, no description |
| 7 | `check_outage_status` — active outage (Zone C), no outage (Zone B) |
| 8 | `request_start_service` — full submission, missing fields |
| 9 | `request_stop_service` — with date, without date |
| 10 | `request_move_service` — full submission, missing fields |
| 11 | `get_usage_history` — direct and via global_data |
| 12 | `get_service_request_status` — has requests, no requests |
| 13 | `log_call` + `restart` — utility tools |
| 14 | Outbound — `deliver_outage_info` |
| 15 | Outbound — `offer_payment_outbound`, `process_payment_outbound`, `decline_payment` |
| 16 | Outbound — `unable_to_reach` (voicemail, no_answer), `log_outbound_call` |

You can also run tests through the Lambda serverless simulation to verify the agent works in the Lambda runtime environment:

```bash
swaig-test agent.py --simulate-serverless lambda --exec route_intent --intent pay_bill
swaig-test agent.py --simulate-serverless lambda --exec get_balance --customer_id 100
swaig-test agent.py --simulate-serverless lambda --dump-swml
```

---

## AWS Lambda Deployment

Deploy the entire application — both agents, dashboard API, payment processor, and web dashboard — as a single Lambda function behind an API Gateway HTTP API.

### Prerequisites

- **AWS CLI** configured with credentials that have permissions for Lambda, API Gateway, and IAM
- **Docker** installed and running (builds Lambda-compatible packages on `linux/amd64`)
- IAM user needs these permissions:
  - `lambda:CreateFunction`, `lambda:UpdateFunctionCode`, `lambda:UpdateFunctionConfiguration`, `lambda:GetFunction`, `lambda:AddPermission`, `lambda:RemovePermission`
  - `apigateway:*` / `apigatewayv2:*`
  - `iam:CreateRole`, `iam:AttachRolePolicy`, `iam:PassRole`, `iam:GetRole`
  - `logs:*` (for CloudWatch logs)

### Quick Deploy

```bash
# Default: function name "volt-electric", region us-east-1
./deploy.sh

# Custom function name and region
./deploy.sh my-utility-agent us-west-2

# With a specific AWS profile
AWS_PROFILE=my-profile ./deploy.sh my-utility-agent us-east-1

# With SignalWire credentials for live calls
export SIGNALWIRE_PROJECT_ID=your-project-id
export SIGNALWIRE_TOKEN=your-token
export SIGNALWIRE_SPACE=your-space.signalwire.com
export SIGNALWIRE_PHONE_NUMBER=+15551234567
export MOCK_MODE=false
./deploy.sh my-utility-agent us-east-1

# Pin the basic auth password (otherwise auto-generated each deploy)
export SWML_BASIC_AUTH_USER=admin
export SWML_BASIC_AUTH_PASSWORD=my-secret-password
./deploy.sh my-utility-agent us-east-1
```

### What the Script Does

The `deploy.sh` script performs 9 steps:

| Step | Action |
|------|--------|
| 1 | **IAM Role** — Creates `{function-name}-role` with `AWSLambdaBasicExecutionRole` policy. Skips if it already exists. |
| 2 | **Package** — Runs `pip install` inside the `public.ecr.aws/lambda/python:3.11` Docker image (linux/amd64) to get architecture-correct native dependencies. Copies all Python files and the `web/` dashboard directory into a zip. |
| 3 | **Lambda Function** — Creates or updates the Lambda function (Python 3.11, 512 MB, 30s timeout). |
| 4 | **API Gateway** — Creates an HTTP API (API Gateway v2) if it doesn't exist. |
| 5 | **Integration** — Links the API Gateway to the Lambda function via `AWS_PROXY` integration. |
| 6 | **Routes** — Creates `GET /`, `POST /`, and `ANY /{proxy+}` catch-all routes so every HTTP path reaches the Lambda. |
| 7 | **Stage** — Creates or updates the `$default` stage with auto-deploy. |
| 8 | **Permissions** — Grants API Gateway permission to invoke the Lambda function. |
| 9 | **Environment Variables** — Sets all env vars *after* the API Gateway URL is known, so `SWML_PROXY_URL_BASE` is correctly set to the API Gateway endpoint. Passes through SignalWire credentials if set locally. |

### Environment Variables on Lambda

The script sets these automatically:

| Variable | Value | Notes |
|----------|-------|-------|
| `SWML_BASIC_AUTH_USER` | From env or `admin` | Basic auth for SWML webhook |
| `SWML_BASIC_AUTH_PASSWORD` | From env or auto-generated | Printed at end of deploy |
| `MOCK_MODE` | From env or `true` | Set `false` for live SignalWire |
| `SWML_PROXY_URL_BASE` | API Gateway URL | Set automatically by the script |

These are passed through **only if set** in your local environment:

| Variable | Purpose |
|----------|---------|
| `SIGNALWIRE_PROJECT_ID` | Required for live calls |
| `SIGNALWIRE_TOKEN` | Required for live calls |
| `SIGNALWIRE_SPACE` | Required for live calls |
| `SIGNALWIRE_PHONE_NUMBER` | Inbound number |
| `OUTBOUND_ENABLED` | Enable outbound call scheduler |

### Lambda-Specific Considerations

**Writable filesystem** — Lambda only allows writes to `/tmp/`. The application handles this automatically:

- `config.py` detects Lambda via `AWS_LAMBDA_FUNCTION_NAME` and prefixes database paths with `/tmp/`
- `agent.py` writes call data to `/tmp/calls/` instead of `./calls/` on Lambda
- The mock database and state store are created in `/tmp/` on each cold start

**SQLite version** — Lambda Python 3.11 ships with SQLite 3.7.17. The application uses `INSERT OR REPLACE` instead of `UPSERT` (`ON CONFLICT ... DO UPDATE`) for compatibility.

**Cold starts** — First invocation takes ~1.2s (init + mock DB seed). Subsequent warm invocations are ~20-30ms.

**Mangum adapter** — `handler.py` uses [Mangum](https://mangum.io/) to translate API Gateway HTTP events into ASGI requests for the FastAPI application. The Lambda handler is minimal:

```python
from mangum import Mangum
from agent import app

handler = Mangum(app)

def lambda_handler(event, context):
    return handler(event, context)
```

**Package size** — The deployment zip is approximately 23 MB including all dependencies and the web dashboard.

### Verifying the Deployment

After deploying, the script prints the endpoint URL and credentials. Test it:

```bash
# Health check
curl https://{api-id}.execute-api.{region}.amazonaws.com/health

# SWML document (requires auth)
curl -u admin:{password} https://{api-id}.execute-api.{region}.amazonaws.com/swml/

# SWAIG function test
curl -u admin:{password} -X POST \
  https://{api-id}.execute-api.{region}.amazonaws.com/swml/swaig \
  -H 'Content-Type: application/json' \
  -d '{"function": "route_intent", "argument": {"parsed": [{"intent": "pay_bill"}]}, "call_id": "test-001"}'

# Dashboard API
curl https://{api-id}.execute-api.{region}.amazonaws.com/api/stats
curl https://{api-id}.execute-api.{region}.amazonaws.com/api/customers

# Web dashboard (open in browser)
open https://{api-id}.execute-api.{region}.amazonaws.com/
```

Verify environment variables are set correctly:

```bash
aws lambda get-function-configuration \
  --function-name {function-name} \
  --query 'Environment.Variables' \
  --output table
```

### Connecting to SignalWire

Once deployed, configure your SignalWire phone number's SWML URL to point to the Lambda endpoint:

```
https://{user}:{password}@{api-id}.execute-api.{region}.amazonaws.com/swml/
```

The deploy script prints this full URL at the end. Paste it into your SignalWire phone number configuration under **Voice > SWML URL**.

### Updating an Existing Deployment

Re-running the script against the same function name updates the code and environment variables in place. Existing API Gateway routes are preserved.

```bash
AWS_PROFILE=my-profile ./deploy.sh my-utility-agent us-east-1
```

### Teardown

To remove the deployment, delete the resources in reverse order:

```bash
FUNCTION_NAME=my-utility-agent
REGION=us-east-1
API_NAME="${FUNCTION_NAME}-api"

# Get API ID
API_ID=$(aws apigatewayv2 get-apis --region $REGION \
  --query "Items[?Name=='$API_NAME'].ApiId" --output text)

# Delete API Gateway
aws apigatewayv2 delete-api --api-id $API_ID --region $REGION

# Delete Lambda function
aws lambda delete-function --function-name $FUNCTION_NAME --region $REGION

# Delete IAM role (detach policy first)
aws iam detach-role-policy \
  --role-name ${FUNCTION_NAME}-role \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
aws iam delete-role --role-name ${FUNCTION_NAME}-role

# Delete CloudWatch log group
aws logs delete-log-group \
  --log-group-name /aws/lambda/$FUNCTION_NAME --region $REGION
```
