#!/usr/bin/env bash
# Launch Server-1/2/3 on ports 9001/9002/9003. Ctrl+C stops all three.
set -euo pipefail
cd "$(dirname "$0")"
PYTHON="${PYTHON:-python3}"
mkdir -p logs

pids=()
cleanup() {
  echo; echo "Stopping instances..."
  kill "${pids[@]}" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

for i in 1 2 3; do
  port=$((9000 + i))
  "$PYTHON" app.py --port "$port" --server-name "Server-$i" > "logs/server-$i.log" 2>&1 &
  pids+=($!)
  echo "Started Server-$i on http://localhost:$port  (pid ${pids[-1]}, log: logs/server-$i.log)"
done

echo "All 3 instances running. Press Ctrl+C to stop."
wait
