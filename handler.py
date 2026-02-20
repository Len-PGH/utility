#!/usr/bin/env python3
"""AWS Lambda handler for Volt Electric Voice AI Agent.

Wraps the full FastAPI application (both agents + dashboard API)
using Mangum for AWS Lambda / API Gateway compatibility.

Environment variables:
    SWML_BASIC_AUTH_USER: Basic auth username
    SWML_BASIC_AUTH_PASSWORD: Basic auth password
    SIGNALWIRE_PROJECT_ID: SignalWire project ID
    SIGNALWIRE_TOKEN: SignalWire API token
    SIGNALWIRE_SPACE: SignalWire space
    SIGNALWIRE_PHONE_NUMBER: Inbound phone number
    MOCK_MODE: true (default) — use local SQLite mock data
"""

from mangum import Mangum
from agent import app

handler = Mangum(app)


def lambda_handler(event, context):
    """AWS Lambda entry point.

    Args:
        event: Lambda event (API Gateway request)
        context: Lambda context with runtime info

    Returns:
        API Gateway response dict
    """
    return handler(event, context)
