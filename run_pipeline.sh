#!/usr/bin/env sh
set -eu

INCLUDE_DEMO=0
if [ "${1:-}" = "--demo" ]; then
  INCLUDE_DEMO=1
fi

python ingest.py
if [ "$INCLUDE_DEMO" -eq 1 ]; then
  python simulate_history.py --days 6
fi
python indexer.py
if [ "$INCLUDE_DEMO" -eq 1 ]; then
  python trend_engine.py --include-simulated
else
  python trend_engine.py
fi
