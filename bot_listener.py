#!/usr/bin/env python3
import os
import re
import subprocess
import time
from datetime import datetime
import requests

WORK_DIR = os.path.expanduser("~/job-radar")
ENV_FILE = os.path.join(WORK_DIR, ".env")
LOG_FILE = os.path.join(WORK_DIR, "bot.log")

def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")

def load_env(path):
    with open(path, "r") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k] = v.strip('"').strip("'")

load_env(ENV_FILE)
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
ALLOWED_CHAT_ID = str(os.environ["TELEGRAM_CHAT_ID"])
BASE_URL = f"https://api.telegram.org/bot{TOKEN}"

COMMANDS = {
    "/1day": (
        "posted within the last 24 hours that are currently open and accepting applications",
        "Past 24 Hours",
    ),
    "/1week": (
        "posted within the last 7 days (1 week) that are currently open and accepting applications",
        "Past 1 Week",
    ),
    "/1month": (
        "posted within the last 30 days (1 month) that are currently open and accepting applications",
        "Past 1 Month",
    ),
    "/available_jobs": (
        "currently open and actively accepting applications right now across career portals, Unstop, LinkedIn, Naukri, Internshala, walk-ins, and hiring challenges, regardless of when they were first posted",
        "All Currently Open & Active Jobs",
    ),
}

def sanitize_html(text):
    # Remove markdown fences if agy wraps output in ```html ... ```
    text = re.sub(r"^```[a-zA-Z]*\n?", "", text.strip())
    text = re.sub(r"\n?```$", "", text.strip())
    # Escape raw '&' that are not already valid HTML entities
    text = re.sub(r"&(?!amp;|lt;|gt;|quot;|#\d+;)", "&amp;", text)
    return text

def split_blocks(text, max_len=3800):
    blocks = text.split("\n\n")
    chunks = []
    current = ""
    for block in blocks:
        candidate = f"{current}\n\n{block}".strip() if current else block
        if len(candidate) <= max_len:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = block[:max_len]
    if current:
        chunks.append(current)
    return chunks

def send_message(chat_id, text):
    for chunk in split_blocks(text):
        resp = requests.post(
            f"{BASE_URL}/sendMessage",
            data={
                "chat_id": chat_id,
                "text": chunk,
                "parse_mode": "HTML",
                "disable_web_page_preview": "true",
            },
            timeout=20,
        )
        if not resp.ok:
            log(f"HTML send failed ({resp.status_code}): {resp.text} — retrying plain text")
            plain = re.sub(r"</?b>", "", chunk)
            requests.post(
                f"{BASE_URL}/sendMessage",
                data={
                    "chat_id": chat_id,
                    "text": plain,
                    "disable_web_page_preview": "true",
                },
                timeout=20,
            )

def parse_command(raw_text):
    cleaned = raw_text.strip().lower()
    # Handle "/1day@YourBotName"
    if "@" in cleaned:
        cleaned = cleaned.split("@", 1)[0]
    # Normalize spaced inputs like "/1 day", "/1 week", "/1 month", "/available jobs"
    compact = cleaned.replace(" ", "")
    if compact in ("/1day", "/1d"):
        return "/1day"
    if compact in ("/1week", "/1w"):
        return "/1week"
    if compact in ("/1month", "/1m"):
        return "/1month"
    if compact in ("/available_jobs", "/availablejobs", "/available"):
        return "/available_jobs"
    if compact in ("/start", "/help"):
        return compact
    return cleaned

def run_agy_search(condition_desc):
    today = datetime.now().strftime("%Y-%m-%d")
    prompt = (
        f"Today is {today}. Search the web for Indian off-campus drives, software/IT internships, "
        f"walk-in interviews, and hiring challenges {condition_desc} that are eligible for "
        f"2027 batch / 2027 passout B.Tech IT/CS students.\n\n"
        f"Rules:\n"
        f"1. Skip any listing whose application deadline has already passed or says 'closed' or 'no longer accepting applications'.\n"
        f"2. Ignore roles requiring 1+ years of experience or restricted strictly to 2024/2025/2026 graduates.\n"
        f"3. Output up to 10 best open matches using ONLY these exact 3 lines per job (no intro, no markdown code blocks, no extra text):\n\n"
        f"<b>[JD Heading - Role at Company]</b>\n"
        f"📍 Place: [City / State / Remote / Hybrid]\n"
        f"🔗 Apply: [Direct URL]\n\n"
        f"Separate each job block with one blank line.\n"
        f"If NO open 2027 opportunities are found, output ONLY: NONE"
    )
    env = os.environ.copy()
    env["PATH"] = f"{os.path.expanduser('~/.local/bin')}:/usr/local/bin:/usr/bin:/bin:" + env.get("PATH", "")

    try:
        res = subprocess.run(
            ["agy", "-p", prompt, "--effort", "medium", "--print-timeout", "3m", "--dangerously-skip-permissions"],
            cwd=WORK_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=200,
        )
        if res.returncode != 0:
            log(f"agy exited with {res.returncode}: {res.stderr.strip()}")
        return res.stdout.strip(), res.stderr.strip()
    except subprocess.TimeoutExpired:
        log("agy timed out after 200s")
        return "", "Search timed out after 3 minutes."

def main():
    offset = 0
    log("Bot listener started. Waiting for commands...")
    while True:
        try:
            resp = requests.get(
                f"{BASE_URL}/getUpdates",
                params={"offset": offset, "timeout": 30},
                timeout=40,
            ).json()

            if not resp.get("ok"):
                log(f"getUpdates error: {resp}")
                time.sleep(5)
                continue

            for update in resp.get("result", []):
                offset = update["update_id"] + 1
                msg = update.get("message", {})
                chat_id = str(msg.get("chat", {}).get("id", ""))
                raw_text = msg.get("text", "")
                if not raw_text:
                    continue

                log(f"Received from {chat_id}: {raw_text!r}")
                if chat_id != ALLOWED_CHAT_ID:
                    log(f"Ignored unauthorized chat_id {chat_id} (expected {ALLOWED_CHAT_ID})")
                    continue

                cmd = parse_command(raw_text)
                if cmd in ("/start", "/help"):
                    send_message(
                        chat_id,
                        "🤖 <b>2027 Job Radar Commands:</b>\n"
                        "/available_jobs — All currently open &amp; active 2027 jobs\n"
                        "/1day — Open jobs posted in the last 24 hours\n"
                        "/1week — Open jobs posted in the last 7 days\n"
                        "/1month — Open jobs posted in the last 30 days",
                    )
                elif cmd in COMMANDS:
                    condition_desc, label = COMMANDS[cmd]
                    send_message(chat_id, f"🔍 Searching <b>{label}</b> for 2027 batch... (~30–45s)")
                    output, err = run_agy_search(condition_desc)
                    if not output:
                        send_message(chat_id, f"⚠️ Search returned empty output. {err[:200]}")
                    elif output == "NONE":
                        send_message(chat_id, f"No open 2027 opportunities found for <b>{label}</b>.")
                    else:
                        clean_out = sanitize_html(output)
                        send_message(chat_id, f"🚨 <b>2027 Jobs — {label}</b>\n\n{clean_out}")
                else:
                    send_message(chat_id, "Unknown command. Try /available_jobs, /1day, /1week, or /1month.")
        except Exception as e:
            log(f"Polling loop error: {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()
