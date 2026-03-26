# DEA Cannabis Rescheduling Monitor

Real-time monitoring tool that watches federal government sources for marijuana/cannabis rescheduling actions and sends instant alerts.

## Sources Monitored

| Source | Interval | Method |
|--------|----------|--------|
| Federal Register — Public Inspection | Every 5 min (ET business hours) | REST API, filtered to DEA + Rule/Presidential Doc |
| Federal Register — Published Documents | Every 5 min (ET business hours) | REST API fallback for post-inspection docs |
| Regulations.gov — Docket DEA-1362 | Every 15 min | REST API (free API key required) |
| DEA.gov NPRM Page | Every 10 min | Wayback Machine diff detection |
| DEA/Cannabis News | Every 10 min | Google News RSS filtered to DEA + cannabis terms |

## Keywords Tracked

`marijuana`, `marihuana`, `cannabis`, `schedule iii`, `schedule 3`, `rescheduling`, `reschedule`, `controlled substance`

## Alert Channels

Configure one or more in your `.env` file:
- **Twilio SMS** — instant text message
- **Telegram Bot** — push notification
- **Pushover** — push notification
- **Email (SMTP)** — email alert (works with Gmail app passwords)

## Quick Start

```bash
# 1. Clone the repo
git clone https://github.com/jbr26/dea-monitor.git
cd dea-monitor

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure your alert channels
cp .env.example .env
# Edit .env with your credentials (at minimum, set up one alert channel)

# 4. Test that everything works
python monitor.py test

# 5. Send a test alert to verify your channels
python monitor.py test-alert

# 6. Start the monitor
python monitor.py start
```

## Commands

```
python monitor.py start        # Start the scheduled monitor (runs continuously)
python monitor.py test         # Run all sources once, print results (no alerts sent)
python monitor.py status       # Show recent poll history and alerted documents
python monitor.py test-alert   # Send a test alert to verify channel config
```

## Running in the Background (Windows)

### Option A: Quick background process

```bash
pythonw monitor.py start
```

To stop: `taskkill /f /im pythonw.exe`

### Option B: Windows Task Scheduler (survives reboots)

Run this in PowerShell to create a scheduled task that starts daily at 8 AM:

```powershell
$action = New-ScheduledTaskAction `
  -Execute 'pythonw.exe' `
  -Argument 'monitor.py start' `
  -WorkingDirectory 'C:\path\to\dea-monitor'

$trigger = New-ScheduledTaskTrigger -Daily -At '8:00AM'

$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable `
  -RestartCount 3 `
  -RestartInterval (New-TimeSpan -Minutes 5) `
  -ExecutionTimeLimit (New-TimeSpan -Hours 0)

Register-ScheduledTask `
  -TaskName 'DEA Cannabis Rescheduling Monitor' `
  -Action $action `
  -Trigger $trigger `
  -Settings $settings `
  -Description 'Monitors federal sources for cannabis rescheduling actions.' `
  -Force
```

Then start it immediately:

```powershell
Start-ScheduledTask -TaskName 'DEA Cannabis Rescheduling Monitor'
```

### Useful commands

```bash
# Check if running
tasklist | findstr pythonw

# View logs
type monitor.log

# Check poll history
python monitor.py status

# Stop the monitor
taskkill /f /im pythonw.exe
```

## Configuration

All settings are in `.env`. See `.env.example` for the full list.

### Required: At least one alert channel

**Telegram** (easiest to set up):
1. Message [@BotFather](https://t.me/BotFather) on Telegram, create a bot, get the token
2. Message your bot, then get your chat ID from `https://api.telegram.org/bot<TOKEN>/getUpdates`
3. Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`

**Twilio SMS**:
1. Sign up at [twilio.com](https://www.twilio.com/)
2. Get Account SID, Auth Token, and a phone number
3. Set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `TWILIO_TO_NUMBER`

**Email (Gmail)**:
1. Enable 2FA on your Google account
2. Generate an app password at [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords)
3. Set `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM`, `EMAIL_TO`

### Optional: Regulations.gov API

1. Get a free API key at [api.data.gov/signup](https://api.data.gov/signup/)
2. Set `REGULATIONS_GOV_API_KEY` in `.env`
3. Without this, the Regulations.gov source is skipped (other 4 sources still work)

## How Deduplication Works

Every matched document is hashed and stored in a local SQLite database (`monitor.db`). On subsequent polls, documents already seen are skipped. This means:
- You never get duplicate alerts for the same document
- The database is local to each machine (your coworker's instance tracks its own state)
- Delete `monitor.db` to reset and re-alert on everything

## Files

```
monitor.py       # Main entry point + scheduler
sources.py       # 5 source polling functions
alerts.py        # Multi-channel alert dispatch
config.py        # Configuration from .env
db.py            # SQLite persistence layer
.env.example     # Template for credentials
requirements.txt # Python dependencies
```
