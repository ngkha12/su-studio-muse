#!/usr/bin/env bash
# Cài đặt siêu nhẹ Pipeline Douyin (TikHub-first — KHÔNG Docker, KHÔNG server nền, tự sống lại sau reboot VM).
# Cách chạy từ thư mục gốc repo:
#   bash douyin/scripts/setup_vm.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOUYIN_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${DOUYIN_DIR}/.." && pwd)"
STATE_DIR="${DOUYIN_DIR}/state"
VENV_DIR="${REPO_ROOT}/.venv"

mkdir -p "${STATE_DIR}"

# 1. Chọn Python 3 và cài dependencies gọn nhẹ
PY_BIN=""
for cand in python3.12 python3.11 python3.10 python3 python; do
  if command -v "${cand}" >/dev/null 2>&1; then
    PY_BIN="$(command -v "${cand}")"
    break
  fi
done
if [ -z "${PY_BIN}" ]; then
  echo "Không tìm thấy Python 3 trên VM." >&2
  exit 1
fi

echo "==> [1/3] Cài douyin/requirements.txt vào ${VENV_DIR} (${PY_BIN})..."
if [ ! -x "${VENV_DIR}/bin/python" ]; then
  "${PY_BIN}" -m venv "${VENV_DIR}"
fi
"${VENV_DIR}/bin/python" -m pip install --upgrade --quiet pip
"${VENV_DIR}/bin/pip" install --quiet -r "${DOUYIN_DIR}/requirements.txt"

# 2. Cài lịch crontab 3 đợt/ngày (08:00 · 13:00 · 17:00 giờ VN + Chủ nhật 21:00 + poll duyệt mỗi 10 phút)
# Tự dọn luôn block cron bản v4 cũ nếu từng cài trước đó.
echo "==> [2/3] Cài lịch cron tự chạy sau restart VM..."
CRON_STATUS="skipped (không có crontab)"
if command -v crontab >/dev/null 2>&1; then
  EXISTING_CRON="$(crontab -l 2>/dev/null || true)"
  CLEAN_CRON="$(printf '%s\n' "${EXISTING_CRON}" | awk '
    /# BEGIN MUSE_DOUYIN_NATIVE/ {skip=1; next}
    /# END MUSE_DOUYIN_NATIVE/ {skip=0; next}
    /# BEGIN MUSE_DOUYIN_TIKHUB/ {skip=1; next}
    /# END MUSE_DOUYIN_TIKHUB/ {skip=0; next}
    !skip {print}
  ')"

  NEW_BLOCK="$(cat <<EOF
# BEGIN MUSE_DOUYIN_TIKHUB
CRON_TZ=Asia/Ho_Chi_Minh
*/10 8-23 * * * cd ${REPO_ROOT} && ${VENV_DIR}/bin/python -m douyin.src.cli run-approved >> ${STATE_DIR}/cron.log 2>&1
0 8 * * * cd ${REPO_ROOT} && git pull --ff-only >> ${STATE_DIR}/cron.log 2>&1; ${VENV_DIR}/bin/python -m douyin.src.cli run-slot morning >> ${STATE_DIR}/cron.log 2>&1
0 13 * * * cd ${REPO_ROOT} && ${VENV_DIR}/bin/python -m douyin.src.cli run-slot noon >> ${STATE_DIR}/cron.log 2>&1
0 17 * * * cd ${REPO_ROOT} && ${VENV_DIR}/bin/python -m douyin.src.cli run-slot afternoon >> ${STATE_DIR}/cron.log 2>&1
0 21 * * 0 cd ${REPO_ROOT} && ${VENV_DIR}/bin/python -m douyin.src.cli run-slot weekly >> ${STATE_DIR}/cron.log 2>&1
# END MUSE_DOUYIN_TIKHUB
EOF
)"
  printf '%s\n%s\n' "${CLEAN_CRON}" "${NEW_BLOCK}" | sed '/^[[:space:]]*$/N;/^\n$/D' | crontab -
  CRON_STATUS="installed (08:00 / 13:00 / 17:00 / Sun 21:00 VN + poll 10m)"
fi
echo "    Crontab: ${CRON_STATUS}"

# 3. Kiểm tra kết nối TikHub, ngân sách ngày và biến môi trường
echo "==> [3/3] Kiểm tra cấu hình (healthcheck)..."
cd "${REPO_ROOT}"
"${VENV_DIR}/bin/python" -m douyin.src.cli healthcheck
echo "==> HOÀN TẤT! Pipeline Douyin (TikHub-first) đã sẵn sàng."
