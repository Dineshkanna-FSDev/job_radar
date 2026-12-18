# 2027 Job Radar

Automated job and internship discovery system for **2027 batch / 2027 passout B.Tech (IT/CS)** students in India. It combines scheduled web scans (`job_radar.sh`) with an interactive on-demand Telegram bot (`bot_listener.py`), powered by the `agy` (Antigravity) CLI and delivered directly to Telegram.

---

## Overview

Finding off-campus drives, internships, walk-in interviews, and hiring challenges across dozens of portals is repetitive and time-sensitive. **2027 Job Radar** automates this workflow in two ways:

1. **Automated Scheduled Scans (`job_radar.sh`)**: Periodically queries `agy` to search the web for fresh 2027-eligible opportunities, deduplicates results against `seen_jobs.txt`, and sends new matches to your Telegram chat.
2. **On-Demand Telegram Bot (`bot_listener.py`)**: Runs continuously via Telegram Bot API long polling (`getUpdates`) so you can request currently open jobs or filter by timeframe (`/1day`, `/1week`, `/1month`, `/available_jobs`) at any time.

---

## Features

- **Targeted 2027 Batch Filtering**: Searches specifically for Indian off-campus drives, software/IT internships, walk-in interviews, and hiring challenges open to 2027 B.Tech passouts while excluding roles requiring 1+ years of experience (and, in the bot, roles restricted to 2024/2025/2026 graduates or closed listings).
- **Persistent Deduplication**: Scheduled scans read and append matched URLs/headings to `seen_jobs.txt`, avoiding duplicate notifications across runs (up to 8 new matches per scan).
- **Interactive Bot Commands**: Supports `/available_jobs`, `/1day`, `/1week`, `/1month`, `/start`, and `/help`, including shorthand aliases (`/1d`, `/1w`, `/1m`, `/available`) and `@BotName` suffixes.
- **Single-Chat Authorization**: `bot_listener.py` checks every incoming message against `TELEGRAM_CHAT_ID` (`ALLOWED_CHAT_ID`) and ignores unauthorized chats.
- **Resilient Telegram Formatting**: Strips stray markdown code fences, escapes raw `&` entities for Telegram HTML mode, disables web page previews, splits long outputs along job-block boundaries (`<= 3800` chars), and automatically falls back to plain text if HTML parsing fails.
- **Systemd User Integration**: Designed to run cleanly in the background under `systemd --user` services and timers with separate `radar.log` and `bot.log` files.

---

## Architecture

```text
+-------------------------------------------------------------------------+
|                        1. Scheduled Radar Flow                          |
+-------------------------------------------------------------------------+

  systemd timer (job-radar.timer)
         |
         v
  job-radar.service  --->  job_radar.sh
                                |
          +---------------------+---------------------+
          |                                           |
          v                                           v
   reads .env & seen_jobs.txt                 invokes `agy -p ...`
                                              (2-3 web searches, 3m timeout)
                                                      |
          +-------------------------------------------+
          |
          +---> appends new URLs/headings to seen_jobs.txt
          +---> writes status to radar.log
          +---> if new jobs != NONE:
                   curl POST sendMessage (HTML) ---> Telegram Bot API ---> User Chat


+-------------------------------------------------------------------------+
|                      2. Interactive Telegram Bot Flow                   |
+-------------------------------------------------------------------------+

  User Chat  <--- Telegram Bot API (getUpdates / sendMessage) --->  bot_listener.py
                                                                   (.venv Python)
                                                                          |
                                                       +------------------+------------------+
                                                       |                                     |
                                                       v                                     v
                                              Validates chat_id                      Logs to bot.log
                                              == TELEGRAM_CHAT_ID
                                                       |
                                                       v
                                              parse_command() -> /1day, /1week,
                                              /1month, /available_jobs
                                                       |
                                                       v
                                              subprocess `agy -p ...`
                                              (up to 10 open matches, 200s timeout)
                                                       |
                                                       v
                                              sanitize_html() & split_blocks()
                                                       |
                                                       v
                                              POST sendMessage ---> User Chat
```

---

## Project Structure

