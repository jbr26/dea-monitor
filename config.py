"""
Configuration — loads settings from environment / .env file.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ── Keywords & Filters ────────────────────────────────────────────
KEYWORDS = [
    "marijuana", "marihuana", "cannabis",
    "schedule iii", "schedule 3", "rescheduling",
    "reschedule", "controlled substance",
]

FEDERAL_REGISTER_AGENCIES = ["drug-enforcement-administration"]
FEDERAL_REGISTER_DOC_TYPES = ["Rule", "Presidential Document"]

REGULATIONS_GOV_DOCKET = "DEA-1362"

DEA_NPRM_URL = "https://www.dea.gov/notice-proposed-rulemaking-nprm"
DEA_PRESS_URL = "https://www.dea.gov/press-releases"

DEA_SCRAPE_LINK_KEYWORDS = ["final", "order", "rule", "cannabis", "marijuana", "schedule"]

# ── Polling Intervals (minutes) ───────────────────────────────────
POLL_FED_REGISTER_MIN = int(os.getenv("POLL_FED_REGISTER_MIN", "5"))
POLL_REGULATIONS_GOV_MIN = int(os.getenv("POLL_REGULATIONS_GOV_MIN", "15"))
POLL_DEA_SCRAPE_MIN = int(os.getenv("POLL_DEA_SCRAPE_MIN", "10"))

# ── Business Hours (Eastern) ─────────────────────────────────────
BUSINESS_HOURS_START = os.getenv("BUSINESS_HOURS_START", "08:30")
BUSINESS_HOURS_END = os.getenv("BUSINESS_HOURS_END", "17:00")

# ── Twilio ────────────────────────────────────────────────────────
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "")
TWILIO_TO_NUMBER = os.getenv("TWILIO_TO_NUMBER", "")

# ── Telegram ──────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# ── Pushover ──────────────────────────────────────────────────────
PUSHOVER_APP_TOKEN = os.getenv("PUSHOVER_APP_TOKEN", "")
PUSHOVER_USER_KEY = os.getenv("PUSHOVER_USER_KEY", "")

# ── Email (SMTP) ──────────────────────────────────────────────────
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
EMAIL_FROM = os.getenv("EMAIL_FROM", "")
EMAIL_TO = os.getenv("EMAIL_TO", "")

# ── API Keys ──────────────────────────────────────────────────────
REGULATIONS_GOV_API_KEY = os.getenv("REGULATIONS_GOV_API_KEY", "")

# ── Paths ─────────────────────────────────────────────────────────
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "monitor.db")
LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "monitor.log")
