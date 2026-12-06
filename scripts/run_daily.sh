#!/usr/bin/env bash
# One daily pipeline run: stops when the daily quota is used up.
# Use from cron or GitHub Actions. Set GEMINI_API_KEY in the environment or .env.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

if [ -z "${GEMINI_API_KEY:-}" ]; then
  echo "ERROR: GEMINI_API_KEY is not set" >&2
  exit 2
fi

exec python3 scripts/pipeline.py --once \
  --daily-requests "${DAILY_REQUESTS:-500}" \
  --batch-gen "${BATCH_GEN:-25}" \
  --batch-verify "${BATCH_VERIFY:-20}" \
  --batch-translate "${BATCH_TRANSLATE:-15}" \
  "$@"
