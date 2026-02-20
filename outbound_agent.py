#!/usr/bin/env python3
"""Volt Electric — Outbound Voice AI Agent powered by SignalWire Agents SDK.

Handles outage notifications and payment reminder calls.
"""

import logging
from dotenv import load_dotenv
from signalwire_agents import AgentBase
from signalwire_agents.core.function_result import SwaigFunctionResult

import config
from utility_client import (
    get_customer_balance,
    log_call as api_log_call,
)
from state_store import save_call_log

load_dotenv()
logger = logging.getLogger(__name__)


class VoltOutboundAgent(AgentBase):
    """Outbound agent for outage notifications and payment reminders."""

    def __init__(self):
        super().__init__(
            name="VoltOutboundAgent",
            route="/outbound",
            basic_auth=(config.SWML_BASIC_AUTH_USER, config.SWML_BASIC_AUTH_PASSWORD),
            record_call=True,
            record_format="wav",
            record_stereo=True,
        )

        # AI model
        self.set_param("ai_model", config.AI_MODEL)
        self.set_prompt_llm_params(top_p=config.AI_TOP_P, temperature=config.AI_TEMPERATURE)
        self.set_param("wait_for_user", True)

        # Personality
        self.prompt_add_section("Personality",
            f"You are calling on behalf of {config.COMPANY_NAME}, an electric utility company. "
            "Be polite, brief, and professional. This is an outbound notification call."
        )

        self.prompt_add_section("Rules", body="", bullets=[
            "This is an OUTBOUND PHONE CALL. Keep it brief.",
            "Identify yourself immediately as calling from Volt Electric.",
            "Say dollar amounts and dates naturally.",
            "Be understanding if the customer declines or is busy.",
            "Never be aggressive or threatening about payments.",
        ])

        # Voice
        self.add_language("English", "en-US", "azure.en-US-AvaNeural")
        self.add_hints(["Volt Electric", "outage", "payment", "restore", "balance"])

        self.set_post_prompt("Summarize the outbound call including customer response and outcome.")

        # State machine
        self._define_state_machine()

        # Tools
        self._define_tools()

        # Per-call config
        self.set_dynamic_config_callback(self._per_call_config)

    def _define_state_machine(self):
        contexts = self.define_contexts()
        ctx = contexts.add_context("default")

        # Greeting — dynamically configured per call
        greeting = ctx.add_step("greeting")
        greeting.add_section("Task", "Greet the customer and state the purpose of the call.")
        greeting.set_functions("none")
        greeting.set_valid_steps(["outage_notification", "payment_reminder"])

        # Outage notification
        outage_step = ctx.add_step("outage_notification")
        outage_step.add_section("Task",
            "Deliver outage information: description, affected area, estimated restoration. "
            "Ask if they have any questions."
        )
        outage_step.set_functions(["deliver_outage_info"])
        outage_step.set_step_criteria("Outage information delivered.")
        outage_step.set_valid_steps(["log_and_end"])

        # Payment reminder
        payment_step = ctx.add_step("payment_reminder")
        payment_step.add_section("Task",
            "Present the outstanding balance and offer to take payment. "
            "If they decline, remind them of other payment options."
        )
        payment_step.set_functions(["offer_payment_outbound", "process_payment_outbound", "decline_payment"])
        payment_step.set_step_criteria("Payment offered and customer responded.")
        payment_step.set_valid_steps(["log_and_end"])

        # Log and end
        end_step = ctx.add_step("log_and_end")
        end_step.add_section("Task", "Log the call outcome and say goodbye.")
        end_step.set_functions(["log_outbound_call", "unable_to_reach"])
        end_step.set_step_criteria("Call logged.")

    def _per_call_config(self, query_params, body_params, headers, agent):
        """Configure per call based on query parameters."""
        params = query_params or {}
        call_type = params.get("call_type", "outage_notification")
        customer_id = params.get("customer_id")
        first_name = params.get("first_name", "")
        last_name = params.get("last_name", "")
        account_number = params.get("account_number", "")

        ctx = agent._contexts_builder.get_context("default")
        greeting_step = ctx.get_step("greeting")
        greeting_step.clear_sections()

        if call_type == "outage_notification":
            outage_desc = params.get("outage_description", "a power outage")
            est_restoration = params.get("estimated_restoration", "as soon as possible")

            agent.update_global_data({
                "call_type": "outage_notification",
                "customer_id": int(customer_id) if customer_id else None,
                "first_name": first_name,
                "last_name": last_name,
                "account_number": account_number,
                "outage_description": outage_desc,
                "estimated_restoration": est_restoration,
            })

            greeting_step.add_section("Task", "Greet the customer and notify them about an outage.")
            greeting_step.add_bullets("Process", [
                f"Say: 'Hi{', ' + first_name if first_name else ''}, this is {config.COMPANY_NAME} calling.'",
                f"Say: 'We're calling to let you know about {outage_desc} in your area.'",
                "Proceed to outage_notification step.",
            ])
            greeting_step.set_valid_steps(["outage_notification"])

        elif call_type == "payment_reminder":
            amount_due = params.get("amount_due", "0")
            due_date = params.get("due_date", "")

            agent.update_global_data({
                "call_type": "payment_reminder",
                "customer_id": int(customer_id) if customer_id else None,
                "first_name": first_name,
                "last_name": last_name,
                "account_number": account_number,
                "amount_due": float(amount_due) if amount_due else 0,
                "due_date": due_date,
            })

            greeting_step.add_section("Task", "Greet the customer about a payment reminder.")
            greeting_step.add_bullets("Process", [
                f"Say: 'Hi{', ' + first_name if first_name else ''}, this is {config.COMPANY_NAME} calling.'",
                f"Say: 'We're reaching out regarding your account balance.'",
                "Proceed to payment_reminder step.",
            ])
            greeting_step.set_valid_steps(["payment_reminder"])

    def _define_tools(self):

        @self.tool(
            name="deliver_outage_info",
            description="Present outage details and estimated restoration time.",
            parameters={
                "type": "object",
                "properties": {
                    "customer_id": {"type": "integer", "description": "The customer ID"},
                    "outage_description": {"type": "string", "description": "Description of the outage"},
                    "estimated_restoration": {"type": "string", "description": "Estimated restoration time"},
                },
                "required": ["customer_id"],
            },
            function_fillers={
                "en-US": [
                    "Let me get the latest update from our field crews.",
                    "I'm pulling up the current restoration timeline.",
                    "Checking the latest status on this outage.",
                ],
            },
        )
        def deliver_outage_info(args, raw_data):
            gd = raw_data.get("global_data", {})
            desc = args.get("outage_description") or gd.get("outage_description", "a power outage")
            eta = args.get("estimated_restoration") or gd.get("estimated_restoration", "as soon as possible")
            return SwaigFunctionResult(
                f"Our crews are working to resolve {desc}. "
                f"We estimate power will be restored by {eta}. "
                f"We apologize for the inconvenience."
            )

        @self.tool(
            name="offer_payment_outbound",
            description="Present the outstanding balance and offer to take payment.",
            parameters={
                "type": "object",
                "properties": {
                    "customer_id": {"type": "integer", "description": "The customer ID"},
                },
                "required": ["customer_id"],
            },
            function_fillers={
                "en-US": [
                    "Let me look up your current account balance.",
                    "I'm pulling up your billing details now.",
                    "One moment while I check what's outstanding.",
                ],
            },
        )
        def offer_payment_outbound(args, raw_data):
            gd = raw_data.get("global_data", {})
            customer_id = args.get("customer_id") or gd.get("customer_id")
            if not customer_id:
                return SwaigFunctionResult("I'm unable to access account information.")

            bal = get_customer_balance(customer_id)
            if not bal["success"] or bal["total_due"] == 0:
                return SwaigFunctionResult("Your account is actually current. Sorry for the confusion!")

            return SwaigFunctionResult(
                f"Your current outstanding balance is ${bal['total_due']:.2f}. "
                f"Would you like to make a payment over the phone?"
            )

        @self.tool(
            name="process_payment_outbound",
            description="Process a credit card payment during an outbound call.",
            parameters={
                "type": "object",
                "properties": {
                    "customer_id": {"type": "integer", "description": "The customer ID"},
                    "amount": {"type": "number", "description": "Payment amount"},
                },
                "required": ["customer_id", "amount"],
            },
            function_fillers={
                "en-US": [
                    "Setting up the secure payment line.",
                    "I'm preparing the payment terminal for your card.",
                    "Getting the payment system ready for you.",
                ],
            },
        )
        def process_payment_outbound(args, raw_data):
            gd = raw_data.get("global_data", {})
            customer_id = args.get("customer_id") or gd.get("customer_id")
            amount = args.get("amount") or gd.get("amount_due")

            if not customer_id or not amount:
                return SwaigFunctionResult("I need more information to process payment.")

            pay_url = f"{config.SWML_PROXY_URL_BASE}/payment-processor" if config.SWML_PROXY_URL_BASE else f"http://{config.HOST}:{config.PORT}/payment-processor"

            result = SwaigFunctionResult(
                f"I'll process a payment of ${float(amount):.2f}. "
                "Please enter your credit card number on your phone keypad."
            )
            result.pay(
                payment_connector_url=pay_url,
                input_method="dtmf",
                payment_method="credit-card",
                charge_amount=str(amount),
                currency="usd",
                description=f"Volt Electric payment - ${float(amount):.2f}",
                valid_card_types="visa mastercard amex discover",
                voice="azure.en-US-AvaNeural",
                security_code=True,
                postal_code=True,
                parameters=[
                    SwaigFunctionResult.create_payment_parameter("customer_id", str(customer_id)),
                    SwaigFunctionResult.create_payment_parameter("amount", str(amount)),
                ],
            )
            return result

        @self.tool(
            name="decline_payment",
            description="Log that the customer declined to make a payment.",
            parameters={
                "type": "object",
                "properties": {
                    "customer_id": {"type": "integer", "description": "The customer ID"},
                    "reason": {"type": "string", "description": "Reason for declining"},
                },
                "required": ["customer_id"],
            },
            function_fillers={
                "en-US": [
                    "Understood, let me make a note of that.",
                    "No worries, I'll update your account.",
                ],
            },
        )
        def decline_payment(args, raw_data):
            return SwaigFunctionResult(
                "No problem at all. You can pay online at our website, "
                "by calling us back, or by mailing a check. Thank you for your time!"
            )

        @self.tool(
            name="unable_to_reach",
            description="Log that the customer could not be reached.",
            parameters={
                "type": "object",
                "properties": {
                    "customer_id": {"type": "integer", "description": "The customer ID"},
                    "reason": {
                        "type": "string",
                        "description": "Reason",
                        "enum": ["voicemail", "no_answer", "wrong_number"],
                    },
                },
                "required": ["customer_id", "reason"],
            },
            function_fillers={
                "en-US": [
                    "Let me log this contact attempt.",
                    "I'll mark this in the system.",
                ],
            },
        )
        def unable_to_reach(args, raw_data):
            gd = raw_data.get("global_data", {})
            customer_id = args.get("customer_id") or gd.get("customer_id")
            reason = args.get("reason", "unknown")
            call_id = raw_data.get("call_id", "unknown")

            if customer_id:
                api_log_call(customer_id, call_id, "outbound", "notification", "unreachable",
                             f"Unable to reach customer: {reason}")
                save_call_log(call_id, customer_id=customer_id, call_type="outbound",
                              intent="notification", outcome="unreachable",
                              summary=f"Unable to reach: {reason}")

            return SwaigFunctionResult(f"Customer unreachable: {reason}")

        @self.tool(
            name="log_outbound_call",
            description="Record the outbound call outcome.",
            parameters={
                "type": "object",
                "properties": {
                    "customer_id": {"type": "integer", "description": "The customer ID"},
                    "outcome": {
                        "type": "string",
                        "description": "Call outcome",
                        "enum": ["completed", "unreachable", "declined", "transferred"],
                    },
                    "summary": {"type": "string", "description": "Brief summary"},
                },
                "required": ["customer_id", "outcome", "summary"],
            },
            function_fillers={
                "en-US": [
                    "Let me save the details of our call.",
                    "I'm recording the outcome in your account.",
                ],
            },
        )
        def log_outbound_call(args, raw_data):
            gd = raw_data.get("global_data", {})
            customer_id = args.get("customer_id") or gd.get("customer_id") or 0
            outcome = args.get("outcome", "completed")
            summary = args.get("summary", "")
            call_type = gd.get("call_type", "outbound")
            call_id = raw_data.get("call_id", "unknown")
            name = f"{gd.get('first_name', '')} {gd.get('last_name', '')}".strip()

            api_log_call(customer_id, call_id, "outbound", call_type, outcome, summary)
            save_call_log(call_id, customer_id=customer_id, customer_name=name,
                          call_type="outbound", intent=call_type, outcome=outcome, summary=summary)

            return SwaigFunctionResult("Thank you for your time. Goodbye!")
