#!/usr/bin/env python3
"""
DEA Cannabis Rescheduling Monitor
==================================
Multi-source monitoring tool that watches for marijuana/cannabis rescheduling
actions across federal government sources and fires real-time alerts.

Sources:
  1. Federal Register Public Inspection API  (every 5 min, business hours)
  2. Federal Register Published Documents     (every 5 min, business hours)
  3. Regulations.gov DEA-1362 docket          (every 15 min)
  4. DEA.gov NPRM page scrape                 (every 10 min)
  5. DEA.gov press releases scrape            (every 10 min)

Usage:
  python monitor.py start          Start the monitor (runs until killed)
  python monitor.py test           Run all sources once and print results
  python monitor.py status         Show recent poll history and alerts
  python monitor.py test-alert     Send a test alert to verify channel config

Requirements:
  pip install -r requirements.txt
  cp .env.example .env   # add your API keys and alert credentials
"""

import sys
import os
import logging
from datetime import datetime

import pytz
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
import db
import alerts
import sources

# -- Logging setup -------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(config.LOG_PATH, encoding="utf-8"),
    ],
)
log = logging.getLogger("dea_monitor")

ET = pytz.timezone("US/Eastern")


# -- Job Wrappers --------------------------------------------------

def _run_and_alert(poll_func, label: str):
    """Run a poll function and send alerts for any matches."""
    try:
        new_matches = poll_func()
        if new_matches:
            log.info("[%s] %d new match(es) — sending alerts", label, len(new_matches))
            for match in new_matches:
                alerts.send_alert(
                    title=match["title"],
                    body=match["body"],
                    url=match.get("url", ""),
                    source=match.get("source", label),
                )
        else:
            log.debug("[%s] No new matches", label)
    except Exception as e:
        log.error("[%s] Unhandled error: %s", label, e, exc_info=True)


def job_federal_register():
    """Federal Register — both inspection and published endpoints."""
    _run_and_alert(sources.poll_federal_register_inspection, "fed_register_inspection")
    _run_and_alert(sources.poll_federal_register_published, "fed_register_published")


def job_regulations_gov():
    _run_and_alert(sources.poll_regulations_gov, "regulations_gov")


def job_dea_nprm():
    _run_and_alert(sources.poll_dea_nprm_page, "dea_nprm")


def job_dea_press():
    _run_and_alert(sources.poll_dea_press_releases, "dea_press")


# -- CLI Commands --------------------------------------------------

def cmd_start():
    """Start the scheduled monitor."""
    db.init_db()

    print("""
 +==========================================================+
 |  DEA Cannabis Rescheduling Monitor                       |
 |  Watching Federal Register, Regulations.gov, DEA.gov     |
 +==========================================================+
    """)

    # Show configured alert channels
    ch = alerts._channels_configured()
    if ch:
        print(f"  Alert channels: {', '.join(ch)}")
    else:
        print("  WARNING: No alert channels configured!")
        print("  Alerts will be printed to console only.")
        print("  Edit .env to configure Twilio/Telegram/Pushover/Email.\n")

    if config.REGULATIONS_GOV_API_KEY:
        print(f"  Regulations.gov: Monitoring docket {config.REGULATIONS_GOV_DOCKET}")
    else:
        print("  Regulations.gov: SKIPPED (no API key)")

    print(f"  Log file: {config.LOG_PATH}")
    print(f"  Database: {config.DB_PATH}")
    print()

    # Parse business hours
    h_start, m_start = map(int, config.BUSINESS_HOURS_START.split(":"))
    h_end, m_end = map(int, config.BUSINESS_HOURS_END.split(":"))

    scheduler = BlockingScheduler(timezone=ET)

    # Federal Register: every N min, weekdays during business hours
    scheduler.add_job(
        job_federal_register,
        CronTrigger(
            day_of_week="mon-fri",
            hour=f"{h_start}-{h_end}",
            minute=f"*/{config.POLL_FED_REGISTER_MIN}",
            timezone=ET,
        ),
        id="federal_register",
        name="Federal Register (inspection + published)",
        max_instances=1,
    )

    # Regulations.gov: every N min (runs all day since docket updates aren't business-hours-bound)
    scheduler.add_job(
        job_regulations_gov,
        IntervalTrigger(minutes=config.POLL_REGULATIONS_GOV_MIN),
        id="regulations_gov",
        name=f"Regulations.gov (DEA-{config.REGULATIONS_GOV_DOCKET})",
        max_instances=1,
    )

    # DEA NPRM page: every N min, weekdays during extended hours
    scheduler.add_job(
        job_dea_nprm,
        CronTrigger(
            day_of_week="mon-fri",
            hour=f"{max(h_start-1, 0)}-{min(h_end+1, 23)}",
            minute=f"*/{config.POLL_DEA_SCRAPE_MIN}",
            timezone=ET,
        ),
        id="dea_nprm",
        name="DEA NPRM Page Scrape",
        max_instances=1,
    )

    # DEA Press Releases: every N min, weekdays during extended hours
    scheduler.add_job(
        job_dea_press,
        CronTrigger(
            day_of_week="mon-fri",
            hour=f"{max(h_start-1, 0)}-{min(h_end+1, 23)}",
            minute=f"*/{config.POLL_DEA_SCRAPE_MIN}",
            timezone=ET,
        ),
        id="dea_press",
        name="DEA Press Releases Scrape",
        max_instances=1,
    )

    # Run all sources once immediately on startup
    log.info("Running initial poll on startup...")
    job_federal_register()
    job_regulations_gov()
    job_dea_nprm()
    job_dea_press()

    log.info("Scheduler started. Press Ctrl+C to stop.")
    print("\n  Monitor running. Press Ctrl+C to stop.\n")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        log.info("Monitor stopped by user.")
        print("\n  Monitor stopped.\n")


