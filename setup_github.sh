#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo ">>> [1/4] Kiểm tra đăng nhập GitHub CLI (gh)..."
if ! gh auth status >/dev/null 2>&1; then
  echo "Bạn chưa đăng nhập GitHub trên máy. Đang mở quy trình đăng nhập gh auth login..."
  gh auth login --web
fi

GH_USER=$(gh api user -q .login)
REPO_NAME="${1:-su-studio-muse}"
VISIBILITY="${2:---public}"  # --public giúp GitHub Actions chạy MIỄN PHÍ KHÔNG GIỚI HẠN SỐ PHÚT (key nằm bảo mật trong Secrets)

if [ ! -d .git ]; then
  echo ">>> [2/4] Khởi tạo Git local..."
  git init -b main
fi

git add .gitignore README.md MUSE_AI_GUIDE.md requirements.txt start.sh Su_Studio.command setup_github.sh .github backend frontend assets 2>/dev/null || git add .
if ! git diff --cached --quiet; then
  git commit -m "Su Studio v2: Cloud Pipeline GitHub Actions 0d + Telegram + Muse AI"
fi

echo ">>> [3/4] Tạo repo ${GH_USER}/${REPO_NAME} (${VISIBILITY}) và đẩy code..."
if ! gh repo view "${GH_USER}/${REPO_NAME}" >/dev/null 2>&1; then
  gh repo create "${REPO_NAME}" ${VISIBILITY} --source=. --remote=origin --push
else
  git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/${GH_USER}/${REPO_NAME}.git"
  git push -u origin main
fi

echo ">>> [4/4] Tự động nạp Secrets từ file .env lên GitHub Actions (an toàn tuyệt đối)..."
set -a
[ -f .env ] && source .env
set +a

if [ -n "${GEMINI_API_KEY:-}" ]; then
  gh secret set GEMINI_API_KEY -b "$GEMINI_API_KEY" -R "${GH_USER}/${REPO_NAME}"
  echo "  ✓ Đã nạp GEMINI_API_KEY"
fi
if [ -n "${TELEGRAM_BOT_TOKEN:-}" ]; then
  gh secret set TELEGRAM_BOT_TOKEN -b "$TELEGRAM_BOT_TOKEN" -R "${GH_USER}/${REPO_NAME}"
  echo "  ✓ Đã nạp TELEGRAM_BOT_TOKEN"
fi
if [ -n "${TELEGRAM_CHAT_ID:-}" ]; then
  gh secret set TELEGRAM_CHAT_ID -b "$TELEGRAM_CHAT_ID" -R "${GH_USER}/${REPO_NAME}"
  echo "  ✓ Đã nạp TELEGRAM_CHAT_ID"
fi
if [ -f "storage/auth/threads_state.json" ]; then
  gh secret set THREADS_STATE_JSON < storage/auth/threads_state.json -R "${GH_USER}/${REPO_NAME}"
  echo "  ✓ Đã nạp THREADS_STATE_JSON"
fi

echo ""
echo "========================================================"
echo "HOÀN TẤT ĐẨY SU STUDIO LÊN GITHUB ACTIONS (0đ)!"
echo "Repo URL : https://github.com/${GH_USER}/${REPO_NAME}"
echo "Actions  : https://github.com/${GH_USER}/${REPO_NAME}/actions"
echo "Xem hướng dẫn nối Muse AI trong file: MUSE_AI_GUIDE.md"
echo "========================================================"
