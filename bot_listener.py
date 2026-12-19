#!/usr/bin/env python3
import os
import re
import subprocess
import time
from datetime import datetime
from urllib.parse import quote_plus
import requests
from bs4 import BeautifulSoup

WORK_DIR = os.path.expanduser("~/job-radar")
ENV_FILE = os.path.join(WORK_DIR, ".env")
LOG_FILE = os.path.join(WORK_DIR, "bot.log")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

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
        "r86400",
    ),
    "/1week": (
        "posted within the last 7 days (1 week) that are currently open and accepting applications",
        "Past 1 Week",
        "r604800",
    ),
    "/1month": (
        "posted within the last 30 days (1 month) that are currently open and accepting applications",
        "Past 1 Month",
        "r2592000",
    ),
    "/available_jobs": (
        "currently open and actively accepting applications right now across career portals, Unstop, LinkedIn, Naukri, Internshala, walk-ins, and hiring challenges, regardless of when they were first posted",
        "All Currently Open & Active Jobs",
        "r2592000",
    ),
}

def sanitize_html(text):
    text = re.sub(r"^```[a-zA-Z]*\n?", "", text.strip())
    text = re.sub(r"\n?```$", "", text.strip())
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

def fetch_linkedin_guest(keywords, location="India", tpr="r604800", easy_apply_only=False, limit=6):
    """Fetch public LinkedIn job cards via guest endpoint (no login required)."""
    params = {
        "keywords": keywords,
        "location": location,
        "start": "0",
    }
    if tpr:
        params["f_TPR"] = tpr
    if easy_apply_only:
        params["f_AL"] = "true"

    url = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
    try:
        resp = requests.get(url, params=params, headers=HEADERS, timeout=20)
        if resp.status_code != 200:
            log(f"LinkedIn guest API returned {resp.status_code} (easy_apply={easy_apply_only})")
            return []
        soup = BeautifulSoup(resp.text, "html.parser")
        cards = soup.select("li")
        results = []
        for card in cards[:limit]:
            title_el = card.select_one("h3.base-search-card__title")
            company_el = card.select_one("h4.base-search-card__subtitle")
            loc_el = card.select_one("span.job-search-card__location")
            link_el = card.select_one("a.base-card__full-link")
            if not (title_el and company_el and link_el):
                continue
            raw_link = link_el.get("href", "").split("?")[0]
            job_id_match = re.search(r"-(\d+)(?:/)?$", raw_link)
            job_id = job_id_match.group(1) if job_id_match else raw_link
            results.append({
                "id": job_id,
                "title": title_el.get_text(strip=True),
                "company": company_el.get_text(strip=True),
                "location": loc_el.get_text(strip=True) if loc_el else "India",
                "url": raw_link,
                "apply_type": "⚡ Easy Apply" if easy_apply_only else "🌐 Apply (Company Site)",
            })
        return results
    except Exception as e:
        log(f"LinkedIn fetch error: {e}")
        return []

def get_linkedin_jobs(tpr="r604800", easy_only=False, max_each=5):
    keywords = "software engineer intern 2027"
    easy_jobs = fetch_linkedin_guest(keywords, "India", tpr=tpr, easy_apply_only=True, limit=max_each)
    if easy_only:
        return easy_jobs

    time.sleep(2)  # polite delay to avoid guest API throttling
    all_jobs = fetch_linkedin_guest(keywords, "India", tpr=tpr, easy_apply_only=False, limit=max_each * 2)
    easy_ids = {j["id"] for j in easy_jobs}
    external_jobs = [j for j in all_jobs if j["id"] not in easy_ids][:max_each]
    return easy_jobs + external_jobs

def format_linkedin_jobs(jobs):
    blocks = []
    for j in jobs:
        title = sanitize_html(f"{j['title']} at {j['company']}")
        loc = sanitize_html(j["location"])
        blocks.append(
            f"<b>[{j['apply_type']}] {title}</b>\n"
            f"📍 Place: {loc}\n"
            f"🔗 Apply: {j['url']}"
        )
    return "\n\n".join(blocks)

