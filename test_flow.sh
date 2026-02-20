#!/usr/bin/env bash
# =============================================================================
# Volt Electric SWAIG Flow Test Harness
#
# Tests all SWAIG functions for both inbound (VoltElectricAgent) and outbound
# (VoltOutboundAgent) agents using swaig-test with persistent call state.
#
# Usage:  ./test_flow.sh [--debug]
# =============================================================================

SWAIG="swaig-test"
INBOUND="agent.py"
OUTBOUND="outbound_agent.py"
PASS=0
FAIL=0
CALL_ID="test-$(date +%s)"
DEBUG=false

# Parse flags
for arg in "$@"; do
    case "$arg" in
        --debug|-d) DEBUG=true ;;
    esac
done

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
DIM='\033[2m'
NC='\033[0m'

# ── helpers ──────────────────────────────────────────────────────────────────

check() {
    local label="$1"
    local pattern="$2"
    local byte_len char_len pad
    byte_len=$(printf '%s' "$label" | wc -c)
    char_len=${#label}
    pad=$((57 + byte_len - char_len))
    printf "${CYAN}  %-${pad}s${NC}" "$label"
    if echo "$OUTPUT" | grep -qi "$pattern"; then
        printf "${GREEN}PASS${NC}\n"
        ((PASS++))
    else
        printf "${RED}FAIL${NC} — expected '%s'\n" "$pattern"
        echo "      Got: $(echo "$OUTPUT" | head -2)"
        ((FAIL++))
    fi
}

run() {
    if $DEBUG; then
        printf "\n${DIM}  > swaig-test %s${NC}\n" "$*"
    fi
    OUTPUT=$("$SWAIG" "$@" 2>/dev/null) || true
    if $DEBUG; then
        echo "$OUTPUT" | while IFS= read -r line; do
            printf "${DIM}    %s${NC}\n" "$line"
        done
    fi
}

section() {
    printf "\n${YELLOW}━━ %s ━━${NC}\n" "$1"
}

# ── Global data payloads ─────────────────────────────────────────────────────

BRIAN_PROFILE='{"global_data":{"customer_profile":{"customer_id":100,"first_name":"Brian","last_name":"West","account_number":"VE-10100","zone":"Zone A","phone":"9184249378","service_status":"active","account_status":"current"},"is_new_caller":false}}'

PAST_DUE_PROFILE='{"global_data":{"customer_profile":{"customer_id":3,"first_name":"Carol","last_name":"Davis","account_number":"VE-10003","zone":"Zone A"},"is_new_caller":false}}'

OUTAGE_ZONE_PROFILE='{"global_data":{"customer_profile":{"customer_id":10,"first_name":"James","last_name":"Walker","account_number":"VE-10010","zone":"Zone C"},"is_new_caller":false}}'

OUTBOUND_OUTAGE='{"global_data":{"call_type":"outage_notification","customer_id":10,"first_name":"James","last_name":"Walker","outage_description":"Storm damage - downed power lines","estimated_restoration":"4 hours"}}'

OUTBOUND_PAYMENT='{"global_data":{"call_type":"payment_reminder","customer_id":3,"first_name":"Carol","last_name":"Davis","amount_due":292.33,"due_date":"2026-02-01"}}'

# =============================================================================
printf "\n${YELLOW}╔══════════════════════════════════════════════════════════╗${NC}\n"
printf "${YELLOW}║        Volt Electric SWAIG Flow Test Harness             ║${NC}\n"
printf "${YELLOW}╚══════════════════════════════════════════════════════════╝${NC}\n"
printf "  Call ID: ${CYAN}%s${NC}\n" "$CALL_ID"

# =============================================================================
section "1. route_intent — all 9 intents"
# =============================================================================

run "$INBOUND" --raw --call-id "${CALL_ID}-ri-pay" --custom-data "$BRIAN_PROFILE" --exec route_intent --intent pay_bill
check "route_intent(pay_bill) -> offer_payment" "offer_payment"

run "$INBOUND" --raw --call-id "${CALL_ID}-ri-report" --custom-data "$BRIAN_PROFILE" --exec route_intent --intent report_outage
check "route_intent(report_outage) -> report_outage" "report_outage"

run "$INBOUND" --raw --call-id "${CALL_ID}-ri-check" --custom-data "$BRIAN_PROFILE" --exec route_intent --intent check_outage
check "route_intent(check_outage) -> check_outage" "check_outage"

run "$INBOUND" --raw --call-id "${CALL_ID}-ri-start" --custom-data "$BRIAN_PROFILE" --exec route_intent --intent start_service
check "route_intent(start_service) -> collect_start" "collect_start_details"

run "$INBOUND" --raw --call-id "${CALL_ID}-ri-stop" --custom-data "$BRIAN_PROFILE" --exec route_intent --intent stop_service
check "route_intent(stop_service) -> collect_stop" "collect_stop_details"

run "$INBOUND" --raw --call-id "${CALL_ID}-ri-move" --custom-data "$BRIAN_PROFILE" --exec route_intent --intent move_service
check "route_intent(move_service) -> collect_move" "collect_move_details"

run "$INBOUND" --raw --call-id "${CALL_ID}-ri-bal" --custom-data "$BRIAN_PROFILE" --exec route_intent --intent check_balance
check "route_intent(check_balance) -> check_balance" "check_balance"

run "$INBOUND" --raw --call-id "${CALL_ID}-ri-usage" --custom-data "$BRIAN_PROFILE" --exec route_intent --intent check_usage
check "route_intent(check_usage) -> check_usage" "check_usage"

run "$INBOUND" --raw --call-id "${CALL_ID}-ri-svcstat" --custom-data "$BRIAN_PROFILE" --exec route_intent --intent check_service_status
check "route_intent(check_service_status)" "check_service_status"

# =============================================================================
section "2. lookup_customer"
# =============================================================================

run "$INBOUND" --raw --call-id "${CALL_ID}-lk-ok" --exec lookup_customer --account_number VE-10100
check "lookup valid account (VE-10100)" "Brian West"

run "$INBOUND" --raw --call-id "${CALL_ID}-lk-bad" --exec lookup_customer --account_number VE-99999
check "lookup invalid account" "find"

run "$INBOUND" --raw --call-id "${CALL_ID}-lk-empty" --exec lookup_customer --account_number ""
check "lookup empty account" "need"

# =============================================================================
section "3. validate_pin"
# =============================================================================

run "$INBOUND" --raw --call-id "${CALL_ID}-pin-ok" --exec validate_pin --customer_id 100 --pin 1977
check "correct PIN" "verified"
check "correct PIN -> identify_intent" "identify_intent"

run "$INBOUND" --raw --call-id "${CALL_ID}-pin-bad" --exec validate_pin --customer_id 100 --pin 0000
check "wrong PIN" "match"

run "$INBOUND" --raw --call-id "${CALL_ID}-pin-short" --exec validate_pin --customer_id 100 --pin 12
check "short PIN" "4-digit"

# With global_data customer_id
run "$INBOUND" --raw --call-id "${CALL_ID}-pin-gd" --custom-data "$BRIAN_PROFILE" --exec validate_pin --pin 1977
check "PIN via global_data" "verified"

# =============================================================================
section "4. get_balance"
# =============================================================================

run "$INBOUND" --raw --call-id "${CALL_ID}-bal-brian" --exec get_balance --customer_id 100
check "Brian balance $142.50" "142.50"

run "$INBOUND" --raw --call-id "${CALL_ID}-bal-alice" --exec get_balance --customer_id 1
check "Alice balance" "balance"

run "$INBOUND" --raw --call-id "${CALL_ID}-bal-carol" --exec get_balance --customer_id 3
check "Carol past_due balance" "past due"

# Via global_data
run "$INBOUND" --raw --call-id "${CALL_ID}-bal-gd" --custom-data "$BRIAN_PROFILE" --exec get_balance
check "balance via global_data" "142.50"

# =============================================================================
section "5. process_payment (PAY verb)"
# =============================================================================

run "$INBOUND" --raw --call-id "${CALL_ID}-pay-ok" --exec process_payment --customer_id 100 --amount 142.50
check "payment $142.50" "142.50"
check "PAY verb action" "pay"
check "payment connector URL" "payment-processor"

# =============================================================================
section "6. report_outage"
# =============================================================================

# Customer in zone with active outage (Zone C)
run "$INBOUND" --raw --call-id "${CALL_ID}-out-exist" --exec report_outage --customer_id 10 --description "Power is out"
check "report outage (existing in Zone C)" "already"

# Customer in zone without active outage (Zone B)
run "$INBOUND" --raw --call-id "${CALL_ID}-out-new" --exec report_outage --customer_id 5 --description "Lights flickering"
check "report new outage (Zone B)" "report"

run "$INBOUND" --raw --call-id "${CALL_ID}-out-nodesc" --exec report_outage --customer_id 5
check "report outage no description" "report"

# =============================================================================
section "7. check_outage_status"
# =============================================================================

# Zone C has active outage
run "$INBOUND" --raw --call-id "${CALL_ID}-ost-c" --exec check_outage_status --customer_id 10
check "active outage (Zone C)" "Storm damage"

# Zone B has no outage
run "$INBOUND" --raw --call-id "${CALL_ID}-ost-b" --exec check_outage_status --customer_id 5
check "no outage (Zone B)" "no active"

# =============================================================================
section "8. request_start_service"
# =============================================================================

run "$INBOUND" --raw --call-id "${CALL_ID}-svc-start" --exec request_start_service --customer_id 21 --address "99 Test St" --city Springfield --state IL --zip_code 62705 --requested_date 2026-04-01
check "start service submitted" "submitted"
check "start service request ID" "Request #"

# Missing fields
run "$INBOUND" --raw --call-id "${CALL_ID}-svc-start-miss" --exec request_start_service --customer_id 21 --address "99 Test St"
check "start service missing fields" "need"

# =============================================================================
section "9. request_stop_service"
# =============================================================================

run "$INBOUND" --raw --call-id "${CALL_ID}-svc-stop" --exec request_stop_service --customer_id 17 --requested_date 2026-04-15
check "stop service submitted" "submitted"

run "$INBOUND" --raw --call-id "${CALL_ID}-svc-stop-nodate" --exec request_stop_service --customer_id 17
check "stop service no date" "disconnected"

# =============================================================================
section "10. request_move_service"
# =============================================================================

run "$INBOUND" --raw --call-id "${CALL_ID}-svc-move" --exec request_move_service --customer_id 14 --new_address "800 Elm St" --new_city Springfield --new_state IL --new_zip 62702 --requested_date 2026-04-01
check "move service submitted" "submitted"
check "move service new address" "800 Elm St"

# Missing fields
run "$INBOUND" --raw --call-id "${CALL_ID}-svc-move-miss" --exec request_move_service --customer_id 14 --new_address "800 Elm St"
check "move service missing fields" "need"

# =============================================================================
section "11. get_usage_history"
# =============================================================================

run "$INBOUND" --raw --call-id "${CALL_ID}-usage" --exec get_usage_history --customer_id 100
check "usage history" "kilowatt"
check "usage 30 days" "30 days"

# Via global_data
run "$INBOUND" --raw --call-id "${CALL_ID}-usage-gd" --custom-data "$BRIAN_PROFILE" --exec get_usage_history
check "usage via global_data" "kilowatt"

# =============================================================================
section "12. get_service_request_status"
# =============================================================================

run "$INBOUND" --raw --call-id "${CALL_ID}-srs-21" --exec get_service_request_status --customer_id 21
check "service request status (has requests)" "request"

run "$INBOUND" --raw --call-id "${CALL_ID}-srs-100" --exec get_service_request_status --customer_id 100
check "no service requests" "don't have"

# =============================================================================
section "13. log_call + restart"
# =============================================================================

run "$INBOUND" --raw --call-id "${CALL_ID}-log" --exec log_call --customer_id 100 --intent pay_bill --outcome resolved --summary "Test call"
check "log_call" "Thank you"

run "$INBOUND" --raw --call-id "${CALL_ID}-restart" --exec restart
check "restart -> identify_intent" "identify_intent"

# =============================================================================
section "14. Outbound — outage notification tools"
# =============================================================================

run "$OUTBOUND" --raw --call-id "${CALL_ID}-ob-outage" --custom-data "$OUTBOUND_OUTAGE" --exec deliver_outage_info --customer_id 10 --outage_description "Storm damage" --estimated_restoration "4 hours"
check "deliver outage info" "Storm damage"
check "estimated restoration" "4 hours"

# =============================================================================
section "15. Outbound — payment reminder tools"
# =============================================================================

run "$OUTBOUND" --raw --call-id "${CALL_ID}-ob-offer" --custom-data "$OUTBOUND_PAYMENT" --exec offer_payment_outbound --customer_id 3
check "offer payment outbound" "balance"

run "$OUTBOUND" --raw --call-id "${CALL_ID}-ob-process" --custom-data "$OUTBOUND_PAYMENT" --exec process_payment_outbound --customer_id 3 --amount 292.33
check "process payment outbound" "292.33"
check "process payment PAY verb" "pay"

run "$OUTBOUND" --raw --call-id "${CALL_ID}-ob-decline" --exec decline_payment --customer_id 3 --reason "Not now"
check "decline payment" "No problem"

# =============================================================================
section "16. Outbound — unable_to_reach + log"
# =============================================================================

run "$OUTBOUND" --raw --call-id "${CALL_ID}-ob-unreach" --exec unable_to_reach --customer_id 3 --reason voicemail
check "unable to reach (voicemail)" "voicemail"

run "$OUTBOUND" --raw --call-id "${CALL_ID}-ob-unreach2" --exec unable_to_reach --customer_id 3 --reason no_answer
check "unable to reach (no_answer)" "no_answer"

run "$OUTBOUND" --raw --call-id "${CALL_ID}-ob-log" --exec log_outbound_call --customer_id 3 --outcome notified --summary "Test outbound"
check "log outbound call" "Goodbye"

# =============================================================================
printf "\n${YELLOW}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}\n"
printf "Results: ${GREEN}%d passed${NC} / ${RED}%d failed${NC} / %d total\n" "$PASS" "$FAIL" "$((PASS + FAIL))"

if [ "$FAIL" -gt 0 ]; then
    printf "${RED}SOME TESTS FAILED${NC}\n"
    exit 1
else
    printf "${GREEN}ALL TESTS PASSED${NC}\n"
    exit 0
fi
