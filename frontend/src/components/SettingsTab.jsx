import { useEffect, useState } from 'react';
import { Bot, CheckCircle2, Cloud, Loader2, LogIn, LogOut, Send } from 'lucide-react';
import { api } from '../api';

export default function SettingsTab({ health, onRefreshHealth, onToast }) {
  const [loggingReddit, setLoggingReddit] = useState(false);
  const handleReddit = async (logout) => {
    setLoggingReddit(true);
    try {
      const result = await api.redditSession(logout);
      await onRefreshHealth();
      onToast(result.message);
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setLoggingReddit(false);
    }
  };
  const [loggingThreads, setLoggingThreads] = useState(false);

  const [tgToken, setTgToken] = useState('');
  const [tgChatId, setTgChatId] = useState(health?.telegram_chat_id || '');
  const [detectingTg, setDetectingTg] = useState(false);
  const [testingTg, setTestingTg] = useState(false);

  useEffect(() => {
    if (health?.telegram_chat_id && !tgChatId) {
      setTgChatId(health.telegram_chat_id);
    }
  }, [health?.telegram_chat_id, tgChatId]);

  const handleThreadsLogin = async () => {
    setLoggingThreads(true);
    onToast('Đang mở cửa sổ trình duyệt để bạn đăng nhập Threads...', 'success');
    try {
      const res = await api.threadsLogin();
      await onRefreshHealth();
      onToast(res.message, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setLoggingThreads(false);
    }
  };

  const handleThreadsLogout = async () => {
    try {
      const res = await api.threadsLogout();
      await onRefreshHealth();
      onToast(res.message, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    }
  };

  const handleDetectChatId = async () => {
    setDetectingTg(true);
    try {
      const res = await api.detectTelegramChat({ bot_token: tgToken, chat_id: tgChatId });
      setTgChatId(res.chat_id);
      await onRefreshHealth();
      onToast(res.message, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setDetectingTg(false);
    }
  };

  const handleSaveAndTestTelegram = async () => {
    setTestingTg(true);
    try {
      if (tgToken.trim() || tgChatId.trim()) {
        await api.saveTelegram({ bot_token: tgToken, chat_id: tgChatId });
      }
      const res = await api.testTelegram({ bot_token: tgToken, chat_id: tgChatId });
      await onRefreshHealth();
      onToast(res.message, res.status === 'ok' ? 'success' : 'error');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setTestingTg(false);
    }
  };

  return (
    <div className="max-w-3xl space-y-5">
      {/* Kiến trúc Muse AI Chief Editor */}
      <section className="rounded-2xl bg-[#121217] border border-white/[0.08] p-5 space-y-2">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="font-display text-base font-bold text-white">
              Su Studio v3 — Máy Render Thuần Túy Cho Muse AI
            </h2>
            <p className="text-xs text-zinc-400 mt-1 leading-relaxed">
              Muse AI đóng vai trò biên tập chính: chọn comment từ pool raw, viết text TTS, chỉ định giọng đọc, biểu cảm, SFX, nhạc nền và khung cảnh Việt Nam qua 1 trường JSON <code className="font-mono text-zinc-200">payload</code> duy nhất.
            </p>
          </div>
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border bg-emerald-500/10 text-emerald-300 border-emerald-500/30 shrink-0">
            <CheckCircle2 className="w-3.5 h-3.5" />
            Sẵn Sàng
          </span>
        </div>
      </section>

      <section className="rounded-2xl bg-[#121217] border border-white/10 p-5 space-y-4">
        <div className="flex justify-between items-center">
          <h2 className="font-display text-base font-bold">Tài khoản Reddit</h2>
          <span className="text-sm text-orange-300">{health?.reddit_logged_in ? 'Đã lưu phiên' : 'Khách'}</span>
        </div>
        <p className="text-xs text-zinc-400 leading-relaxed">
          Đăng nhập trực tiếp trên Reddit trong cửa sổ mới. Su Studio chỉ lưu cookie Reddit trên máy để quét và chụp bài.
        </p>
        <div className="flex flex-wrap gap-3 text-sm">
          <button type="button" onClick={() => handleReddit(false)} disabled={loggingReddit}
            className="px-4 py-2 bg-white/10 rounded-xl flex gap-2 items-center hover:bg-white/15">
            {loggingReddit ? <Loader2 className="size-4 animate-spin"/> : <LogIn className="size-4 text-orange-300"/>}
            {loggingReddit ? 'Đang chờ đăng nhập…' : 'Đăng nhập Reddit'}
          </button>
          {health?.reddit_logged_in && <button type="button" onClick={() => handleReddit(true)}
            disabled={loggingReddit} className="px-3 text-rose-300">Xoá phiên Reddit</button>}
        </div>
      </section>

      {/* Quản lý phiên đăng nhập Meta Threads */}
      <section className="rounded-2xl bg-[#121217] border border-white/[0.08] p-5 space-y-4">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="font-display text-base font-bold text-white">
              Phiên Đăng Nhập Meta Threads (Cào Sâu Comment)
            </h2>
            <p className="text-xs text-zinc-400 mt-1 leading-relaxed">
              Đăng nhập 1 lần để lưu cookie cục bộ tại{' '}
              <code className="font-mono text-zinc-300">storage/auth/threads_state.json</code> giúp cào sâu pool bình luận cấp 1 mà không bị Login Wall.
            </p>
          </div>

          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border shrink-0 ${
              health?.threads_logged_in
                ? 'bg-cyan-400/15 text-cyan-300 border-cyan-400/30'
                : 'bg-zinc-800 text-zinc-400 border-white/10'
            }`}
          >
            {health?.threads_logged_in ? 'Đã Lưu Cookie' : 'Chế Độ Khách'}
          </span>
        </div>

        <div className="flex flex-wrap gap-2.5">
          <button
            type="button"
            onClick={handleThreadsLogin}
            disabled={loggingThreads}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-white/[0.08] hover:bg-white/[0.14] text-white font-semibold text-sm border border-white/[0.1]"
          >
            {loggingThreads ? <Loader2 className="w-4 h-4 animate-spin" /> : <LogIn className="w-4 h-4 text-cyan-300" />}
            Mở Trình Duyệt Đăng Nhập Threads
          </button>

          {health?.threads_logged_in && (
            <button
              type="button"
              onClick={handleThreadsLogout}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 font-semibold text-sm border border-rose-500/30"
            >
              <LogOut className="w-4 h-4" />
              Xoá Phiên Đăng Nhập
            </button>
          )}
        </div>
      </section>

      {/* Kết nối Telegram Bot & GitHub Actions Cloud 0đ cho Muse AI */}
      <section className="rounded-2xl bg-[#121217] border border-white/[0.08] p-5 space-y-4">
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-start gap-3">
            <div className="w-10 h-10 rounded-xl bg-sky-400/15 text-sky-300 flex items-center justify-center shrink-0">
              <Bot className="w-5 h-5" />
            </div>
            <div>
              <h2 className="font-display text-base font-bold text-white">
                Thông Báo Telegram & Chạy Cloud 0đ (GitHub Actions + Muse AI)
              </h2>
              <p className="text-xs text-zinc-400 mt-1 leading-relaxed">
                Nhận video MP4, caption và thông báo khi Muse AI đăng video xong ngay trên Telegram — không cần bật máy 24/24.
              </p>
            </div>
          </div>

          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border shrink-0 ${
              health?.telegram_configured
                ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                : 'bg-zinc-800 text-zinc-400 border-white/10'
            }`}
          >
            {health?.telegram_configured ? 'Telegram Đã Nối' : 'Chưa Cấu Hình'}
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div>
            <label className="block text-xs text-zinc-400 mb-1">
              Telegram Bot Token (lấy từ @BotFather)
            </label>
            <input
              type="password"
              value={tgToken}
              onChange={(e) => setTgToken(e.target.value)}
              placeholder={health?.telegram_configured ? '•••••••• (Đã lưu trong .env)' : '123456789:AAH...'}
              className="w-full px-3.5 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white font-mono"
            />
          </div>

          <div>
            <label className="block text-xs text-zinc-400 mb-1">
              Telegram Chat ID (hoặc bấm /start cho Bot rồi dò tự động)
            </label>
            <input
              type="text"
              value={tgChatId}
              onChange={(e) => setTgChatId(e.target.value)}
              placeholder="Ví dụ: 987654321"
              className="w-full px-3.5 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white font-mono"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={handleDetectChatId}
            disabled={detectingTg}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white/[0.08] hover:bg-white/[0.14] text-cyan-300 font-semibold text-xs border border-cyan-400/25"
          >
            {detectingTg ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Bot className="w-3.5 h-3.5" />}
            Tự Dò Chat ID
          </button>
          <button
            type="button"
            onClick={handleSaveAndTestTelegram}
            disabled={testingTg}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#C4F82A] hover:bg-[#d2ff4d] text-[#09090B] font-semibold text-xs"
          >
            {testingTg ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
            Lưu & Gửi Tin Nhắn Thử
          </button>
        </div>

        <div className="rounded-xl bg-[#09090B] border border-white/[0.07] p-3.5 text-xs text-zinc-300 space-y-1.5">
          <div className="font-semibold text-white inline-flex items-center gap-1.5">
            <Cloud className="w-3.5 h-3.5 text-[#C4F82A]" />
            Đưa lên GitHub Actions 0đ chỉ với 1 lệnh Terminal:
          </div>
          <code className="block font-mono text-[11px] text-[#C4F82A] bg-black/50 px-2.5 py-1.5 rounded-lg">
            cd /Users/nguyennguyenkha/Documents/titkok && ./setup_github.sh su-studio-muse --public
          </code>
          <p className="text-[11px] text-zinc-400">
            Lệnh này tự động đẩy code và nạp Telegram + Threads Secrets lên GitHub Actions (0đ) để Muse AI gọi xuất video và báo Telegram 24/24. Chi tiết cấu hình xem tại{' '}
            <code className="font-mono text-zinc-200">MUSE_AI_GUIDE.md</code>.
          </p>
        </div>
      </section>
    </div>
  );
}