def parse_command(raw_text):
    cleaned = raw_text.strip().lower()
    if "@" in cleaned:
        cleaned = cleaned.split("@", 1)[0]
    compact = cleaned.replace(" ", "")
    if compact in ("/1day", "/1d"):
        return "/1day"
    if compact in ("/1week", "/1w"):
        return "/1week"
    if compact in ("/1month", "/1m"):
        return "/1month"
    if compact in ("/available_jobs", "/availablejobs", "/available"):
        return "/available_jobs"
    if compact in ("/linkedin", "/li"):
        return "/linkedin"
    if compact in ("/linkedin_easy", "/easyapply", "/li_easy"):
        return "/linkedin_easy"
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
    log("Bot listener started (agy + LinkedIn Easy Apply / External Apply). Waiting for commands...")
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
                        "/available_jobs — All open 2027 jobs + LinkedIn\n"
                        "/1day — Open jobs (last 24h) + LinkedIn\n"
                        "/1week — Open jobs (last 7d) + LinkedIn\n"
                        "/1month — Open jobs (last 30d) + LinkedIn\n"
                        "/linkedin — Fast LinkedIn-only (Easy &amp; External Apply)\n"
                        "/linkedin_easy — Fast LinkedIn Easy Apply only",
                    )
                elif cmd == "/linkedin":
                    send_message(chat_id, "🔍 Fetching <b>LinkedIn Jobs (Easy Apply &amp; External)</b> from the past week...")
                    li_jobs = get_linkedin_jobs(tpr="r604800", easy_only=False, max_each=5)
                    if li_jobs:
                        send_message(chat_id, f"💼 <b>LinkedIn Jobs (Past 7 Days)</b>\n\n{format_linkedin_jobs(li_jobs)}")
                    else:
                        send_message(chat_id, "No LinkedIn jobs returned right now (try again in a minute).")
                elif cmd == "/linkedin_easy":
                    send_message(chat_id, "⚡ Fetching <b>LinkedIn Easy Apply</b> jobs from the past week...")
                    li_jobs = get_linkedin_jobs(tpr="r604800", easy_only=True, max_each=8)
                    if li_jobs:
                        send_message(chat_id, f"⚡ <b>LinkedIn Easy Apply (Past 7 Days)</b>\n\n{format_linkedin_jobs(li_jobs)}")
                    else:
                        send_message(chat_id, "No LinkedIn Easy Apply jobs returned right now.")
                elif cmd in COMMANDS:
                    condition_desc, label, tpr = COMMANDS[cmd]
                    send_message(chat_id, f"🔍 Searching <b>{label}</b> (Web + LinkedIn)... (~30–45s)")

                    # 1. Fetch LinkedIn Easy Apply + External Apply
                    li_jobs = get_linkedin_jobs(tpr=tpr, easy_only=False, max_each=4)
                    if li_jobs:
                        send_message(chat_id, f"💼 <b>LinkedIn — {label}</b>\n\n{format_linkedin_jobs(li_jobs)}")

                    # 2. Run agy web search
                    output, err = run_agy_search(condition_desc)
                    if not output:
                        send_message(chat_id, f"⚠️ Web search returned empty output. {err[:200]}")
                    elif output == "NONE":
                        send_message(chat_id, f"No extra web listings found for <b>{label}</b>.")
                    else:
                        clean_out = sanitize_html(output)
                        send_message(chat_id, f"🚨 <b>2027 Web Jobs — {label}</b>\n\n{clean_out}")
                else:
                    send_message(chat_id, "Unknown command. Try /available_jobs, /1day, /1week, /1month, /linkedin, or /linkedin_easy.")
        except Exception as e:
            log(f"Polling loop error: {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()
