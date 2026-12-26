#!/usr/bin/env bash
# Cài đặt siêu nhẹ Pipeline Douyin + Phòng Studio Edit (TikHub-first — KHÔNG Docker, KHÔNG server nền).
# Lưu ý: Script này KHÔNG tự ghi cứng lịch crontab — lịch chạy do chủ kênh & scheduler nội bộ của Muse AI quản lý.
# Cách chạy từ thư mục gốc repo:
#   bash douyin/scripts/setup_vm.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOUYIN_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${DOUYIN_DIR}/.." && pwd)"
STATE_DIR="${DOUYIN_DIR}/state"
VENV_DIR="${REPO_ROOT}/.venv"

mkdir -p "${STATE_DIR}"

# 1. Chọn Python 3 và cài dependencies gọn nhẹ (kèm gTTS, edge-tts, rapidocr-onnxruntime, yt-dlp)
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

# 2. Dọn các block cron cũ nếu từng cài (không tự ghi cứng lịch cố định)
echo "==> [2/3] Dọn block cron Douyin cũ (nếu có)..."
if command -v crontab >/dev/null 2>&1; then
  EXISTING_CRON="$(crontab -l 2>/dev/null || true)"
  if printf '%s\n' "${EXISTING_CRON}" | grep -qE "# BEGIN MUSE_DOUYIN_(NATIVE|TIKHUB)"; then
    CLEAN_CRON="$(printf '%s\n' "${EXISTING_CRON}" | awk '
      /# BEGIN MUSE_DOUYIN_NATIVE/ {skip=1; next}
      /# END MUSE_DOUYIN_NATIVE/ {skip=0; next}
      /# BEGIN MUSE_DOUYIN_TIKHUB/ {skip=1; next}
      /# END MUSE_DOUYIN_TIKHUB/ {skip=0; next}
      !skip {print}
    ')"
    printf '%s\n' "${CLEAN_CRON}" | crontab -
    echo "    Đã dọn block cron cũ; lịch chạy hiện do Muse AI tự quản."
  fi
fi

# 3. Kiểm tra kết nối TikHub, Supabase, biến môi trường và Phòng Studio Edit
echo "==> [3/3] Kiểm tra healthcheck & Studio Catalog..."
cd "${REPO_ROOT}"
"${VENV_DIR}/bin/python" -m douyin.src.cli healthcheck
"${VENV_DIR}/bin/python" -m douyin.src.cli studio-catalog | head -n 25
echo "==> HOÀN TẤT! Pipeline Douyin + Phòng Studio Edit đã sẵn sàng."
