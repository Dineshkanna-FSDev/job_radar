#!/usr/bin/env bash
set -euo pipefail

source "$HOME/job-radar/.env"
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

WORK_DIR="$HOME/job-radar"
SEEN_FILE="$WORK_DIR/seen_jobs.txt"
LOG_FILE="$WORK_DIR/radar.log"
TODAY=$(date +"%Y-%m-%d")

touch "$SEEN_FILE"
cd "$WORK_DIR"

echo "[$TODAY $(date +%T)] Starting 2027 job scan..." >> "$LOG_FILE"

PROMPT="Today is $TODAY. Do 2-3 quick web searches for fresh Indian off-campus drives, software/IT internships, walk-in interviews, and hiring challenges open to 2027 batch / 2027 passout B.Tech students.

Read '$SEEN_FILE'. Skip ANY job whose URL or heading is already inside '$SEEN_FILE'. Ignore roles requiring 1+ years of experience.

For up to 8 new valid matches:
1. Append its URL and heading to '$SEEN_FILE'.
2. Output ONLY these exact 3 lines per job (no intro, no extra text):

<b>[JD Heading - Role at Company]</b>
📍 Place: [City / State / Remote / Hybrid]
🔗 Apply: [Direct URL]

Separate each job block with one blank line.
If NO new 2027 opportunities are found, output ONLY: NONE"

RESPONSE=$(agy -p "$PROMPT" --effort medium --print-timeout 3m --dangerously-skip-permissions 2>>"$LOG_FILE" || echo "ERROR")

if [[ "$RESPONSE" == "ERROR" || -z "$RESPONSE" ]]; then
  echo "[$TODAY $(date +%T)] agy failed or timed out." >> "$LOG_FILE"
  exit 1
fi

CLEAN_RESPONSE=$(echo "$RESPONSE" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')

if [[ "$CLEAN_RESPONSE" == "NONE" ]]; then
  echo "[$TODAY $(date +%T)] No new 2027 jobs found." >> "$LOG_FILE"
  exit 0
fi

curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
  -d chat_id="${TELEGRAM_CHAT_ID}" \
  -d parse_mode="HTML" \
  -d disable_web_page_preview="true" \
  --data-urlencode text="🚨 <b>2027 JD Radar ($TODAY)</b>

${CLEAN_RESPONSE}" > /dev/null

echo "[$TODAY $(date +%T)] Sent new job alert to Telegram." >> "$LOG_FILE"
