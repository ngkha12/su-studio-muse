import { useEffect, useRef, useState } from 'react';
import {
  Download,
  ExternalLink,
  FolderOpen,
  Loader2,
  Music,
  Play,
  Scissors,
  Search,
  Sparkles,
  Trash2,
  Upload,
  Video,
} from 'lucide-react';
import { api } from '../api';
import { EMOTION_META } from '../constants';

export default function AssetsTab({ inventory, onRefresh, onToast }) {
  // Trạng thái tải video nền
  const [bgUrl, setBgUrl] = useState('');
  const [bgCat, setBgCat] = useState('subway');
  const [bgStart, setBgStart] = useState('');
  const [bgEnd, setBgEnd] = useState('');
  const [bgTaskId, setBgTaskId] = useState(null);
  const [bgTaskStatus, setBgTaskStatus] = useState(null);

  // Trạng thái tách gói meme tổng hợp
  const [packUrl, setPackUrl] = useState('');
  const [minDur, setMinDur] = useState(1.0);
  const [maxDur, setMaxDur] = useState(4.5);
  const [splitTaskId, setSplitTaskId] = useState(null);
  const [splitTaskStatus, setSplitTaskStatus] = useState(null);

  // Trạng thái tìm kiếm Myinstants
  const [sfxQuery, setSfxQuery] = useState('vine boom');
  const [sfxResults, setSfxResults] = useState([]);
  const [searchingSfx, setSearchingSfx] = useState(false);
  const [loadingStarterSfx, setLoadingStarterSfx] = useState(false);
  const [importTargetType, setImportTargetType] = useState('sfx_meme');
  const [importEmotion, setImportEmotion] = useState('shock');

  // Trạng thái tìm & tải nhanh video meme ngắn từ YouTube
  const [ytMemeQuery, setYtMemeQuery] = useState('');
  const [ytMemeEmotion, setYtMemeEmotion] = useState('angry');
  const [loadingYtMeme, setLoadingYtMeme] = useState(false);

  // Trạng thái tải nhạc nền huyền thoại BGM
  const [bgmQuery, setBgmQuery] = useState('');
  const [loadingBgm, setLoadingBgm] = useState(false);

  // Duyệt meme theo cảm xúc
  const [activeEmotionTab, setActiveEmotionTab] = useState('shock');
  const previewAudioRef = useRef(null);

  // Poll tiến độ task tải nền hoặc tách gói meme
  useEffect(() => {
    const activeId = bgTaskId || splitTaskId;
    if (!activeId) return undefined;
    const timer = setInterval(async () => {
      try {
        const st = await api.taskStatus(activeId);
        if (activeId === bgTaskId) setBgTaskStatus(st);
        if (activeId === splitTaskId) setSplitTaskStatus(st);
        if (st.status === 'done' || st.status === 'failed') {
          if (activeId === bgTaskId) setBgTaskId(null);
          if (activeId === splitTaskId) setSplitTaskId(null);
          onRefresh();
          onToast(st.message, st.status === 'done' ? 'success' : 'error');
        }
      } catch {
        // Bỏ qua lỗi poll tạm thời
      }
    }, 1500);
    return () => clearInterval(timer);
  }, [bgTaskId, splitTaskId, onRefresh, onToast]);

  const handleDownloadBg = async (e) => {
    e.preventDefault();
    if (!bgUrl.trim()) return;
    try {
      const res = await api.downloadBackground({
        url: bgUrl.trim(),
        category: bgCat,
        start_time: bgStart.trim() || null,
        end_time: bgEnd.trim() || null,
      });
      setBgTaskId(res.task_id);
      setBgTaskStatus({ status: 'running', message: 'Đang tải video nền bằng yt-dlp...' });
      setBgUrl('');
    } catch (err) {
      onToast(err.message, 'error');
    }
  };

  const handleUploadBg = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      await api.uploadBackground(bgCat, file);
      onRefresh();
      onToast(`Đã thêm video nền vào mục ${bgCat}!`, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    }
  };

  const handleSplitUrl = async (e) => {
    e.preventDefault();
    if (!packUrl.trim()) return;
    try {
      const res = await api.splitMemePackUrl({
        url: packUrl.trim(),
        min_dur: Number(minDur),
        max_dur: Number(maxDur),
        scene_threshold: 0.32,
      });
      setSplitTaskId(res.task_id);
      setSplitTaskStatus({ status: 'running', message: 'Đang tải và tách cảnh video meme...' });
      setPackUrl('');
    } catch (err) {
      onToast(err.message, 'error');
    }
  };

  const handleSplitFile = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const res = await api.splitMemePackUpload(file, minDur, maxDur, 0.32);
      setSplitTaskId(res.task_id);
      setSplitTaskStatus({ status: 'running', message: 'Đang dùng FFmpeg tách gói meme...' });
    } catch (err) {
      onToast(err.message, 'error');
    }
  };

  const handleAssignClip = async (filename, emotion) => {
    try {
      await api.assignUntaggedMeme(filename, emotion);
      onRefresh();
      onToast(`Đã xếp ${filename} vào nhóm ${EMOTION_META[emotion].label}!`, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    }
  };

  const handleSearchMyinstants = async (e) => {
    e?.preventDefault();
    if (!sfxQuery.trim()) return;
    setSearchingSfx(true);
    try {
      const res = await api.searchMyinstants(sfxQuery.trim());
      setSfxResults(res.results || []);
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setSearchingSfx(false);
    }
  };

  const handleImportMyinstants = async (item) => {
    try {
      await api.importMyinstants({
        mp3_url: item.mp3_url,
        title: item.title,
        target_type: importTargetType,
        emotion: importTargetType === 'meme_emotion' ? importEmotion : null,
      });
      onRefresh();
      onToast(`Đã lưu "${item.title}" vào kho Su Studio!`, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    }
  };

  const handleDownloadStarterSfx = async () => {
    setLoadingStarterSfx(true);
    try {
      const res = await api.downloadStarterSfxPack();
      const okCount = (res.results || []).filter((r) => r.status === 'downloaded' || r.status === 'existed').length;
      onRefresh();
      onToast(`Đã nạp sẵn ${okCount} âm thanh Meme viral (quack, boom, omg...) vào kho!`, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setLoadingStarterSfx(false);
    }
  };

  const handleDownloadYtShortMeme = async (e) => {
    e.preventDefault();
    if (!ytMemeQuery.trim()) return;
    setLoadingYtMeme(true);
    try {
      const res = await api.downloadYoutubeShortMeme({
        query: ytMemeQuery.trim(),
        emotion: ytMemeEmotion,
        max_clip_dur: 3.8,
      });
      setActiveEmotionTab(ytMemeEmotion);
      setYtMemeQuery('');
      onRefresh();
      onToast(`Đã tải video meme "${res.name}" vào nhóm ${EMOTION_META[ytMemeEmotion].label}!`, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setLoadingYtMeme(false);
    }
  };

  const handleUploadMemeToEmotion = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      await api.uploadMeme(activeEmotionTab, file);
      onRefresh();
      onToast(`Đã tải meme lên nhóm ${EMOTION_META[activeEmotionTab].label}!`, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    }
  };

  const handleDeleteAsset = async (relPath) => {
    try {
      await api.deleteAsset(relPath);
      onRefresh();
      onToast('Đã xoá file khỏi kho.', 'success');
    } catch (err) {
      onToast(err.message, 'error');
    }
  };

  const handleDownloadYoutubeBgm = async (e) => {
    e.preventDefault();
    if (!bgmQuery.trim()) return;
    setLoadingBgm(true);
    try {
      const res = await api.downloadYoutubeBgm({ query: bgmQuery.trim() });
      setBgmQuery('');
      onRefresh();
      onToast(`Đã thêm nhạc nền "${res.name}" vào kho BGM!`, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setLoadingBgm(false);
    }
  };

  const handleUploadBgm = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const res = await api.uploadBgm(file);
      onRefresh();
      onToast(`Đã tải nhạc nền "${res.name}" lên kho!`, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    }
  };

  const totalBgCount = Object.values(inventory?.backgrounds || {}).reduce((acc, arr) => acc + arr.length, 0);
  const totalMemeCount = Object.values(inventory?.memes || {}).reduce((acc, arr) => acc + arr.length, 0);
  const totalSfxCount = (inventory?.sfx_transitions?.length || 0) + (inventory?.sfx_memes?.length || 0);
  const totalBgmCount = inventory?.bgm_tracks?.length || 0;

  return (
    <div className="space-y-6">
      <audio ref={previewAudioRef} className="hidden" />

      {/* Thống kê tổng quan kho */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-2xl bg-[#121217] border border-white/[0.08] p-4 flex items-center gap-3.5">
          <div className="w-10 h-10 rounded-xl bg-cyan-400/15 text-cyan-300 flex items-center justify-center">
            <Video className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs text-zinc-400">Video Nền Gameplay</div>
            <div className="font-mono text-xl font-bold text-white">{totalBgCount} video</div>
          </div>
        </div>
        <div className="rounded-2xl bg-[#121217] border border-white/[0.08] p-4 flex items-center gap-3.5">
          <div className="w-10 h-10 rounded-xl bg-[#C4F82A]/15 text-[#C4F82A] flex items-center justify-center">
            <Sparkles className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs text-zinc-400">Kho Meme (10 Biểu Cảm)</div>
            <div className="font-mono text-xl font-bold text-white">{totalMemeCount} meme</div>
          </div>
        </div>
        <div className="rounded-2xl bg-[#121217] border border-white/[0.08] p-4 flex items-center gap-3.5">
          <div className="w-10 h-10 rounded-xl bg-amber-400/15 text-amber-300 flex items-center justify-center">
            <Music className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs text-zinc-400">Hiệu Ứng Âm Thanh (SFX)</div>
            <div className="font-mono text-xl font-bold text-white">{totalSfxCount} âm thanh</div>
          </div>
        </div>
        <div className="rounded-2xl bg-[#121217] border border-white/[0.08] p-4 flex items-center gap-3.5">
          <div className="w-10 h-10 rounded-xl bg-violet-400/15 text-violet-300 flex items-center justify-center">
            <Music className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs text-zinc-400">Nhạc Nền Huyền Thoại</div>
            <div className="font-mono text-xl font-bold text-white">{totalBgmCount} bản nhạc</div>
          </div>
        </div>
      </div>

      {/* CÔNG CỤ 1: TẢI & QUẢN LÝ VIDEO NỀN */}
      <section className="rounded-2xl bg-[#121217] border border-white/[0.08] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display text-lg font-bold text-white">
              1. Kho Video Nền (Subway Surfers, Minecraft Parkour, Slime, Dọn Thảm)
            </h2>
            <p className="text-xs text-zinc-400 mt-0.5">
              Dán link YouTube/TikTok không bản quyền hoặc tải file MP4 từ máy. Tool sẽ tự phóng to & tua nhanh khi xuất video.
            </p>
          </div>
          <label className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] text-xs font-semibold text-white border border-white/[0.1] cursor-pointer">
            <Upload className="w-3.5 h-3.5 text-[#C4F82A]" />
            Tải MP4 Từ Máy
            <input type="file" accept="video/*" className="hidden" onChange={handleUploadBg} />
          </label>
        </div>

        {/* Nút tìm nhanh trên YouTube theo từ khóa chuẩn */}
        <div className="flex flex-wrap gap-2">
          {Object.entries(inventory?.background_search_queries || {}).map(([cat, query]) => (
            <a
              key={cat}
              href={`https://www.youtube.com/results?search_query=${encodeURIComponent(query)}`}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-[#09090B] hover:bg-white/[0.08] border border-white/[0.08] text-xs text-zinc-300"
            >
              <ExternalLink className="w-3 h-3 text-cyan-300" />
              Tìm {inventory?.background_categories?.[cat] || cat} trên YouTube
            </a>
          ))}
        </div>

        <form onSubmit={handleDownloadBg} className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
          <input
            type="url"
            value={bgUrl}
            onChange={(e) => setBgUrl(e.target.value)}
            placeholder="Dán link YouTube / TikTok video nền..."
            className="md:col-span-5 px-3.5 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white"
          />
          <select
            value={bgCat}
            onChange={(e) => setBgCat(e.target.value)}
            className="md:col-span-2 px-3 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white"
          >
            {Object.entries(inventory?.background_categories || {}).map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </select>
          <input
            type="text"
            value={bgStart}
            onChange={(e) => setBgStart(e.target.value)}
            placeholder="Từ (vd 00:20)"
            className="md:col-span-2 px-3 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white font-mono"
          />
          <input
            type="text"
            value={bgEnd}
            onChange={(e) => setBgEnd(e.target.value)}
            placeholder="Đến (vd 05:20)"
            className="md:col-span-1 px-3 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white font-mono"
          />
          <button
            type="submit"
            disabled={Boolean(bgTaskId)}
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-[#C4F82A] hover:bg-[#d2ff4d] disabled:opacity-60 text-[#09090B] font-semibold text-sm"
          >
            {bgTaskId ? <Loader2 className="w-4 h-4 animate-spin" /> : <Download className="w-4 h-4" />}
            Tải Về Kho
          </button>
        </form>

        {bgTaskStatus && (
          <div className="text-xs font-mono text-cyan-300 bg-cyan-950/30 border border-cyan-500/20 rounded-lg px-3 py-2">
            {bgTaskStatus.message}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 pt-2">
          {Object.entries(inventory?.backgrounds || {}).map(([cat, items]) => (
            <div key={cat} className="rounded-xl bg-[#09090B] border border-white/[0.07] p-3 space-y-2">
              <div className="text-xs font-semibold text-zinc-200 flex justify-between">
                <span>{inventory?.background_categories?.[cat] || cat}</span>
                <span className="font-mono text-zinc-500">{items.length}</span>
              </div>
              <div className="space-y-1.5 max-h-40 overflow-y-auto">
                {items.map((bg) => (
                  <div
                    key={bg.rel_path}
                    className="flex items-center justify-between gap-2 text-xs bg-white/[0.03] rounded-lg px-2.5 py-1.5"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-zinc-200">{bg.name}</div>
                      <div className="font-mono text-[10px] text-zinc-500">
                        {bg.duration}s · {bg.size_mb}MB
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleDeleteAsset(bg.rel_path)}
                      className="text-zinc-500 hover:text-rose-400 p-1"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
                {!items.length && <div className="text-[11px] text-zinc-600">Chưa có video</div>}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* CÔNG CỤ 2: TỰ TÁCH GÓI MEME TỔNG HỢP & PHÂN LOẠI 8 CẢM XÚC */}
      <section className="rounded-2xl bg-[#121217] border border-white/[0.08] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display text-lg font-bold text-white">
              2. Tự Động Tách Gói Meme Tổng Hợp & Phân Loại 10 Biểu Cảm
            </h2>
            <p className="text-xs text-zinc-400 mt-0.5">
              Dán link video tổng hợp meme Việt Nam (YouTube/TikTok) hoặc up file MP4, FFmpeg sẽ tự cắt cảnh thành hàng chục clip ngắn để bạn phân loại 1 click.
            </p>
          </div>
          <label className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] text-xs font-semibold text-white border border-white/[0.1] cursor-pointer">
            <Scissors className="w-3.5 h-3.5 text-cyan-300" />
            Tách Từ File MP4 Máy
            <input type="file" accept="video/*" className="hidden" onChange={handleSplitFile} />
          </label>
        </div>

        <form onSubmit={handleSplitUrl} className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
          <input
            type="url"
            value={packUrl}
            onChange={(e) => setPackUrl(e.target.value)}
            placeholder="Dán link video tổng hợp meme (vd: Tổng hợp meme chèn video không bản quyền)..."
            className="md:col-span-6 px-3.5 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white"
          />
          <div className="md:col-span-2 flex items-center gap-1.5 bg-[#09090B] border border-white/[0.1] rounded-xl px-3">
            <span className="text-[11px] text-zinc-500">Min(s)</span>
            <input
              type="number"
              step="0.2"
              value={minDur}
              onChange={(e) => setMinDur(e.target.value)}
              className="w-full bg-transparent text-sm text-white font-mono focus:outline-none"
            />
          </div>
          <div className="md:col-span-2 flex items-center gap-1.5 bg-[#09090B] border border-white/[0.1] rounded-xl px-3">
            <span className="text-[11px] text-zinc-500">Max(s)</span>
            <input
              type="number"
              step="0.5"
              value={maxDur}
              onChange={(e) => setMaxDur(e.target.value)}
              className="w-full bg-transparent text-sm text-white font-mono focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={Boolean(splitTaskId)}
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-cyan-400 hover:bg-cyan-300 disabled:opacity-60 text-[#09090B] font-semibold text-sm"
          >
            {splitTaskId ? <Loader2 className="w-4 h-4 animate-spin" /> : <Scissors className="w-4 h-4" />}
            Tách Tự Động
          </button>
        </form>

        {splitTaskStatus && (
          <div className="text-xs font-mono text-[#C4F82A] bg-[#C4F82A]/10 border border-[#C4F82A]/25 rounded-lg px-3 py-2">
            {splitTaskStatus.message}
          </div>
        )}

        {/* Tìm & tải nhanh 1 video meme viral ngắn từ YouTube */}
        <form
          onSubmit={handleDownloadYtShortMeme}
          className="grid grid-cols-1 md:grid-cols-12 gap-2.5 pt-2 border-t border-white/[0.06]"
        >
          <input
            type="text"
            value={ytMemeQuery}
            onChange={(e) => setYtMemeQuery(e.target.value)}
            placeholder="Tìm & tải nhanh 1 video meme viral (vd: cầm dép đánh meme, cat laugh, huh cat...)"
            className="md:col-span-7 px-3.5 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white"
          />
          <select
            value={ytMemeEmotion}
            onChange={(e) => setYtMemeEmotion(e.target.value)}
            className="md:col-span-3 px-3 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-xs text-zinc-200"
          >
            {Object.entries(EMOTION_META).map(([id, meta]) => (
              <option key={id} value={id}>
                Xếp vào: {meta.label}
              </option>
            ))}
          </select>
          <button
            type="submit"
            disabled={loadingYtMeme}
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-[#C4F82A] hover:bg-[#d2ff4d] disabled:opacity-60 text-[#09090B] font-semibold text-sm"
          >
            {loadingYtMeme ? <Loader2 className="w-4 h-4 animate-spin" /> : <Download className="w-4 h-4" />}
            Tải Meme
          </button>
        </form>

        {/* Clip chờ phân loại */}
        {inventory?.untagged_memes?.length > 0 && (
          <div className="space-y-2.5 pt-2">
            <div className="text-xs font-semibold text-amber-300">
              Clip Meme Đang Chờ Gắn Nhãn ({inventory.untagged_memes.length} clip):
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {inventory.untagged_memes.map((clip) => (
                <div
                  key={clip.name}
                  className="rounded-xl bg-[#09090B] border border-white/[0.08] p-3 space-y-2.5"
                >
                  <video src={clip.url} controls className="w-full aspect-video rounded-lg bg-black" />
                  <div className="flex items-center justify-between text-[11px] text-zinc-400">
                    <span className="truncate">{clip.name}</span>
                    <button
                      type="button"
                      onClick={() => handleDeleteAsset(clip.rel_path)}
                      className="text-zinc-500 hover:text-rose-400"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {Object.entries(EMOTION_META).map(([emoId, meta]) => (
                      <button
                        key={emoId}
                        type="button"
                        onClick={() => handleAssignClip(clip.name, emoId)}
                        className={`text-[10px] px-2 py-0.5 rounded-md border ${meta.badgeClass} hover:opacity-85`}
                      >
                        {meta.label.split('/')[0].trim()}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Kho 8 thư mục cảm xúc */}
        <div className="pt-2 border-t border-white/[0.06] space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(EMOTION_META).map(([emoId, meta]) => {
                const count = inventory?.memes?.[emoId]?.length || 0;
                const active = activeEmotionTab === emoId;
                return (
                  <button
                    key={emoId}
                    type="button"
                    onClick={() => setActiveEmotionTab(emoId)}
                    className={`px-3 py-1.5 rounded-xl text-xs font-medium border transition-colors ${
                      active
                        ? 'bg-[#C4F82A] text-[#09090B] border-[#C4F82A] font-semibold'
                        : 'bg-[#09090B] text-zinc-300 border-white/[0.08] hover:border-white/20'
                    }`}
                  >
                    {meta.label} ({count})
                  </button>
                );
              })}
            </div>

            <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] text-xs font-medium text-white border border-white/[0.1] cursor-pointer">
              <Upload className="w-3.5 h-3.5 text-[#C4F82A]" />
              Thêm Meme Vào Nhóm Này
              <input
                type="file"
                accept="video/*,image/*,audio/*"
                className="hidden"
                onChange={handleUploadMemeToEmotion}
              />
            </label>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
            {(inventory?.memes?.[activeEmotionTab] || []).map((m) => (
              <div
                key={m.rel_path}
                className="rounded-xl bg-[#09090B] border border-white/[0.08] p-2.5 space-y-2"
              >
                {m.kind === 'video' ? (
                  <video src={m.url} controls className="w-full aspect-video rounded-lg bg-black" />
                ) : m.kind === 'image' ? (
                  <img src={m.url} alt={m.name} className="w-full aspect-video object-contain rounded-lg bg-black/50" />
                ) : (
                  <audio src={m.url} controls className="w-full" />
                )}
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="truncate text-zinc-300">{m.name}</span>
                  <button
                    type="button"
                    onClick={() => handleDeleteAsset(m.rel_path)}
                    className="text-zinc-500 hover:text-rose-400 shrink-0"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* CÔNG CỤ 3: TÌM & TẢI SFX MEME TỪ MYINSTANTS */}
      <section className="rounded-2xl bg-[#121217] border border-white/[0.08] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display text-lg font-bold text-white">
              3. Kho SFX Chuyển Cảnh & Săn Tiếng Meme Từ Myinstants
            </h2>
            <p className="text-xs text-zinc-400 mt-0.5">
              Nghe thử trực tiếp và tải về kho chỉ với 1 bấm chuột.
            </p>
          </div>

          <button
            type="button"
            onClick={handleDownloadStarterSfx}
            disabled={loadingStarterSfx}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#C4F82A] hover:bg-[#d2ff4d] disabled:opacity-60 text-[#09090B] font-semibold text-xs"
          >
            {loadingStarterSfx ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Sparkles className="w-3.5 h-3.5" />
            )}
            Tải Gói 20+ SFX Huyền Thoại (Quack, Boom, OMG...)
          </button>
        </div>

        <form onSubmit={handleSearchMyinstants} className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
          <div className="md:col-span-5 relative">
            <Search className="w-4 h-4 text-zinc-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={sfxQuery}
              onChange={(e) => setSfxQuery(e.target.value)}
              placeholder="Tìm trên Myinstants (vd: vine boom, quạ kêu, bruh, huh)..."
              className="w-full pl-9 pr-3 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white"
            />
          </div>
          <select
            value={importTargetType}
            onChange={(e) => setImportTargetType(e.target.value)}
            className="md:col-span-3 px-3 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-xs text-zinc-200"
          >
            <option value="sfx_meme">Lưu vào SFX Meme</option>
            <option value="sfx_transition">Lưu vào SFX Chuyển Cảnh</option>
            <option value="meme_emotion">Lưu vào Thư Mục Cảm Xúc</option>
          </select>
          {importTargetType === 'meme_emotion' && (
            <select
              value={importEmotion}
              onChange={(e) => setImportEmotion(e.target.value)}
              className="md:col-span-2 px-3 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-xs text-zinc-200"
            >
              {Object.entries(EMOTION_META).map(([id, meta]) => (
                <option key={id} value={id}>
                  {meta.label}
                </option>
              ))}
            </select>
          )}
          <button
            type="submit"
            disabled={searchingSfx}
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-white/[0.08] hover:bg-white/[0.14] text-white font-semibold text-sm border border-white/[0.1]"
          >
            {searchingSfx ? <Loader2 className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />}
            Tìm Ngay
          </button>
        </form>

        {sfxResults.length > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {sfxResults.map((item) => (
              <div
                key={item.mp3_url}
                className="flex items-center justify-between gap-2 rounded-xl bg-[#09090B] border border-white/[0.08] px-3 py-2"
              >
                <button
                  type="button"
                  onClick={() => {
                    if (previewAudioRef.current) {
                      previewAudioRef.current.src = item.mp3_url;
                      previewAudioRef.current.play();
                    }
                  }}
                  className="inline-flex items-center gap-2 min-w-0 text-left text-xs text-zinc-200 hover:text-[#C4F82A]"
                >
                  <Play className="w-3.5 h-3.5 shrink-0 text-[#C4F82A]" />
                  <span className="truncate">{item.title}</span>
                </button>
                <button
                  type="button"
                  onClick={() => handleImportMyinstants(item)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white/[0.06] hover:bg-[#C4F82A] hover:text-[#09090B] text-[11px] font-semibold text-zinc-200 shrink-0 transition-colors"
                >
                  <Download className="w-3 h-3" />
                  Lưu
                </button>
              </div>
            ))}
          </div>
        )}

        {/* SFX hiện có trong kho */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-white/[0.06]">
          <div className="rounded-xl bg-[#09090B] border border-white/[0.07] p-3 space-y-2">
            <div className="flex items-center justify-between text-xs font-semibold text-zinc-200">
              <span className="inline-flex items-center gap-1.5">
                <FolderOpen className="w-3.5 h-3.5 text-cyan-300" />
                SFX Chuyển Cảnh ({inventory?.sfx_transitions?.length || 0})
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(inventory?.sfx_transitions || []).map((s) => (
                <button
                  key={s.rel_path}
                  type="button"
                  onClick={() => {
                    if (previewAudioRef.current) {
                      previewAudioRef.current.src = s.url;
                      previewAudioRef.current.play();
                    }
                  }}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white/[0.05] hover:bg-white/[0.1] text-xs text-zinc-200"
                >
                  <Play className="w-3 h-3 text-cyan-300" />
                  {s.stem}
                </button>
              ))}
            </div>
          </div>

          <div className="rounded-xl bg-[#09090B] border border-white/[0.07] p-3 space-y-2">
            <div className="flex items-center justify-between text-xs font-semibold text-zinc-200">
              <span className="inline-flex items-center gap-1.5">
                <FolderOpen className="w-3.5 h-3.5 text-amber-300" />
                SFX Meme ({inventory?.sfx_memes?.length || 0})
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5 max-h-32 overflow-y-auto">
              {(inventory?.sfx_memes || []).map((s) => (
                <button
                  key={s.rel_path}
                  type="button"
                  onClick={() => {
                    if (previewAudioRef.current) {
                      previewAudioRef.current.src = s.url;
                      previewAudioRef.current.play();
                    }
                  }}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white/[0.05] hover:bg-white/[0.1] text-xs text-zinc-200"
                >
                  <Play className="w-3 h-3 text-amber-300" />
                  {s.stem}
                </button>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* CÔNG CỤ 4: KHO NHẠC NỀN HUYỀN THOẠI (BGM) */}
      <section className="rounded-2xl bg-[#121217] border border-white/[0.08] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display text-lg font-bold text-white">
              4. Kho Nhạc Nền Huyền Thoại (BGM Âm Lượng Nhỏ)
            </h2>
            <p className="text-xs text-zinc-400 mt-0.5">
              Nhạc nền kể chuyện bất hủ (Monkeys Spinning Monkeys, Sneaky Snitch, Investigations...) trộn nhỏ dưới giọng đọc.
            </p>
          </div>
          <label className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] text-xs font-semibold text-white border border-white/[0.1] cursor-pointer">
            <Upload className="w-3.5 h-3.5 text-[#C4F82A]" />
            Tải Nhạc MP3 Từ Máy
            <input type="file" accept="audio/*" className="hidden" onChange={handleUploadBgm} />
          </label>
        </div>

        <form onSubmit={handleDownloadYoutubeBgm} className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
          <input
            type="text"
            value={bgmQuery}
            onChange={(e) => setBgmQuery(e.target.value)}
            placeholder="Tìm tên nhạc nền hoặc dán link YouTube (vd: Kevin MacLeod Fluffing a Duck)..."
            className="md:col-span-10 px-3.5 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white"
          />
          <button
            type="submit"
            disabled={loadingBgm}
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-[#C4F82A] hover:bg-[#d2ff4d] disabled:opacity-60 text-[#09090B] font-semibold text-sm"
          >
            {loadingBgm ? <Loader2 className="w-4 h-4 animate-spin" /> : <Download className="w-4 h-4" />}
            Tải BGM
          </button>
        </form>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {(inventory?.bgm_tracks || []).map((b) => (
            <div
              key={b.rel_path}
              className="flex items-center justify-between gap-2 rounded-xl bg-[#09090B] border border-white/[0.08] px-3 py-2"
            >
              <button
                type="button"
                onClick={() => {
                  if (previewAudioRef.current) {
                    previewAudioRef.current.src = b.url;
                    previewAudioRef.current.volume = 0.35;
                    previewAudioRef.current.play();
                  }
                }}
                className="inline-flex items-center gap-2 min-w-0 text-left text-xs text-zinc-200 hover:text-[#C4F82A]"
              >
                <Play className="w-3.5 h-3.5 shrink-0 text-[#C4F82A]" />
                <span className="truncate">{b.stem}</span>
                <span className="text-[10px] font-mono text-zinc-500 shrink-0">{b.duration}s</span>
              </button>
              <button
                type="button"
                onClick={() => handleDeleteAsset(b.rel_path)}
                className="text-zinc-500 hover:text-rose-400 shrink-0 p-1"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
