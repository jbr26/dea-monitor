"""
Alerts — Multi-channel alert dispatch.

Supports: Twilio SMS, Telegram Bot, Pushover, SMTP Email.
Sends to all configured channels. Failures are logged but don't block other channels.
"""

import logging
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import requests

import config

log = logging.getLogger("dea_monitor.alerts")


def _channels_configured() -> list:
    """Return list of configured channel names."""
    channels = []
    if config.TWILIO_ACCOUNT_SID and config.TWILIO_AUTH_TOKEN:
        channels.append("twilio")
    if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
        channels.append("telegram")
    if config.PUSHOVER_APP_TOKEN and config.PUSHOVER_USER_KEY:
        channels.append("pushover")
    if config.SMTP_USER and config.SMTP_PASSWORD and config.EMAIL_TO:
        channels.append("email")
    return channels


def send_alert(title: str, body: str, url: str = "", source: str = ""):
    """
    Dispatch alert to all configured channels.

    Args:
        title: Short headline (e.g. "DEA Final Rule Published")
        body: Longer description with details
        url: Link to the source document
        source: Which monitor found it (e.g. "federal_register")
    """
    channels = _channels_configured()
    if not channels:
        log.warning("NO ALERT CHANNELS CONFIGURED — alert not sent: %s", title)
        print(f"\n  *** ALERT (no channels configured) ***")
        print(f"  {title}")
        print(f"  {body}")
        if url:
            print(f"  {url}")
        print()
        return

    full_msg = f"{title}\n\n{body}"
    if url:
        full_msg += f"\n\n{url}"

    for ch in channels:
        try:
            if ch == "twilio":
                _send_twilio(full_msg)
            elif ch == "telegram":
                _send_telegram(title, body, url)
            elif ch == "pushover":
                _send_pushover(title, body, url)
            elif ch == "email":
                _send_email(title, body, url, source)
            log.info("Alert sent via %s: %s", ch, title)
        except Exception as e:
            log.error("Failed to send alert via %s: %s", ch, e)


def _send_twilio(message: str):
    """Send SMS via Twilio REST API."""
    from twilio.rest import Client
    client = Client(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN)
    # Twilio SMS limit is 1600 chars
    client.messages.create(
        body=message[:1600],
        from_=config.TWILIO_FROM_NUMBER,
        to=config.TWILIO_TO_NUMBER,
    )


def _send_telegram(title: str, body: str, url: str):
    """Send message via Telegram Bot API."""
    text = f"<b>{title}</b>\n\n{body}"
    if url:
        text += f'\n\n<a href="{url}">View Document</a>'

    resp = requests.post(
        f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage",
        json={
            "chat_id": config.TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        },
        timeout=15,
    )
    resp.raise_for_status()


def _send_pushover(title: str, body: str, url: str):
    """Send push notification via Pushover."""
    payload = {
        "token": config.PUSHOVER_APP_TOKEN,
        "user": config.PUSHOVER_USER_KEY,
        "title": title[:250],
        "message": body[:1024],
        "priority": 1,  # High priority
        "sound": "siren",
    }
    if url:
        payload["url"] = url
        payload["url_title"] = "View Document"

    resp = requests.post(
        "https://api.pushover.net/1/messages.json",
        data=payload,
        timeout=15,
    )
    resp.raise_for_status()


def _send_email(title: str, body: str, url: str, source: str):
    """Send email via SMTP."""
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"[DEA Monitor] {title}"
    msg["From"] = config.EMAIL_FROM or config.SMTP_USER
    msg["To"] = config.EMAIL_TO

    text_body = f"{title}\n\n{body}\n\nSource: {source}"
    if url:
        text_body += f"\nLink: {url}"

    html_body = f"""
    <h2 style="color:#d32f2f">{title}</h2>
    <p>{body.replace(chr(10), '<br>')}</p>
    <p><strong>Source:</strong> {source}</p>
    {"<p><a href='" + url + "'>View Document</a></p>" if url else ""}
    <hr>
    <p style="color:#888;font-size:12px">DEA Cannabis Rescheduling Monitor</p>
    """

    msg.attach(MIMEText(text_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT) as server:
        server.starttls()
        server.login(config.SMTP_USER, config.SMTP_PASSWORD)
        server.send_message(msg)
