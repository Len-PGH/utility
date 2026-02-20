"""
Utility API client - function signatures for all utility operations.
In mock mode, delegates to mock_utility.py.
"""

from config import MOCK_MODE

if MOCK_MODE:
    from mock_utility import (
        lookup_customer_by_account,
        lookup_customer_by_phone,
        validate_customer_pin,
        get_customer_balance,
        get_billing_history,
        record_payment,
        report_outage,
        check_outage_status,
        get_customer_outage_reports,
        request_start_service,
        request_stop_service,
        request_move_service,
        get_service_request_status,
        get_usage_history,
        log_call,
        get_all_customers,
        get_customer_detail,
        get_all_outages,
        create_outage,
        update_outage,
        get_all_service_requests,
        get_recent_payments,
        get_dashboard_stats,
        get_call_logs,
        get_customers_in_zone,
        get_past_due_customers,
        process_mock_payment,
    )
