#!/usr/bin/env bash
# Example cron job for running a digest.
# Add to crontab: 0 8,20 * * * /path/to/scripts/cron_digest.sh
set -euo pipefail

cd "$(dirname "$0")/.."
source .venv/bin/activate 2>/dev/null || true

exec python -m intel_aggregator.main run-digest-once --env-file .env
