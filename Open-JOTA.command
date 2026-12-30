#!/bin/bash
# Double-click to open JOTA Content Studio. Runs only on this Mac (127.0.0.1). Close this window to stop it.
cd "$(dirname "$0")" || exit 1
PORT=8501
URL="http://127.0.0.1:$PORT"

if [ ! -x .venv/bin/streamlit ]; then
  echo "Setup missing. Run once in this folder:"
  echo "  uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt"
  read -r -p "Press Return to close." _; exit 1
fi

if curl -s -o /dev/null "$URL/_stcore/health"; then
  open "$URL"; exit 0   # already running: just open it
fi

.venv/bin/streamlit run app.py --server.port "$PORT" --server.headless true --server.address 127.0.0.1 >/tmp/jota-app.log 2>&1 &
APP=$!
trap 'kill $APP 2>/dev/null' EXIT INT TERM HUP

for _ in $(seq 1 30); do
  curl -s -o /dev/null "$URL/_stcore/health" && break
  kill -0 $APP 2>/dev/null || { echo "App failed to start. See /tmp/jota-app.log"; read -r -p "Press Return." _; exit 1; }
  sleep 0.5
done
open "$URL"
echo "JOTA Content Studio is running at $URL"
echo "Close this window or press Ctrl+C to stop."
wait $APP