def cmd_test():
    """Run all sources once immediately and print results."""
    db.init_db()
    print("\n  Running all sources (one-shot test)...\n")

    all_sources = [
        ("Federal Register (Inspection)", sources.poll_federal_register_inspection),
        ("Federal Register (Published)", sources.poll_federal_register_published),
        ("Regulations.gov", sources.poll_regulations_gov),
        ("DEA NPRM Page", sources.poll_dea_nprm_page),
        ("DEA Press Releases", sources.poll_dea_press_releases),
    ]

    total_matches = 0
    for name, func in all_sources:
        print(f"  Polling: {name}...")
        try:
            matches = func()
            total_matches += len(matches)
            if matches:
                for m in matches:
                    print(f"    NEW: {m['title']}")
                    print(f"         {m.get('url', '')}")
            else:
                print(f"    No new matches")
        except Exception as e:
            print(f"    ERROR: {e}")
        print()

    print(f"  Total new matches: {total_matches}")
    if total_matches > 0:
        print("  (Alerts NOT sent in test mode — use 'start' for live alerts)")
    print()


def cmd_status():
    """Show recent poll history and alert counts."""
    db.init_db()

    polls = db.get_recent_polls(30)
    seen = db.get_all_alerts()

    print(f"\n  {'='*60}")
    print(f"  DEA MONITOR STATUS")
    print(f"  {'='*60}")
    print(f"  Total documents alerted:  {len(seen)}")
    print(f"  Database: {config.DB_PATH}")
    print()

    if seen:
        print(f"  ALERTED DOCUMENTS:")
        print(f"  {'-'*56}")
        for doc in seen[:15]:
            print(f"    [{doc['source']:25s}] {doc['title'][:50]}")
            print(f"    {'':27s} {doc['first_seen'][:19]}  {doc.get('url', '')[:60]}")
        if len(seen) > 15:
            print(f"    ... and {len(seen) - 15} more")
        print()

    if polls:
        print(f"  RECENT POLLS:")
        print(f"  {'-'*56}")
        for p in polls[:20]:
            status_icon = "ok" if p["status"] == "ok" else "!!"
            detail = f"  {p.get('details', '') or ''}" if p.get("details") else ""
            print(f"    [{status_icon}] {p['timestamp'][:19]}  {p['source']:25s}  "
                  f"matches={p['matches']}{detail}")
    print()


def cmd_test_alert():
    """Send a test alert to verify configuration."""
    print("\n  Sending test alert to all configured channels...\n")
    alerts.send_alert(
        title="[TEST] DEA Monitor Alert Test",
        body="This is a test alert from the DEA Cannabis Rescheduling Monitor.\nIf you see this, your alert channel is configured correctly.",
        url="https://www.federalregister.gov",
        source="test",
    )
    print("  Done. Check your configured channels.\n")


# -- Entry Point ---------------------------------------------------

def print_usage():
    print("""
 +==========================================================+
 |  DEA Cannabis Rescheduling Monitor                       |
 +==========================================================+

 Usage:
   python monitor.py start          Start the scheduled monitor
   python monitor.py test           Run all sources once (no alerts sent)
   python monitor.py status         Show recent poll history and alerts
   python monitor.py test-alert     Send a test alert to verify config

 Sources monitored:
   Federal Register Public Inspection  — every 5 min (ET business hours)
   Federal Register Published Docs     — every 5 min (ET business hours)
   Regulations.gov DEA-1362 docket     — every 15 min
   DEA.gov NPRM page                   — every 10 min (diff-based)
   DEA.gov press releases              — every 10 min

 Setup:
   1. pip install -r requirements.txt
   2. cp .env.example .env
   3. Add at least one alert channel to .env
   4. (Optional) Add Regulations.gov API key
   5. python monitor.py start
    """)


if __name__ == "__main__":
    args = sys.argv[1:]

    if not args:
        print_usage()
        sys.exit(0)

    command = args[0].lower().replace("-", "_")

    if command == "start":
        cmd_start()
    elif command == "test":
        cmd_test()
    elif command == "status":
        cmd_status()
    elif command == "test_alert":
        cmd_test_alert()
    else:
        print(f"  Unknown command: {args[0]}")
        print_usage()
        sys.exit(1)
