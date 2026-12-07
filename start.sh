#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

# Dọn tiến trình cũ đang chiếm cổng 8000 (nếu có) để luôn nạp code mới nhất
OLD_PIDS=$(lsof -ti :8000 2>/dev/null || true)
if [ -n "$OLD_PIDS" ]; then
  echo ">>> Đang tắt tiến trình cũ trên cổng 8000 ($OLD_PIDS)..."
  kill -9 $OLD_PIDS 2>/dev/null || true
  sleep 0.4
fi

echo ">>> Đang khởi động Su Studio v2.0 tại http://127.0.0.1:8000 ..."
(sleep 1.5 && open "http://127.0.0.1:8000") >/dev/null 2>&1 &
./.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend
