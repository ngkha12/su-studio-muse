#!/usr/bin/env bash
# Cài đặt trọn gói Pipeline Douyin NATIVE (KHÔNG CẦN DOCKER) cho VM của Muse AI.
# Tự động:
#   1. Cài dependencies cho douyin/ vào .venv
#   2. Clone Douyin_TikTok_Download_API nhánh v4 vào douyin/state/douyin_api_v4/ (venv riêng)
#   3. Cấu hình chạy local 127.0.0.1:8080 (không cần root), tắt PyWebIO cho nhẹ RAM, đồng bộ Cookie
#   4. Cài tự động khởi động lại sau restart VM (systemd / launchd + crontab @reboot & watchdog 5 phút)
#   5. Khởi chạy ngay và kiểm chứng HTTP 127.0.0.1:8080/docs + healthcheck
#
# Cách chạy (từ thư mục gốc repo):
#   bash douyin/scripts/install_native.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOUYIN_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${DOUYIN_DIR}/.." && pwd)"
STATE_DIR="${DOUYIN_DIR}/state"
API_DIR="${STATE_DIR}/douyin_api_v4"
API_VENV="${API_DIR}/.venv"
API_REPO="https://github.com/Evil0ctal/Douyin_TikTok_Download_API.git"
API_BRANCH="${DOUYIN_API_BRANCH:-v4}"

chmod +x "${SCRIPT_DIR}/run_native_api.sh" "${SCRIPT_DIR}/install_native.sh"
mkdir -p "${STATE_DIR}"

# Chọn phiên bản Python ổn định nhất (ưu tiên 3.12 / 3.11 / 3.10 vì v4 có nhiều wheel có sẵn)
pick_python() {
  for cand in python3.12 python3.11 python3.10 python3 python; do
    if command -v "${cand}" >/dev/null 2>&1; then
      command -v "${cand}"
      return 0
    fi
  done
  echo "Không tìm thấy Python 3 trên VM." >&2
  exit 1
}

PY_BIN="$(pick_python)"
echo "==> [1/5] Dùng Python: ${PY_BIN} ($("${PY_BIN}" --version))"

# 1. Cài dependencies cho pipeline Douyin
PIPELINE_VENV="${REPO_ROOT}/.venv"
if [ ! -x "${PIPELINE_VENV}/bin/python" ]; then
  "${PY_BIN}" -m venv "${PIPELINE_VENV}"
fi
"${PIPELINE_VENV}/bin/python" -m pip install --upgrade --quiet pip
"${PIPELINE_VENV}/bin/pip" install --quiet -r "${DOUYIN_DIR}/requirements.txt"
echo "    OK: Đã cài douyin/requirements.txt vào ${PIPELINE_VENV}"

# 2. Cài native Douyin_TikTok_Download_API (nhánh v4) trong venv riêng
echo "==> [2/5] Cài Douyin_TikTok_Download_API (nhánh ${API_BRANCH}) không Docker..."
if [ ! -d "${API_DIR}/.git" ]; then
  rm -rf "${API_DIR}"
  git clone --branch "${API_BRANCH}" --depth 1 "${API_REPO}" "${API_DIR}"
else
  git -C "${API_DIR}" fetch --depth 1 origin "${API_BRANCH}" || true
  git -C "${API_DIR}" reset --hard "origin/${API_BRANCH}" || true
fi

if [ ! -x "${API_VENV}/bin/python" ]; then
  "${PY_BIN}" -m venv "${API_VENV}"
fi
"${API_VENV}/bin/python" -m pip install --upgrade --quiet pip

# Cài requirements của v4; nếu Python quá mới khiến pin cũ thiếu wheel thì tự nới pin lõi FastAPI/Pydantic
if ! "${API_VENV}/bin/pip" install --quiet -r "${API_DIR}/requirements.txt"; then
  echo "    Phát hiện Python mới không khớp pin cũ — tự động cài với bản tương thích..."
  "${API_VENV}/bin/pip" install --quiet \
    aiofiles anyio browser-cookie3 certifi click colorama fastapi httpx \
    importlib_resources lz4 markdown-it-py mdurl numpy pycryptodomex \
    pydantic pyfiglet Pygments pypng pywebio pywebio-battery PyYAML \
    qrcode rich starlette tornado typing_extensions ua-parser user-agents \
    uvicorn websockets gmssl "tenacity>=8.2"
fi
echo "    OK: Đã cài native API venv tại ${API_VENV}"

# 3. Vá config.yaml (127.0.0.1:8080, tắt PyWebIO) và đồng bộ Cookie nếu có
echo "==> [3/5] Cấu hình 127.0.0.1:8080 & đồng bộ Cookie..."
"${PIPELINE_VENV}/bin/python" "${SCRIPT_DIR}/sync_cookie.py" "${API_DIR}"

# 4. Thiết lập tự động sống lại sau restart VM (systemd / launchd + crontab fallback)
echo "==> [4/5] Cấu hình auto-restart sau reboot VM..."
OS_NAME="$(uname -s)"
SERVICE_INSTALLED="none"

if [ "${OS_NAME}" = "Darwin" ]; then
  PLIST_DIR="${HOME}/Library/LaunchAgents"
  PLIST_PATH="${PLIST_DIR}/com.sustudio.muse-douyin-api.plist"
  mkdir -p "${PLIST_DIR}"
  cat > "${PLIST_PATH}" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.sustudio.muse-douyin-api</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>${SCRIPT_DIR}/run_native_api.sh</string>
    <string>--foreground</string>
  </array>
  <key>WorkingDirectory</key>
  <string>${REPO_ROOT}</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardOutPath</key>
  <string>${STATE_DIR}/douyin_api.log</string>
  <key>StandardErrorPath</key>
  <string>${STATE_DIR}/douyin_api.log</string>
</dict>
</plist>
EOF
  launchctl unload "${PLIST_PATH}" 2>/dev/null || true
  launchctl load -w "${PLIST_PATH}" 2>/dev/null || true
  SERVICE_INSTALLED="launchd (${PLIST_PATH})"

elif [ "${OS_NAME}" = "Linux" ] && command -v systemctl >/dev/null 2>&1; then
  # Ưu tiên system-level systemd nếu chạy bằng root hoặc có sudo không cần mật khẩu
  if [ "$(id -u)" -eq 0 ] && [ -d /run/systemd/system ]; then
    UNIT_PATH="/etc/systemd/system/muse-douyin-api.service"
    cat > "${UNIT_PATH}" <<EOF
[Unit]
Description=Su Studio Muse Douyin Native API (v4)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=${REPO_ROOT}
ExecStart=/bin/bash ${SCRIPT_DIR}/run_native_api.sh --foreground
Restart=always
RestartSec=5
StandardOutput=append:${STATE_DIR}/douyin_api.log
StandardError=append:${STATE_DIR}/douyin_api.log

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload
    systemctl enable --now muse-douyin-api.service
    SERVICE_INSTALLED="systemd-system (${UNIT_PATH})"

  elif sudo -n true 2>/dev/null && [ -d /run/systemd/system ]; then
    UNIT_PATH="/etc/systemd/system/muse-douyin-api.service"
    sudo tee "${UNIT_PATH}" >/dev/null <<EOF
[Unit]
Description=Su Studio Muse Douyin Native API (v4)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$(id -un)
WorkingDirectory=${REPO_ROOT}
ExecStart=/bin/bash ${SCRIPT_DIR}/run_native_api.sh --foreground
Restart=always
RestartSec=5
StandardOutput=append:${STATE_DIR}/douyin_api.log
StandardError=append:${STATE_DIR}/douyin_api.log

