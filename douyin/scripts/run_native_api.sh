#!/usr/bin/env bash
# Quản lý tiến trình native Douyin_TikTok_Download_API (v4, không cần Docker) trên 127.0.0.1:8080.
# Cách dùng:
#   run_native_api.sh --foreground -> chạy foreground (dùng cho systemd / launchd)
#   run_native_api.sh --ensure     -> kiểm tra nếu chưa sống thì tự bật nền (dùng cho @reboot / cron watchdog)
#   run_native_api.sh --restart    -> đồng bộ lại Cookie rồi khởi động lại sạch sẽ
#   run_native_api.sh --stop       -> dừng tiến trình
#   run_native_api.sh --status     -> kiểm tra trạng thái HTTP 127.0.0.1:8080

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOUYIN_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${DOUYIN_DIR}/.." && pwd)"
STATE_DIR="${DOUYIN_DIR}/state"
API_DIR="${STATE_DIR}/douyin_api_v4"
API_VENV="${API_DIR}/.venv"
PID_FILE="${STATE_DIR}/douyin_api.pid"
LOG_FILE="${STATE_DIR}/douyin_api.log"
HOST="${DOUYIN_API_HOST:-127.0.0.1}"
PORT="${DOUYIN_API_PORT:-8080}"

mkdir -p "${STATE_DIR}"

# Chọn Python có sẵn cho bước sync_cookie.py
if [ -x "${REPO_ROOT}/.venv/bin/python" ]; then
  PIPELINE_PY="${REPO_ROOT}/.venv/bin/python"
elif [ -x "${DOUYIN_DIR}/.venv/bin/python" ]; then
  PIPELINE_PY="${DOUYIN_DIR}/.venv/bin/python"
else
  PIPELINE_PY="$(command -v python3 || command -v python)"
fi

is_healthy() {
  curl -fsS --max-time 3 "http://${HOST}:${PORT}/docs" >/dev/null 2>&1
}

wait_healthy() {
  local max_sec="${1:-25}"
  for _ in $(seq 1 "${max_sec}"); do
    if is_healthy; then
      return 0
    fi
    sleep 1
  done
  return 1
}

sync_cookie() {
  if [ -d "${API_DIR}" ]; then
    "${PIPELINE_PY}" "${SCRIPT_DIR}/sync_cookie.py" "${API_DIR}" >/dev/null 2>&1 || true
  fi
}

systemd_mode() {
  if ! command -v systemctl >/dev/null 2>&1; then
    echo "none"
    return
  fi
  if [ -f /etc/systemd/system/muse-douyin-api.service ] && [ -d /run/systemd/system ]; then
    if [ "$(id -u)" -eq 0 ]; then
      echo "system-root"
      return
    elif sudo -n true 2>/dev/null; then
      echo "system-sudo"
      return
    fi
  fi
  if [ -f "${HOME}/.config/systemd/user/muse-douyin-api.service" ] && systemctl --user status >/dev/null 2>&1; then
    echo "user"
    return
  fi
  echo "none"
}

stop_daemon_only() {
  if [ -f "${PID_FILE}" ]; then
    local pid
    pid="$(cat "${PID_FILE}" 2>/dev/null || true)"
    if [ -n "${pid}" ] && kill -0 "${pid}" 2>/dev/null; then
      kill "${pid}" 2>/dev/null || true
      sleep 1
      kill -9 "${pid}" 2>/dev/null || true
    fi
    rm -f "${PID_FILE}"
  fi
  pkill -f "uvicorn app\.main:app.*--port ${PORT}" 2>/dev/null || true
}

start_daemon() {
  if [ ! -x "${API_VENV}/bin/uvicorn" ]; then
    echo "Chưa cài native Douyin API tại ${API_DIR}. Hãy chạy: bash douyin/scripts/install_native.sh" >&2
    exit 1
  fi
  sync_cookie
  cd "${API_DIR}"
  nohup "${API_VENV}/bin/uvicorn" app.main:app \
    --host "${HOST}" \
    --port "${PORT}" \
    --workers 1 \
    --log-level info >> "${LOG_FILE}" 2>&1 < /dev/null &
  echo $! > "${PID_FILE}"

  if wait_healthy 25; then
    echo "Douyin API native đã chạy tại http://${HOST}:${PORT}/docs (PID $(cat "${PID_FILE}"))"
    return 0
  fi
  echo "Cảnh báo: Douyin API khởi động chậm hoặc lỗi. Xem log: ${LOG_FILE}" >&2
  return 1
}

MODE="$(systemd_mode)"

case "${1:-foreground}" in
  --ensure)
    if is_healthy; then
      exit 0
    fi
    # Nếu tiến trình đang trong quá trình khởi động (ví dụ systemd vừa bật), đợi tối đa 8s trước khi can thiệp
    if pgrep -f "uvicorn app\.main:app.*--port ${PORT}" >/dev/null 2>&1; then
      wait_healthy 8 && exit 0
    fi
    if [ "${MODE}" = "system-root" ]; then
      systemctl restart muse-douyin-api.service
      wait_healthy 25
    elif [ "${MODE}" = "system-sudo" ]; then
      sudo systemctl restart muse-douyin-api.service
      wait_healthy 25
    elif [ "${MODE}" = "user" ]; then
      systemctl --user restart muse-douyin-api.service
      wait_healthy 25
    else
      stop_daemon_only
      start_daemon
    fi
    ;;
  --restart)
    sync_cookie
    if [ "${MODE}" = "system-root" ]; then
      systemctl restart muse-douyin-api.service
      wait_healthy 25 && echo "Đã restart systemd muse-douyin-api.service"
    elif [ "${MODE}" = "system-sudo" ]; then
      sudo systemctl restart muse-douyin-api.service
      wait_healthy 25 && echo "Đã restart systemd muse-douyin-api.service"
    elif [ "${MODE}" = "user" ]; then
      systemctl --user restart muse-douyin-api.service
      wait_healthy 25 && echo "Đã restart user systemd muse-douyin-api.service"
    else
      stop_daemon_only
      start_daemon
    fi
    ;;
  --stop)
    if [ "${MODE}" = "system-root" ]; then
      systemctl stop muse-douyin-api.service
    elif [ "${MODE}" = "system-sudo" ]; then
      sudo systemctl stop muse-douyin-api.service
    elif [ "${MODE}" = "user" ]; then
      systemctl --user stop muse-douyin-api.service
    else
      stop_daemon_only
    fi
    echo "Đã dừng Douyin API native."
    ;;
  --status)
    if is_healthy; then
      echo "RUNNING http://${HOST}:${PORT}/docs (manager=${MODE})"
      exit 0
    else
      echo "STOPPED (manager=${MODE})"
      exit 1
    fi
    ;;
  foreground|--foreground)
    if [ ! -x "${API_VENV}/bin/uvicorn" ]; then
      echo "Chưa cài native Douyin API tại ${API_DIR}. Hãy chạy: bash douyin/scripts/install_native.sh" >&2
      exit 1
    fi
    sync_cookie
    cd "${API_DIR}"
    exec "${API_VENV}/bin/uvicorn" app.main:app \
      --host "${HOST}" \
      --port "${PORT}" \
      --workers 1 \
      --log-level info
    ;;
  *)
    echo "Cách dùng: $0 [--foreground|--ensure|--restart|--stop|--status]" >&2
    exit 2
    ;;
esac