```text
job-radar/
├── job_radar.sh        # Scheduled scan script: runs agy, updates seen_jobs.txt, posts via curl
├── bot_listener.py     # Long-polling Telegram bot for on-demand job queries
├── .env.example        # Template for required Telegram environment variables
├── .gitignore          # Excludes secrets, virtualenv, caches, logs, and seen_jobs.txt
└── README.md           # Project documentation

# Local runtime / ignored files (not tracked in Git):
├── .env                # Real TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID (chmod 600)
├── .venv/              # Python virtual environment (requests)
├── seen_jobs.txt       # Deduplication log of previously alerted URLs & headings
├── radar.log           # Execution & delivery logs for job_radar.sh
└── bot.log             # Polling, command, and error logs for bot_listener.py
```

---

## Prerequisites

- **Linux** with `systemd` user services (`systemctl --user`)
- **Bash** and **`curl`**
- **Python 3** (with `venv` support) and `requests`
- **`agy` CLI** installed and authenticated on your `PATH` (scripts prepend `~/.local/bin:/usr/local/bin:/usr/bin:/bin`)
- **Telegram Bot Token** created via [@BotFather](https://t.me/BotFather)
- **Telegram Chat ID** (your numeric user/chat ID, e.g. from [@userinfobot](https://t.me/userinfobot) or the `getUpdates` endpoint)

---

## Setup Steps

> **Note:** Both `job_radar.sh` and `bot_listener.py` expect the project directory at `~/job-radar` (`$HOME/job-radar`).

1. **Clone the repository**
   ```bash
   git clone https://github.com/Dineshkanna-FSDev/job_radar.git ~/job-radar
   cd ~/job-radar
   ```

2. **Create `.env` from `.env.example`**
   ```bash
   cp .env.example .env
   chmod 600 .env
   ```
   Edit `.env` and fill in your credentials:
   ```env
   TELEGRAM_BOT_TOKEN="123456789:ABCdefYourRealBotTokenHere"
   TELEGRAM_CHAT_ID="123456789"
   ```

3. **Set up the Python virtual environment**
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install --upgrade pip requests
   ```

4. **Make scripts executable**
   ```bash
   chmod +x job_radar.sh bot_listener.py
   ```

5. **Test manually before enabling services**
   - Test a scheduled scan:
     ```bash
     ./job_radar.sh
     cat radar.log
     ```
   - Test the bot listener in the foreground (send `/start` or `/1day` to your bot in Telegram, then press `Ctrl+C` to stop):
     ```bash
     .venv/bin/python bot_listener.py
     ```

---

## Systemd User Services & Timers

Create the user unit directory if it does not exist:

```bash
mkdir -p ~/.config/systemd/user
```

### 1. `job-radar.service`

Runs a single scheduled scan via `job_radar.sh`.

`~/.config/systemd/user/job-radar.service`:
```ini
[Unit]
Description=2027 Job Radar Scheduled Scan
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
WorkingDirectory=%h/job-radar
ExecStart=%h/job-radar/job_radar.sh
```

### 2. `job-radar.timer`

Triggers `job-radar.service` on a schedule (adjust `OnCalendar` to your preferred cadence, e.g., every 4 hours or twice daily):

`~/.config/systemd/user/job-radar.timer`:
```ini
[Unit]
Description=Run 2027 Job Radar periodically

[Timer]
OnCalendar=*-*-* 00/4:00:00
Persistent=true

[Install]
WantedBy=timers.target
```

### 3. `job-bot-listener.service`

Keeps `bot_listener.py` running continuously using the `.venv` Python interpreter.

`~/.config/systemd/user/job-bot-listener.service`:
```ini
[Unit]
Description=2027 Job Radar Telegram Bot Listener
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/job-radar
ExecStart=%h/job-radar/.venv/bin/python %h/job-radar/bot_listener.py
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
```

### Enable and Start Units

```bash
systemctl --user daemon-reload
systemctl --user enable --now job-radar.timer
systemctl --user enable --now job-bot-listener.service
```

To keep user timers and services active even when you are logged out:

```bash
sudo loginctl enable-linger "$USER"
```

---

## Telegram Bot Commands

Send any of these commands to your bot from the authorized `TELEGRAM_CHAT_ID`:

| Command | Aliases | Description |
| --- | --- | --- |
| `/available_jobs` | `/availablejobs`, `/available` | Searches for all currently open and active 2027 jobs across career portals, Unstop, LinkedIn, Naukri, Internshala, walk-ins, and hiring challenges regardless of post date. |
| `/1day` | `/1d`, `/1 day` | Searches for currently open 2027 jobs posted within the last 24 hours. |
| `/1week` | `/1w`, `/1 week` | Searches for currently open 2027 jobs posted within the last 7 days (1 week). |
| `/1month` | `/1m`, `/1 month` | Searches for currently open 2027 jobs posted within the last 30 days (1 month). |
| `/start`, `/help` | — | Displays the list of supported bot commands. |

- Commands also work with a bot username suffix (e.g., `/1day@YourBotName`).
- Each query triggers `agy` with a 3-minute print timeout (`200s` subprocess timeout) and returns up to **10** open matches.

---

## Sample Output

### Scheduled Radar Alert (`job_radar.sh`)

```text
🚨 2027 JD Radar (2026-12-18)

ExampleTech Off-Campus Intern Hiring - Software Engineer Intern (2027 Batch)
📍 Place: Bengaluru / Hybrid
🔗 Apply: https://careers.exampletech.com/jobs/2027-swe-intern

CloudScale India - 2027 Graduate Tech Challenge & Internship Drive
📍 Place: Remote (India)
🔗 Apply: https://unstop.com/hackathons/cloudscale-2027-challenge
```

### Interactive Bot Response (`/1day` via `bot_listener.py`)

First, the bot acknowledges the request:
```text
🔍 Searching Past 24 Hours for 2027 batch... (~30–45s)
```

Then it sends the formatted results (or a "no matches found" notice):
```text
🚨 2027 Jobs — Past 24 Hours

FinPulse Systems - Software Development Intern (B.Tech 2027 Passout)
📍 Place: Hyderabad, Telangana
🔗 Apply: https://jobs.finpulse.in/internships/sde-2027

NextWave Labs - Winter/Summer Engineering Internship Drive
📍 Place: Pune / Remote
🔗 Apply: https://nextwavelabs.io/careers/2027-intern
```

*(Job headings are rendered in **bold** in Telegram via `parse_mode="HTML"`.)*

---

## Maintenance Commands

```bash
# Check status of timer, scan service, and bot listener
systemctl --user status job-radar.timer job-radar.service job-bot-listener.service

# List upcoming timer triggers
systemctl --user list-timers --all

# Trigger a radar scan immediately
systemctl --user start job-radar.service

# Restart the Telegram bot listener after code changes
systemctl --user restart job-bot-listener.service

# Tail script log files
tail -f ~/job-radar/radar.log
tail -f ~/job-radar/bot.log

# Inspect systemd journal logs
journalctl --user -u job-bot-listener.service -f
journalctl --user -u job-radar.service -n 50 --no-pager

# Check how many jobs have been recorded in seen_jobs.txt
wc -l ~/job-radar/seen_jobs.txt
```

---

## Security Notes

- **Secret Hygiene**: `.env`, `*.log`, `seen_jobs.txt`, and `.venv/` are excluded via `.gitignore`. Never commit real `TELEGRAM_BOT_TOKEN` or `TELEGRAM_CHAT_ID` values.
- **File Permissions**: Keep `.env` readable only by your user (`chmod 600 ~/job-radar/.env`).
- **Chat Authorization**: `bot_listener.py` compares incoming `message.chat.id` against `ALLOWED_CHAT_ID` (`TELEGRAM_CHAT_ID`) and drops messages from any other chat ID while logging the event to `bot.log`.
- **Non-Interactive `agy` Execution**: Both `job_radar.sh` and `bot_listener.py` invoke `agy` with `--dangerously-skip-permissions` so automated web searches (and `seen_jobs.txt` updates in `job_radar.sh`) can complete unattended. Run these scripts only under your own unprivileged user account inside this workspace.
- **Local Logs**: `bot.log` records incoming chat IDs and command text, and `radar.log` records scan timestamps and `agy` errors. Keep logs local and out of version control.

---

## Roadmap

- [ ] Add a `requirements.txt` / `pyproject.toml` for reproducible Python dependency management
- [ ] Parameterize target graduation year, degree/branches, and location preferences via `.env` or a config file
- [ ] Add optional deduplication and `seen_jobs.txt` integration or SQLite storage for bot queries
- [ ] Rotate or prune old entries in `seen_jobs.txt` and log files automatically
- [ ] Add unit tests for `parse_command()`, `sanitize_html()`, and `split_blocks()` in `bot_listener.py`
- [ ] Support optional Telegram webhook mode or inline keyboard pagination for large result sets