[Install]
WantedBy=multi-user.target
EOF
    sudo systemctl daemon-reload
    sudo systemctl enable --now muse-douyin-api.service
    SERVICE_INSTALLED="systemd-system (${UNIT_PATH})"

  elif systemctl --user status >/dev/null 2>&1; then
    USER_UNIT_DIR="${HOME}/.config/systemd/user"
    UNIT_PATH="${USER_UNIT_DIR}/muse-douyin-api.service"
    mkdir -p "${USER_UNIT_DIR}"
    cat > "${UNIT_PATH}" <<EOF
[Unit]
Description=Su Studio Muse Douyin Native API (v4)
After=network-online.target

[Service]
Type=simple
WorkingDirectory=${REPO_ROOT}
ExecStart=/bin/bash ${SCRIPT_DIR}/run_native_api.sh --foreground
Restart=always
RestartSec=5
StandardOutput=append:${STATE_DIR}/douyin_api.log
StandardError=append:${STATE_DIR}/douyin_api.log

[Install]
WantedBy=default.target
EOF
    systemctl --user daemon-reload
    systemctl --user enable --now muse-douyin-api.service
    loginctl enable-linger "$(id -un)" 2>/dev/null || true
    SERVICE_INSTALLED="systemd-user (${UNIT_PATH})"
  fi
fi

# Luôn cài kèm crontab (@reboot + watchdog 5 phút + lịch chạy pipeline Muse) nếu VM có cron
CRON_INSTALLED="no"
if command -v crontab >/dev/null 2>&1; then
  EXISTING_CRON="$(crontab -l 2>/dev/null || true)"
  CLEAN_CRON="$(printf '%s\n' "${EXISTING_CRON}" | awk '
    /# BEGIN MUSE_DOUYIN_NATIVE/ {skip=1; next}
    /# END MUSE_DOUYIN_NATIVE/ {skip=0; next}
    !skip {print}
  ')"
  NEW_BLOCK="$(cat <<EOF
# BEGIN MUSE_DOUYIN_NATIVE
@reboot /bin/bash ${SCRIPT_DIR}/run_native_api.sh --ensure >> ${STATE_DIR}/cron.log 2>&1
*/5 * * * * /bin/bash ${SCRIPT_DIR}/run_native_api.sh --ensure >> ${STATE_DIR}/cron.log 2>&1
*/10 * * * * cd ${REPO_ROOT} && ${PIPELINE_VENV}/bin/python -m douyin.src.cli run-approved >> ${STATE_DIR}/cron.log 2>&1
0 * * * * cd ${REPO_ROOT} && git pull --ff-only >> ${STATE_DIR}/cron.log 2>&1; ${PIPELINE_VENV}/bin/python -m douyin.src.cli run-cycle --window hourly --alert-cookie >> ${STATE_DIR}/cron.log 2>&1
0 23 * * * cd ${REPO_ROOT} && ${PIPELINE_VENV}/bin/python -m douyin.src.cli report --window daily >> ${STATE_DIR}/cron.log 2>&1
0 22 * * 0 cd ${REPO_ROOT} && ${PIPELINE_VENV}/bin/python -m douyin.src.cli report --window weekly >> ${STATE_DIR}/cron.log 2>&1
# END MUSE_DOUYIN_NATIVE
EOF
)"
  printf '%s\n%s\n' "${CLEAN_CRON}" "${NEW_BLOCK}" | sed '/^[[:space:]]*$/N;/^\n$/D' | crontab -
  CRON_INSTALLED="yes"
fi

echo "    Service manager: ${SERVICE_INSTALLED} | Crontab watchdog & lịch chạy: ${CRON_INSTALLED}"

# 5. Đảm bảo API đang chạy và kiểm chứng healthcheck
echo "==> [5/5] Khởi chạy và kiểm tra kết nối..."
/bin/bash "${SCRIPT_DIR}/run_native_api.sh" --ensure
cd "${REPO_ROOT}"
"${PIPELINE_VENV}/bin/python" -m douyin.src.cli healthcheck
echo "==> HOÀN TẤT! Douyin Native Pipeline đã sẵn sàng tại http://127.0.0.1:8080/docs"
