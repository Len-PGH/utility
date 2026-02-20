import os
from dotenv import load_dotenv

load_dotenv()

# SignalWire
SIGNALWIRE_PROJECT_ID = os.getenv("SIGNALWIRE_PROJECT_ID", "")
SIGNALWIRE_TOKEN = os.getenv("SIGNALWIRE_TOKEN", "")
SIGNALWIRE_SPACE = os.getenv("SIGNALWIRE_SPACE", "")
SIGNALWIRE_PHONE_NUMBER = os.getenv("SIGNALWIRE_PHONE_NUMBER", "")

# Server
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "3000"))

# AI
AI_MODEL = os.getenv("AI_MODEL", "gpt-oss-120b")
AI_TOP_P = float(os.getenv("AI_TOP_P", "0.5"))
AI_TEMPERATURE = float(os.getenv("AI_TEMPERATURE", "0.5"))

# Utility
COMPANY_NAME = os.getenv("COMPANY_NAME", "Volt Electric")
RATE_PER_KWH = float(os.getenv("RATE_PER_KWH", "0.12"))

# Mock
MOCK_MODE = os.getenv("MOCK_MODE", "true").lower() == "true"

# Outbound
OUTBOUND_ENABLED = os.getenv("OUTBOUND_ENABLED", "false").lower() == "true"
OUTBOUND_CALLER_ID = os.getenv("OUTBOUND_CALLER_ID", SIGNALWIRE_PHONE_NUMBER)
MAX_OUTBOUND_CONCURRENT = int(os.getenv("MAX_OUTBOUND_CONCURRENT", "2"))
PAYMENT_REMINDER_DAYS_OVERDUE = int(os.getenv("PAYMENT_REMINDER_DAYS_OVERDUE", "7"))

# Auth
SWML_BASIC_AUTH_USER = os.getenv("SWML_BASIC_AUTH_USER", "admin")
SWML_BASIC_AUTH_PASSWORD = os.getenv("SWML_BASIC_AUTH_PASSWORD", "admin")
SWML_PROXY_URL_BASE = os.getenv("SWML_PROXY_URL_BASE", "")

# Database — Lambda only has /tmp writable
_IS_LAMBDA = bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
_DB_PREFIX = "/tmp/" if _IS_LAMBDA else ""
DB_PATH = os.getenv("DB_PATH", f"{_DB_PREFIX}volt_electric.db")
STATE_DB_PATH = os.getenv("STATE_DB_PATH", f"{_DB_PREFIX}volt_state.db")
