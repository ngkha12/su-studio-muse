import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  Check,
  Download,
  Eye,
  EyeOff,
  Film,
  Heart,
  Image as ImageIcon,
  Link2,
  Loader2,
  MessageCircle,
  Music,
  Play,
  Plus,
  RefreshCw,
  Send,
  Share2,
  Shuffle,
  Sparkles,
  Trash2,
  Volume2,
  VolumeX,
  Wand2,
} from 'lucide-react';
import { api } from '../api';
import { BG_CATEGORIES, BG_FIT_MODES, EMOTION_META, ROLE_LABELS, VOICE_MODES } from '../constants';

export default function StudioTab({ voices, inventory, outputs, onRefreshOutputs, onToast }) {
  const [urlInput, setUrlInput] = useState('');
  const [maxComments, setMaxComments] = useState(6);
  const [voiceMode, setVoiceMode] = useState('mix_rule');
  const [scraping, setScraping] = useState(false);
  const [analysisNote, setAnalysisNote] = useState('');

  const [project, setProject] = useState(null);
  const [selectedCardId, setSelectedCardId] = useState(null);
  const [previewAttachmentUrl, setPreviewAttachmentUrl] = useState(null);
  const [showSafeZone, setShowSafeZone] = useState(true);
  const [previewMode, setPreviewMode] = useState('card'); // 'card' | 'video'

  const [rendering, setRendering] = useState(false);
  const [sendingTelegram, setSendingTelegram] = useState(false);
  const [renderProgress, setRenderProgress] = useState({ progress: 0, message: '' });
  const [redrawingId, setRedrawingId] = useState(null);
  const [replacingId, setReplacingId] = useState(null);
  const [fetchingMoreComments, setFetchingMoreComments] = useState(false);
  const [uploadingAttCardId, setUploadingAttCardId] = useState(null);
  const [previewingAudioId, setPreviewingAudioId] = useState(null);
  const audioRef = useRef(null);

  // Gom toàn bộ meme trong kho thành danh sách phẳng để chọn nhanh
  const allMemes = useMemo(() => {
    if (!inventory?.memes) return [];
    const list = [];
    Object.entries(inventory.memes).forEach(([emo, items]) => {
      items.forEach((it) => list.push({ ...it, emotion: emo }));
    });
    return list;
  }, [inventory]);

  // Gom toàn bộ video nền để người dùng có thể chọn cụ thể nếu muốn
  const allBackgrounds = useMemo(() => {
    if (!inventory?.backgrounds) return [];
    const list = [];
    Object.entries(inventory.backgrounds).forEach(([cat, items]) => {
      items.forEach((it) => list.push({ ...it, category: cat }));
    });
    return list;
  }, [inventory]);

  // Video nền hiển thị đúng theo nhóm/file người dùng đang chọn trên màn hình xem trước
  const previewBackground = useMemo(() => {
    if (!allBackgrounds.length) return null;
    const cfgFile = project?.render_config?.bg_file;
    if (cfgFile) {
      const exact = allBackgrounds.find((b) => b.rel_path === cfgFile);
      if (exact) return exact;
    }
    const cfgCat = project?.render_config?.bg_category;
    if (cfgCat && cfgCat !== 'random') {
      const catMatch = allBackgrounds.find((b) => b.category === cfgCat);
      if (catMatch) return catMatch;
    }
    return allBackgrounds[0];
  }, [allBackgrounds, project?.render_config?.bg_file, project?.render_config?.bg_category]);

  const bgmTracks = useMemo(() => inventory?.bgm_tracks || [], [inventory]);

  const selectedCard = useMemo(() => {
    if (!project?.cards?.length) return null;
    return project.cards.find((c) => c.card_id === selectedCardId) || project.cards[0];
  }, [project, selectedCardId]);

  useEffect(() => {
    if (!rendering || !project?.job_id) return undefined;
    const timer = setInterval(async () => {
      try {
        const status = await api.renderStatus(project.job_id);
        setRenderProgress({ progress: status.progress || 0, message: status.message || '' });
        if (status.status === 'done') {
          setRendering(false);
          setProject((prev) =>
            prev ? { ...prev, output_video_url: status.video_url } : prev
          );
          setPreviewMode('video');
          onRefreshOutputs?.();
          onToast('Xuất video MP4 9:16 thành công!', 'success');
        } else if (status.status === 'failed') {
          setRendering(false);
          onToast(status.message || 'Lỗi khi render video.', 'error');
        }
      } catch {
        // Bỏ qua nhịp lỗi mạng tạm thời
      }
    }, 1200);
    return () => clearInterval(timer);
  }, [rendering, project?.job_id, onRefreshOutputs, onToast]);

  const handleScrape = async () => {
    if (!urlInput.trim()) {
      onToast('Vui lòng dán link bài viết Meta Threads trước khi quét.', 'error');
      return;
    }
    setScraping(true);
    setPreviewMode('card');
    setPreviewAttachmentUrl(null);
    try {
      const res = await api.scrapeThreads(urlInput.trim(), maxComments, voiceMode);
      setProject(res.project);
      setSelectedCardId(res.project?.cards?.[0]?.card_id || null);
      setAnalysisNote(res.analysis_note || '');
      onToast('Đã quét bài viết Dark Mode & phân tích cảm xúc Gemini!', 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setScraping(false);
    }
  };

  const handleLoadDemo = async () => {
    setScraping(true);
    setPreviewMode('card');
    setPreviewAttachmentUrl(null);
    try {
      const res = await api.createDemoProject(voiceMode);
      setProject(res.project);
      setSelectedCardId(res.project?.cards?.[0]?.card_id || null);
      setAnalysisNote(res.analysis_note || '');
      onToast('Đã nạp nhanh kịch bản mẫu Threads Dark Mode!', 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setScraping(false);
    }
  };

  const updateConfig = (patch) => {
    setProject((prev) =>
      prev ? { ...prev, render_config: { ...prev.render_config, ...patch } } : prev
    );
  };

  const updateCard = (cardId, updater) => {
    setProject((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        cards: prev.cards.map((c) => (c.card_id === cardId ? updater(c) : c)),
      };
    });
  };

  const moveCommentCard = (idx, direction) => {
    setProject((prev) => {
      if (!prev) return prev;
      const targetIdx = idx + direction;
      if (targetIdx < 0 || targetIdx >= prev.cards.length) return prev;
      if (prev.cards[idx].role !== 'comment' || prev.cards[targetIdx].role !== 'comment') {
        return prev;
      }
      const nextCards = [...prev.cards];
      [nextCards[idx], nextCards[targetIdx]] = [nextCards[targetIdx], nextCards[idx]];
      return { ...prev, cards: nextCards };
    });
  };

  const handleRemixVoices = async () => {
    if (!project) return;
    try {
      await api.saveProject(project);
      const res = await api.remixVoices(project.job_id, project.render_config.voice_mode);
      setProject(res.project);
      onToast('Đã đảo lại bộ giọng đọc theo đúng quy luật!', 'success');
    } catch (err) {
      onToast(err.message, 'error');
    }
  };

  const handleReanalyze = async () => {
    if (!project) return;
    setScraping(true);
    try {
      await api.saveProject(project);
      const res = await api.reanalyzeProject(project.job_id);
      setProject(res.project);
      setAnalysisNote(res.analysis_note || '');
      onToast('Gemini đã phân tích lại cảm xúc và chọn meme mới!', 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setScraping(false);
    }
  };

  const handleRedrawCard = async (card) => {
    if (!project) return;
    setRedrawingId(card.card_id);
    try {
      const res = await api.redrawCard(
        project.job_id,
        card.card_id,
        card.raw_text,
        card.username,
        card.likes_str
      );
      setProject(res.project);
      onToast('Đã vẽ lại ảnh thẻ Dark Mode với nội dung mới!', 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setRedrawingId(null);
    }
  };

  const handleDeleteCard = async (cardId) => {
    if (!project) return;
    try {
      await api.saveProject(project);
      const res = await api.deleteCard(project.job_id, cardId);
      setProject(res.project);
      if (selectedCardId === cardId) {
        setSelectedCardId(res.project?.cards?.[0]?.card_id || null);
      }
      onToast('Đã xoá bình luận khỏi danh sách dựng!', 'success');
    } catch (err) {
      onToast(err.message, 'error');
    }
  };

  const handleReplaceComment = async (cardId) => {
    if (!project) return;
    setReplacingId(cardId);
    try {
      await api.saveProject(project);
      const res = await api.replaceCommentCard(project.job_id, cardId);
      setProject(res.project);
      if (res.replaced_with) {
        setSelectedCardId(res.replaced_with);
      }
      onToast('Đã đổi sang bình luận cấp 1 khác & phân tích meme/SFX mới!', 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setReplacingId(null);
    }
  };

  const handleFetchMoreComments = async (count = 2) => {
    if (!project) return;
    setFetchingMoreComments(true);
    try {
      await api.saveProject(project);
      const res = await api.fetchMoreComments(project.job_id, count);
      setProject(res.project);
      onToast(`Đã lấy thêm ${res.added || 0} bình luận cấp 1 mới!`, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setFetchingMoreComments(false);
    }
  };

  const handlePreviewAudio = async (card) => {
    setPreviewingAudioId(card.card_id);
    try {
      const res = await api.previewVoice({
        text: card.clean_tts_text || card.raw_text,
        voice_id: card.voice_id,
        voice_mode: project?.render_config?.voice_mode || 'mix_rule',
        emotion: card.meme?.emotion || 'laugh',
        speech_sps: project?.render_config?.speech_sps ?? 4.5,
      });
      if (audioRef.current) {
        audioRef.current.src = res.audio_url;
        await audioRef.current.play();
      }
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setPreviewingAudioId(null);
    }
  };

  const handleSwapMeme = (cardId, relPath) => {
    const picked = allMemes.find((m) => m.rel_path === relPath);
    if (!picked) return;
    updateCard(cardId, (c) => ({
      ...c,
      meme: {
        ...c.meme,
        enabled: true,
        emotion: picked.emotion,
        meme_path: picked.rel_path,
        meme_url: picked.url,
        meme_kind: picked.kind,
        meme_name: picked.name,
      },
    }));
  };

  const handleUploadAttachment = async (cardId, file) => {
    if (!project || !file) return;
    setUploadingAttCardId(cardId);
    try {
      await api.saveProject(project);
      const res = await api.uploadCardImage(project.job_id, cardId, file);
      setProject(res.project);
      setSelectedCardId(cardId);
      setPreviewAttachmentUrl(res.attachment?.image_url || null);
      setPreviewMode('card');
      onToast('Đã đính kèm ảnh vào thẻ bài viết!', 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setUploadingAttCardId(null);
    }
  };

  const handleToggleAttachment = (cardId, imageId) => {
    updateCard(cardId, (c) => ({
      ...c,
      attached_images: (c.attached_images || []).map((img) =>
        img.image_id === imageId ? { ...img, enabled: !img.enabled } : img
      ),
    }));
  };

  const handleRemoveAttachment = (cardId, imageId) => {
    updateCard(cardId, (c) => ({
      ...c,
      attached_images: (c.attached_images || []).filter((img) => img.image_id !== imageId),
    }));
  };

  const handleRender = async () => {
    if (!project) return;
    setRendering(true);
    setRenderProgress({ progress: 5, message: 'Đang gửi lệnh dựng video...' });
    try {
      await api.renderVideo(project);
    } catch (err) {
      setRendering(false);
      onToast(err.message, 'error');
    }
  };

  const handleSendVideoTelegram = async () => {
    if (!project?.output_video_url) return;
    const filename = project.output_video_url.split('/').pop();
    setSendingTelegram(true);
    try {
      const res = await api.sendOutputTelegram({
        filename,
        job_id: project.job_id !== 'preview' ? project.job_id : null,
      });
      onToast(res.message, 'success');
    } catch (err) {
      onToast(err.message, 'error');
    } finally {
      setSendingTelegram(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <audio ref={audioRef} className="hidden" />

      {/* CỘT TRÁI: ĐIỀU KHIỂN & STORYBOARD (7-8 cột) */}
      <div className="lg:col-span-7 xl:col-span-8 space-y-5">
        {/* Thanh nhập URL Threads */}
        <section className="rounded-2xl bg-[#121217] border border-white/[0.08] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-display text-lg font-bold text-white tracking-tight">
                1. Nhập Link Bài Viết Meta Threads
              </h2>
              <p className="text-xs text-zinc-400 mt-0.5">
                Tự chụp thẻ Dark Mode, gom chuỗi bài nối của chủ tus và phân loại cảm xúc bằng Gemini Free.
              </p>
            </div>
            <button
              type="button"
              onClick={handleLoadDemo}
              disabled={scraping}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-white/[0.06] hover:bg-white/[0.11] text-cyan-300 border border-cyan-400/20 transition-colors"
            >
              <Sparkles className="w-3.5 h-3.5" />
              Tạo Nhanh Kịch Bản Mẫu
            </button>
          </div>

          <div className="flex flex-col sm:flex-row gap-2.5">
            <div className="relative flex-1">
              <Link2 className="w-4 h-4 text-zinc-500 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="url"
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                placeholder="https://www.threads.com/@username/post/..."
                className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-[#09090B] border border-white/[0.1] focus:border-[#C4F82A] focus:outline-none text-sm text-white placeholder:text-zinc-600"
              />
            </div>

            <select
              value={maxComments}
              onChange={(e) => setMaxComments(Number(e.target.value))}
              aria-label="Số lượng Top Comment"
              className="px-3 py-2.5 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-zinc-200 focus:border-[#C4F82A] focus:outline-none"
            >
              {[3, 4, 5, 6, 8, 10, 12].map((n) => (
                <option key={n} value={n}>
                  Tối đa {n} bình luận
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={handleScrape}
              disabled={scraping}
              className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl bg-[#C4F82A] hover:bg-[#d2ff4d] disabled:opacity-60 text-[#09090B] font-semibold text-sm transition-colors whitespace-nowrap"
            >
              {scraping ? <Loader2 className="w-4 h-4 animate-spin" /> : <Wand2 className="w-4 h-4" />}
              {scraping ? 'Đang quét...' : 'Quét Bài & Phân Tích'}
            </button>
          </div>

          {analysisNote && (
            <div className="text-xs font-mono text-cyan-300 bg-cyan-950/30 border border-cyan-500/20 rounded-lg px-3 py-2">
              {analysisNote}
            </div>
          )}
        </section>

        {/* Bảng cấu hình Video Nền & Giọng Đọc */}
        {project && (
          <section className="rounded-2xl bg-[#121217] border border-white/[0.08] p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-display text-base font-bold text-white">
                2. Cấu Hình Nền Gameplay, Giọng Mix & Xuất Video
              </h2>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handleReanalyze}
                  disabled={scraping}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-white/[0.05] hover:bg-white/[0.1] text-zinc-200 border border-white/[0.08]"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  Chấm Lại Cảm Xúc
                </button>
                <button
                  type="button"
                  onClick={handleRemixVoices}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-white/[0.05] hover:bg-white/[0.1] text-amber-300 border border-amber-400/20"
                >
                  <Shuffle className="w-3.5 h-3.5" />
                  Đảo Lại Giọng (Có Quy Luật)
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3.5">
              <div>
                <label className="block text-xs text-zinc-400 mb-1.5">Nhóm Video Nền</label>
                <select
                  value={project.render_config.bg_category}
                  onChange={(e) => updateConfig({ bg_category: e.target.value, bg_file: null })}
                  className="w-full px-3 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white"
                >
                  {BG_CATEGORIES.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs text-zinc-400 mb-1.5">Chọn File Nền Cụ Thể</label>
                <select
                  value={project.render_config.bg_file || ''}
                  onChange={(e) => updateConfig({ bg_file: e.target.value || null })}
                  className="w-full px-3 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white"
                >
                  <option value="">Tự chọn ngẫu nhiên</option>
                  {allBackgrounds.map((bg) => (
                    <option key={bg.rel_path} value={bg.rel_path}>
                      [{bg.category_label}] {bg.name} ({bg.duration}s)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs text-zinc-400 mb-1.5">Chế Độ Giọng Đọc</label>
                <select
                  value={project.render_config.voice_mode}
                  onChange={async (e) => {
                    const nextMode = e.target.value;
                    updateConfig({ voice_mode: nextMode });
                    const updated = {
                      ...project,
                      render_config: { ...project.render_config, voice_mode: nextMode },
                    };
                    await api.saveProject(updated);
                    const res = await api.remixVoices(project.job_id, nextMode);
                    setProject(res.project);
                  }}
                  className="w-full px-3 py-2 rounded-xl bg-[#09090B] border border-white/[0.1] text-sm text-white"
                >
                  {VOICE_MODES.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex flex-col justify-end">
                <button
                  type="button"
                  onClick={handleRender}
                  disabled={rendering}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl bg-[#C4F82A] hover:bg-[#d2ff4d] disabled:opacity-60 text-[#09090B] font-bold text-sm transition-colors"
                >
                  {rendering ? <Loader2 className="w-4 h-4 animate-spin" /> : <Film className="w-4 h-4" />}
                  {rendering ? `${renderProgress.progress}%` : 'Xuất Video MP4 9:16'}
                </button>
              </div>
            </div>

            {/* Thanh trượt thông số Khung 16:9, Layer Phủ Tối, Giọng 1.5x, Thời Lượng Meme */}
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-6 gap-3.5 pt-2 border-t border-white/[0.06]">
              <div>
                <label className="block text-xs text-zinc-400 mb-1">Kiểu Khung Nền</label>
                <select
                  value={project.render_config.bg_fit_mode || 'cover_9_16'}
                  onChange={(e) => updateConfig({ bg_fit_mode: e.target.value })}
                  className="w-full px-2.5 py-1.5 rounded-xl bg-[#09090B] border border-white/[0.1] text-xs text-white"
                >
                  {BG_FIT_MODES.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-zinc-400">Zoom nhẹ nền</span>
                  <span className="font-mono text-[#C4F82A]">
                    {Math.round((project.render_config.bg_zoom ?? 1.0) * 100)}%
                  </span>
                </div>
                <input
                  type="range"
                  min="1.0"
                  max="1.35"
                  step="0.02"
                  value={project.render_config.bg_zoom ?? 1.0}
                  onChange={(e) => updateConfig({ bg_zoom: Number(e.target.value) })}
                  className="w-full accent-[#C4F82A]"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-zinc-400">Lớp phủ tối nền</span>
                  <span className="font-mono text-amber-300">
                    {Math.round((project.render_config.bg_dim ?? 0.38) * 100)}%
                  </span>
                </div>
                <input
                  type="range"
                  min="0"
                  max="0.75"
                  step="0.05"
                  value={project.render_config.bg_dim ?? 0.38}
                  onChange={(e) => updateConfig({ bg_dim: Number(e.target.value) })}
                  className="w-full accent-amber-400"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-zinc-400">Tốc độ nói</span>
                  <span className="font-mono text-[#C4F82A]">
                    {(project.render_config.speech_sps ?? 4.5) <= 0
                      ? 'Tự nhiên (gốc)'
                      : `${((project.render_config.speech_sps ?? 4.5) / 4.5).toFixed(2)}x (${(project.render_config.speech_sps ?? 4.5).toFixed(1)}c/s)`}
                  </span>
                </div>
                <input
                  type="range"
                  min="3.6"
                  max="9.0"
                  step="0.05"
                  value={(project.render_config.speech_sps ?? 4.5) > 0 ? (project.render_config.speech_sps ?? 4.5) : 4.5}
                  onChange={(e) => updateConfig({ speech_sps: Number(e.target.value) })}
                  className="w-full accent-[#C4F82A]"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-zinc-400">Độ dài Meme</span>
                  <span className="font-mono text-cyan-300">
                    {(project.render_config.meme_duration_limit ?? 1.4).toFixed(1)}s
                  </span>
                </div>
                <input
                  type="range"
                  min="0.8"
                  max="3.0"
                  step="0.1"
                  value={project.render_config.meme_duration_limit ?? 1.4}
                  onChange={(e) => updateConfig({ meme_duration_limit: Number(e.target.value) })}
                  className="w-full accent-cyan-400"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-zinc-400">Vị trí Y thẻ bài</span>
                  <span className="font-mono text-zinc-200">{project.render_config.card_y_offset}px</span>
                </div>
                <input
                  type="range"
                  min="150"
                  max="600"
                  step="10"
                  value={project.render_config.card_y_offset}
                  onChange={(e) => updateConfig({ card_y_offset: Number(e.target.value) })}
                  className="w-full accent-zinc-300"
                />
              </div>
            </div>

            {/* Cấu hình Nhạc Nền Huyền Thoại (BGM) & Ngưỡng Vine Boom */}
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3.5 pt-2 border-t border-white/[0.06] items-center">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs text-zinc-300 inline-flex items-center gap-1.5">
                  <Music className="w-3.5 h-3.5 text-[#C4F82A]" />
                  Nhạc Nền Huyền Thoại
                </span>
                <button
                  type="button"
                  onClick={() =>
                    updateConfig({ bgm_enabled: !(project.render_config.bgm_enabled ?? true) })
                  }
                  className={`px-2.5 py-1 rounded-lg text-xs font-medium border ${
                    (project.render_config.bgm_enabled ?? true)
                      ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                      : 'bg-zinc-800 text-zinc-400 border-white/10'
                  }`}
                >
                  {(project.render_config.bgm_enabled ?? true) ? 'Đang bật' : 'Đã tắt'}
                </button>
              </div>

              <div>
                <select
                  value={project.render_config.bgm_file || ''}
                  onChange={(e) => updateConfig({ bgm_file: e.target.value || null })}
                  disabled={!(project.render_config.bgm_enabled ?? true)}
                  className="w-full px-2.5 py-1.5 rounded-xl bg-[#09090B] border border-white/[0.1] text-xs text-zinc-200 disabled:opacity-40"
                >
                  <option value="">Ngẫu nhiên Nhạc Huyền Thoại ({bgmTracks.length} bài)</option>
                  {bgmTracks.map((b) => (
                    <option key={b.rel_path} value={b.rel_path}>
                      BGM: {b.stem} ({b.duration}s)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-zinc-400">Âm lượng nhạc nền</span>
                  <span className="font-mono text-[#C4F82A]">
                    {Math.round((project.render_config.bgm_volume ?? 0.09) * 100)}%
                  </span>
                </div>
                <input
                  type="range"
                  min="0"
                  max="0.28"
                  step="0.01"
                  disabled={!(project.render_config.bgm_enabled ?? true)}
                  value={project.render_config.bgm_volume ?? 0.09}
                  onChange={(e) => updateConfig({ bgm_volume: Number(e.target.value) })}
                  className="w-full accent-[#C4F82A]"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-zinc-400">Ngưỡng đổi SFX (dưới = Boom)</span>
                  <span className="font-mono text-amber-300">
                    {Math.round((project.render_config.sfx_confidence_threshold ?? 0.8) * 100)}%
                  </span>
                </div>
                <input
                  type="range"
                  min="0.55"
                  max="0.95"
                  step="0.05"
                  value={project.render_config.sfx_confidence_threshold ?? 0.8}
                  onChange={(e) => updateConfig({ sfx_confidence_threshold: Number(e.target.value) })}
                  className="w-full accent-amber-400"
                />
              </div>
            </div>

            {/* Cấu hình hiển thị hình ảnh đính kèm của bài viết (1-2s + SFX) */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-2 border-t border-white/[0.06] items-center">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs text-zinc-300 inline-flex items-center gap-1.5">
                  <ImageIcon className="w-3.5 h-3.5 text-cyan-300" />
                  Hiện ảnh đính kèm bài viết
                </span>
                <button
                  type="button"
                  onClick={() =>
                    updateConfig({
                      show_post_images: !(project.render_config.show_post_images ?? true),
                    })
                  }
                  className={`px-2.5 py-1 rounded-lg text-xs font-medium border ${
                    (project.render_config.show_post_images ?? true)
                      ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                      : 'bg-zinc-800 text-zinc-400 border-white/10'
                  }`}
                >
                  {(project.render_config.show_post_images ?? true) ? 'Đang bật' : 'Đã tắt'}
                </button>
              </div>

              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-zinc-400">Thời gian hiện mỗi ảnh</span>
                  <span className="font-mono text-[#C4F82A]">
                    {(project.render_config.post_image_duration ?? 1.6).toFixed(1)}s
                  </span>
                </div>
                <input
                  type="range"
                  min="0.8"
                  max="3.5"
                  step="0.1"
                  value={project.render_config.post_image_duration ?? 1.6}
                  onChange={(e) => updateConfig({ post_image_duration: Number(e.target.value) })}
                  className="w-full accent-[#C4F82A]"
                />
              </div>

              <div>
                <label className="block text-xs text-zinc-400 mb-1">SFX hiện ảnh đính kèm</label>
                <select
                  value={project.render_config.post_image_sfx || 'auto_boom'}
                  onChange={(e) => updateConfig({ post_image_sfx: e.target.value })}
                  className="w-full px-2.5 py-1.5 rounded-xl bg-[#09090B] border border-white/[0.1] text-xs text-zinc-200"
                >
                  <option value="auto_boom">Mặc định: Vine Boom</option>
                  <option value="boom_slap_bonk">Shuffle: Boom / Slap / Bonk</option>
                  <option value="random_mix">Mix Ngẫu Nhiên (Quack/Boom/Pop...)</option>
                  {(inventory?.sfx_transitions || [
                    { stem: 'vine_boom' },
                    { stem: 'shutter' },
                    { stem: 'quack' },
                    { stem: 'pop' },
                    { stem: 'whoosh' },
                    { stem: 'ding' },
                  ]).map((s) => (
                    <option key={s.stem} value={s.stem}>
                      SFX: {s.stem}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {rendering && (
              <div className="rounded-xl bg-[#09090B] border border-white/[0.08] p-3 space-y-1.5">
                <div className="flex justify-between text-xs">
                  <span className="text-zinc-300">{renderProgress.message}</span>
                  <span className="font-mono text-[#C4F82A]">{renderProgress.progress}%</span>
                </div>
                <div className="w-full h-1.5 bg-zinc-800 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-[#C4F82A] transition-all duration-300"
                    style={{ width: `${renderProgress.progress}%` }}
                  />
                </div>
              </div>
            )}
          </section>
        )}

        {/* Danh sách Storyboard từng thẻ + Meme Overlay */}
        {project ? (
          <section className="space-y-3">
            <div className="flex items-center justify-between px-1">
              <h3 className="font-display text-base font-bold text-white">
                3. Kịch Bản Timeline ({project.cards.filter((c) => c.enabled).length}/{project.cards.length} thẻ bật)
              </h3>
              <span className="text-xs text-zinc-400 font-mono">
                Chế độ Meme: Overlay (Nền chạy xuyên suốt)
              </span>
            </div>

            {project.cards.map((card, idx) => {
              const isSelected = selectedCard?.card_id === card.card_id;
              const isAuthorChain = card.role === 'author_chain';
              const emoMeta = EMOTION_META[card.meme?.emotion] || EMOTION_META.laugh;

              return (
                <div key={card.card_id} className="space-y-2.5">
                  <div
                    onClick={() => {
                      setSelectedCardId(card.card_id);
                      setPreviewAttachmentUrl(null);
                      setPreviewMode('card');
                    }}
                    className={`rounded-2xl border p-4 transition-colors ${
                      isAuthorChain ? 'ml-5 border-l-2 border-l-cyan-400/60' : ''
                    } ${
                      isSelected
                        ? 'bg-[#17171F] border-[#C4F82A]/50'
                        : 'bg-[#121217] border-white/[0.08] hover:border-white/[0.16]'
                    } ${!card.enabled ? 'opacity-50' : ''}`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                      <div className="flex items-center gap-2">
                        <span
                          className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${
                            card.role === 'main_post'
                              ? 'bg-[#C4F82A]/15 text-[#C4F82A] border-[#C4F82A]/30'
                              : card.role === 'author_chain'
                              ? 'bg-cyan-400/15 text-cyan-300 border-cyan-400/30'
                              : 'bg-zinc-800 text-zinc-300 border-white/10'
                          }`}
                        >
                          {ROLE_LABELS[card.role]}
                        </span>
                        <span className="text-sm font-semibold text-white">@{card.username}</span>
                      </div>

                      <div className="flex items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
                        {card.role === 'comment' && (
                          <>
                            <button
                              type="button"
                              onClick={() => handleReplaceComment(card.card_id)}
                              disabled={replacingId === card.card_id}
                              title="Xoá comment này và thay bằng comment cấp 1 khác"
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-cyan-400/10 hover:bg-cyan-400/20 text-cyan-300 border border-cyan-400/25 disabled:opacity-50"
                            >
                              {replacingId === card.card_id ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                <RefreshCw className="w-3 h-3" />
                              )}
                              Đổi Comment Khác
                            </button>
                            <button
                              type="button"
                              onClick={() => moveCommentCard(idx, -1)}
                              title="Đưa lên"
                              className="p-1.5 rounded-lg bg-white/[0.05] hover:bg-white/[0.1] text-zinc-300"
                            >
                              <ArrowUp className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => moveCommentCard(idx, 1)}
                              title="Đẩy xuống"
                              className="p-1.5 rounded-lg bg-white/[0.05] hover:bg-white/[0.1] text-zinc-300"
                            >
                              <ArrowDown className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeleteCard(card.card_id)}
                              title="Xoá hẳn comment này"
                              className="p-1.5 rounded-lg bg-rose-500/10 hover:bg-rose-500/25 text-rose-300 border border-rose-500/25"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </>
                        )}
                        <button
                          type="button"
                          onClick={() =>
                            updateCard(card.card_id, (c) => ({ ...c, enabled: !c.enabled }))
                          }
                          className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium border ${
                            card.enabled
                              ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                              : 'bg-zinc-800 text-zinc-400 border-white/10'
                          }`}
                        >
                          {card.enabled ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
                          {card.enabled ? 'Đang bật' : 'Đã tắt'}
                        </button>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-start">
                      {/* Thumbnail ảnh thẻ Dark Mode */}
                      <div className="md:col-span-5 bg-[#09090B] rounded-xl p-2 border border-white/[0.06]">
                        {card.image_url && (
                          <img
                            src={`${card.image_url}?v=${card.image_path}`}
                            alt={card.username}
                            className="w-full h-auto rounded-lg object-contain"
                          />
                        )}
                      </div>

                      {/* Chỉnh chữ, giọng đọc & SFX */}
                      <div className="md:col-span-7 space-y-2.5" onClick={(e) => e.stopPropagation()}>
                        <div>
                          <div className="flex items-center justify-between mb-1">
                            <label className="text-[11px] text-zinc-400">
                              Chữ hiển thị trên thẻ (chỉnh nếu muốn che từ nhạy cảm)
                            </label>
                            <button
                              type="button"
                              onClick={() => handleRedrawCard(card)}
                              disabled={redrawingId === card.card_id}
                              className="inline-flex items-center gap-1 text-[11px] font-medium text-cyan-300 hover:text-cyan-200"
                            >
                              {redrawingId === card.card_id ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                <RefreshCw className="w-3 h-3" />
                              )}
                              Vẽ lại ảnh thẻ
                            </button>
                          </div>
                          <textarea
                            rows={2}
                            value={card.raw_text}
                            onChange={(e) =>
                              updateCard(card.card_id, (c) => ({ ...c, raw_text: e.target.value }))
                            }
                            className="w-full px-3 py-1.5 rounded-lg bg-[#09090B] border border-white/[0.08] text-xs text-zinc-200 focus:border-cyan-400 focus:outline-none"
                          />
                        </div>

                        <div>
                          <label className="block text-[11px] text-zinc-400 mb-1">
                            Văn bản đọc TTS (Gemini đã dịch viết tắt)
                          </label>
                          <textarea
                            rows={2}
                            value={card.clean_tts_text}
                            onChange={(e) =>
                              updateCard(card.card_id, (c) => ({
                                ...c,
                                clean_tts_text: e.target.value,
                              }))
                            }
                            className="w-full px-3 py-1.5 rounded-lg bg-[#09090B] border border-white/[0.08] text-xs text-white focus:border-[#C4F82A] focus:outline-none"
                          />
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 pt-1">
                          <div className="sm:col-span-6">
                            <select
                              value={card.voice_id}
                              onChange={(e) => {
                                const v = voices.find((item) => item.id === e.target.value);
                                updateCard(card.card_id, (c) => ({
                                  ...c,
                                  voice_id: e.target.value,
                                  voice_label: v?.label || e.target.value,
                                }));
                              }}
                              className="w-full px-2.5 py-1.5 rounded-lg bg-[#09090B] border border-white/[0.1] text-xs text-zinc-100"
                            >
                              {voices.map((v) => (
                                <option key={v.id} value={v.id}>
                                  Giọng: {v.label}
                                </option>
                              ))}
                              <option value="no_tts">Tắt giọng thẻ này</option>
                            </select>
                          </div>

                          <div className="sm:col-span-3">
                            <select
                              value={card.transition_sfx || 'auto_boom'}
                              onChange={(e) =>
                                updateCard(card.card_id, (c) => ({
                                  ...c,
                                  transition_sfx: e.target.value,
                                }))
                              }
                              className="w-full px-2 py-1.5 rounded-lg bg-[#09090B] border border-white/[0.1] text-xs text-zinc-300"
                            >
                              <option value="auto_boom">
                                SFX: Tự động ({card.meme?.selected_sfx_name?.includes('boom') || !card.meme?.selected_sfx_name ? 'Vine Boom' : card.meme.selected_sfx_name})
                              </option>
                              <option value="boom_slap_bonk">SFX: Boom / Slap / Bonk Shuffle</option>
                              <option value="random_mix">SFX: Mix Ngẫu Nhiên</option>
                              {(inventory?.sfx_transitions || [
                                { stem: 'vine_boom' },
                                { stem: 'quack' },
                                { stem: 'pop' },
                                { stem: 'whoosh' },
                                { stem: 'ding' },
                              ]).map((s) => (
                                <option key={s.stem} value={s.stem}>
                                  SFX: {s.stem}
                                </option>
                              ))}
                            </select>
                          </div>

                          <div className="sm:col-span-3">
                            <button
                              type="button"
                              onClick={() => handlePreviewAudio(card)}
                              disabled={previewingAudioId === card.card_id}
                              className="w-full inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-white/[0.06] hover:bg-white/[0.12] text-xs font-medium text-white border border-white/[0.08]"
                            >
                              {previewingAudioId === card.card_id ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              ) : (
                                <Volume2 className="w-3.5 h-3.5 text-[#C4F82A]" />
                              )}
                              Nghe thử
                            </button>
                          </div>
                        </div>
                      </div>
                    </div>

                    {/* Dải ảnh đính kèm của bài viết (hiển thị 1-2s kèm SFX sau thẻ) */}
                    <div
                      className="mt-3 pt-3 border-t border-white/[0.06] space-y-2"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-[11px] font-medium text-zinc-400 inline-flex items-center gap-1.5">
                          <ImageIcon className="w-3.5 h-3.5 text-cyan-300" />
                          Ảnh đính kèm của bài ({card.attached_images?.length || 0} ảnh · hiện{' '}
                          {(project.render_config.post_image_duration ?? 1.6).toFixed(1)}s/ảnh + SFX{' '}
                          {project.render_config.post_image_sfx || 'shutter'})
                        </span>

                        <label className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white/[0.05] hover:bg-white/[0.1] text-[11px] font-medium text-cyan-300 border border-cyan-400/20 cursor-pointer">
                          {uploadingAttCardId === card.card_id ? (
                            <Loader2 className="w-3 h-3 animate-spin" />
                          ) : (
                            <Plus className="w-3 h-3" />
                          )}
                          Thêm ảnh
                          <input
                            type="file"
                            accept="image/*"
                            className="hidden"
                            onChange={(e) => {
                              const file = e.target.files?.[0];
                              if (file) handleUploadAttachment(card.card_id, file);
                              e.target.value = '';
                            }}
                          />
                        </label>
                      </div>

                      {card.attached_images?.length > 0 && (
                        <div className="flex flex-wrap gap-2.5">
                          {card.attached_images.map((att, attIdx) => (
                            <div
                              key={att.image_id}
                              className={`relative w-24 rounded-xl bg-[#09090B] border p-1.5 space-y-1 transition-all ${
                                previewAttachmentUrl === att.image_url
                                  ? 'border-[#C4F82A]'
                                  : 'border-white/[0.08]'
                              } ${!att.enabled ? 'opacity-40' : ''}`}
                            >
                              <button
                                type="button"
                                onClick={() => {
                                  setSelectedCardId(card.card_id);
                                  setPreviewAttachmentUrl(att.image_url);
                                  setPreviewMode('card');
                                }}
                                className="w-full block"
                                title="Xem trước ảnh này trên khung 9:16"
                              >
                                <img
                                  src={att.image_url}
                                  alt={`Ảnh ${attIdx + 1}`}
                                  className="w-full h-16 object-contain rounded-lg bg-black/40"
                                />
                              </button>
                              <div className="flex items-center justify-between px-0.5">
                                <span className="text-[10px] font-mono text-zinc-400">
                                  #{attIdx + 1}
                                </span>
                                <div className="flex items-center gap-1">
                                  <button
                                    type="button"
                                    onClick={() =>
                                      handleToggleAttachment(card.card_id, att.image_id)
                                    }
                                    className="text-zinc-400 hover:text-white"
                                    title={att.enabled ? 'Ẩn ảnh này' : 'Hiện ảnh này'}
                                  >
                                    {att.enabled ? (
                                      <Eye className="w-3 h-3 text-emerald-300" />
                                    ) : (
                                      <EyeOff className="w-3 h-3" />
                                    )}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() =>
                                      handleRemoveAttachment(card.card_id, att.image_id)
                                    }
                                    className="text-zinc-500 hover:text-rose-400"
                                    title="Xoá ảnh"
                                  >
                                    <Trash2 className="w-3 h-3" />
                                  </button>
                                </div>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Khối Meme Overlay ngay sau phần kết bài chính hoặc sau từng comment */}
                  {card.enabled && (
                    <div className="ml-4 sm:ml-8 rounded-xl bg-[#0E0E13] border border-dashed border-white/[0.12] px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
                      <div className="flex flex-wrap items-center gap-2.5">
                        <button
                          type="button"
                          onClick={() =>
                            updateCard(card.card_id, (c) => ({
                              ...c,
                              meme: { ...c.meme, enabled: !c.meme.enabled },
                            }))
                          }
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium border ${
                            card.meme?.enabled
                              ? 'bg-[#C4F82A]/10 text-[#C4F82A] border-[#C4F82A]/30'
                              : 'bg-zinc-900 text-zinc-500 border-white/10'
                          }`}
                        >
                          {card.meme?.enabled ? (
                            <Check className="w-3.5 h-3.5" />
                          ) : (
                            <VolumeX className="w-3.5 h-3.5" />
                          )}
                          {card.meme?.enabled ? 'Chèn Meme Sau Thẻ Này' : 'Không Chèn Meme'}
                        </button>

                        {card.meme?.enabled && (
                          <>
                            <span
                              className={`text-[11px] font-medium px-2.5 py-0.5 rounded-full border ${emoMeta.badgeClass}`}
                            >
                              {emoMeta.label} · {Math.round((card.meme.confidence ?? 0) * 100)}%
                            </span>
                            {card.meme.selected_sfx_name && (
                              <span className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-white/[0.06] text-amber-300 border border-amber-400/20">
                                {card.meme.selected_sfx_name.includes('boom')
                                  ? 'SFX: Vine Boom'
                                  : `SFX AI: ${card.meme.selected_sfx_name}`}
                              </span>
                            )}
                            {card.meme.reason_vi && (
                              <span className="text-xs text-zinc-400">{card.meme.reason_vi}</span>
                            )}
                          </>
                        )}
                      </div>

                      {card.meme?.enabled && (
                        <div className="flex items-center gap-2">
                          <Music className="w-3.5 h-3.5 text-zinc-500" />
                          <select
                            value={card.meme.meme_path || ''}
                            onChange={(e) => handleSwapMeme(card.card_id, e.target.value)}
                            className="max-w-[230px] px-2.5 py-1 rounded-lg bg-[#09090B] border border-white/[0.1] text-xs text-zinc-200"
                          >
                            {!card.meme.meme_path && <option value="">Chỉ SFX theo cảm xúc</option>}
                            {allMemes.map((m) => (
                              <option key={m.rel_path} value={m.rel_path}>
                                [{EMOTION_META[m.emotion]?.label || m.emotion}] {m.name}
                              </option>
                            ))}
                          </select>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}

            {/* Thanh kiểm duyệt & lấy thêm bình luận cấp 1 khác */}
            <div className="rounded-2xl bg-[#121217] border border-dashed border-white/[0.14] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
              <div className="text-xs text-zinc-400">
                Chỉ lấy bình luận <span className="text-cyan-300 font-semibold">cấp 1 trực tiếp trên bài chính</span> · Kho dự phòng hiện có:{' '}
                <span className="font-mono text-[#C4F82A] font-semibold">
                  {project.reserve_cards?.length || 0} comment
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => handleFetchMoreComments(1)}
                  disabled={fetchingMoreComments}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] disabled:opacity-50 text-xs font-semibold text-white border border-white/[0.1]"
                >
                  {fetchingMoreComments ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5 text-[#C4F82A]" />}
                  + Lấy Thêm 1 Comment Khác
                </button>
                <button
                  type="button"
                  onClick={() => handleFetchMoreComments(3)}
                  disabled={fetchingMoreComments}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#C4F82A]/15 hover:bg-[#C4F82A]/25 disabled:opacity-50 text-xs font-semibold text-[#C4F82A] border border-[#C4F82A]/30"
                >
                  {fetchingMoreComments ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                  + Lấy Thêm 3 Comment
                </button>
              </div>
            </div>
          </section>
        ) : (
          <div className="rounded-2xl border border-dashed border-white/[0.12] bg-[#121217]/60 p-10 text-center space-y-3">
            <div className="w-12 h-12 rounded-2xl bg-[#C4F82A]/10 border border-[#C4F82A]/25 text-[#C4F82A] mx-auto flex items-center justify-center">
              <Film className="w-6 h-6" />
            </div>
            <h3 className="font-display text-lg font-bold text-white">
              Sẵn Sàng Dựng Video Reused Threads
            </h3>
            <p className="text-sm text-zinc-400 max-w-md mx-auto">
              Dán link một bài viết Meta Threads ở ô phía trên, hoặc bấm{' '}
              <span className="text-cyan-300 font-medium">Tạo Nhanh Kịch Bản Mẫu</span> để trải nghiệm ngay luồng dựng video tự động.
            </p>
          </div>
        )}
      </div>

      {/* CỘT PHẢI: MÔ PHỎNG ĐIỆN THOẠI 9:16 CỐ ĐỊNH (STICKY PREVIEW DOCK) */}
      <aside className="lg:col-span-5 xl:col-span-4 lg:sticky lg:top-20 space-y-4">
        <div className="rounded-2xl bg-[#121217] border border-white/[0.08] p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 bg-[#09090B] p-1 rounded-lg border border-white/[0.08]">
              <button
                type="button"
                onClick={() => setPreviewMode('card')}
                className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                  previewMode === 'card'
                    ? 'bg-white/[0.12] text-white'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                Xem Thẻ & Safe Zone
              </button>
              <button
                type="button"
                onClick={() => setPreviewMode('video')}
                disabled={!project?.output_video_url}
                className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors disabled:opacity-40 ${
                  previewMode === 'video'
                    ? 'bg-[#C4F82A] text-[#09090B] font-semibold'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                Video MP4 Xuất Ra
              </button>
            </div>

            {previewMode === 'card' && (
              <button
                type="button"
                onClick={() => setShowSafeZone((v) => !v)}
                className={`px-2.5 py-1 rounded-lg text-[11px] font-medium border ${
                  showSafeZone
                    ? 'bg-cyan-400/15 text-cyan-300 border-cyan-400/30'
                    : 'bg-zinc-900 text-zinc-400 border-white/10'
                }`}
              >
                {showSafeZone ? 'Ẩn Vùng An Toàn' : 'Hiện Vùng An Toàn'}
              </button>
            )}
          </div>

          {/* Khung điện thoại dọc 9:16 */}
          <div className="relative mx-auto w-full max-w-[310px] aspect-[9/16] rounded-[28px] overflow-hidden bg-[#050507] border-[3px] border-zinc-800 shadow-2xl">
            {previewMode === 'video' && project?.output_video_url ? (
              <video
                key={project.output_video_url}
                src={project.output_video_url}
                controls
                autoPlay
                playsInline
                className="w-full h-full object-cover"
              />
            ) : (
              <>
                {/* LAYER 1: Nền gameplay (Mặc định Full khung 9:16 crop 2 bên, không viền mờ trên/dưới) */}
                {previewBackground ? (
                  (project?.render_config?.bg_fit_mode || 'cover_9_16') === 'fit_16_9' ? (
                    <div className="absolute inset-0 z-0 overflow-hidden bg-black">
                      <video
                        key={`amb-${previewBackground.url}`}
                        src={previewBackground.url}
                        autoPlay
                        loop
                        muted
                        playsInline
                        className="w-full h-full object-cover blur-md opacity-70 scale-110"
                      />
                      <div
                        className="absolute left-0 right-0 overflow-hidden shadow-2xl"
                        style={{ top: '39%', height: '31.6%' }}
                      >
                        <video
                          key={`fg-${previewBackground.url}`}
                          src={previewBackground.url}
                          autoPlay
                          loop
                          muted
                          playsInline
                          className="w-full h-full object-cover"
                          style={{
                            transform: `scale(${project?.render_config?.bg_zoom ?? 1.0})`,
                          }}
                        />
                      </div>
                    </div>
                  ) : (
                    <video
                      key={`cov-${previewBackground.url}`}
                      src={previewBackground.url}
                      autoPlay
                      loop
                      muted
                      playsInline
                      className="absolute inset-0 z-0 w-full h-full object-cover"
                      style={{
                        transform: `scale(${project?.render_config?.bg_zoom ?? 1.0})`,
                      }}
                    />
                  )
                ) : (
                  <div className="absolute inset-0 z-0 w-full h-full bg-gradient-to-b from-zinc-900 to-black" />
                )}

                {/* LAYER 2: Lớp phủ tối nằm TRÊN background và DƯỚI bài viết chính */}
                <div
                  className="absolute inset-0 z-10 bg-black pointer-events-none transition-opacity"
                  style={{ opacity: project?.render_config?.bg_dim ?? 0.38 }}
                />

                {/* LAYER 3: Thẻ Bài Viết Chính / Bình Luận / Ảnh Đính Kèm (sáng 100%, nổi bật tuyệt đối) */}
                {previewAttachmentUrl ? (
                  <div className="absolute left-0 right-0 top-1/2 -translate-y-1/2 z-20 px-3.5 transition-all">
                    <img
                      src={previewAttachmentUrl}
                      alt="Xem trước ảnh đính kèm"
                      className="w-full max-h-[340px] object-contain mx-auto drop-shadow-2xl"
                    />
                  </div>
                ) : (
                  selectedCard?.image_url && (
                    <div
                      className="absolute left-0 right-0 z-20 px-3.5 transition-all"
                      style={{
                        top: `${Math.round(((project?.render_config?.card_y_offset || 340) / 1920) * 100)}%`,
                      }}
                    >
                      <img
                        src={selectedCard.image_url}
                        alt="Xem trước thẻ"
                        className="w-full h-auto drop-shadow-2xl"
                      />
                    </div>
                  )
                )}

                {/* Lớp phủ Safe Zone của TikTok / Reels */}
                {showSafeZone && (
                  <div className="absolute inset-0 z-30 pointer-events-none">
                    <div className="absolute right-2.5 bottom-24 flex flex-col items-center gap-3 text-white/60">
                      <div className="w-8 h-8 rounded-full bg-black/50 border border-white/20 flex items-center justify-center">
                        <Heart className="w-4 h-4" />
                      </div>
                      <div className="w-8 h-8 rounded-full bg-black/50 border border-white/20 flex items-center justify-center">
                        <MessageCircle className="w-4 h-4" />
                      </div>
                      <div className="w-8 h-8 rounded-full bg-black/50 border border-white/20 flex items-center justify-center">
                        <Share2 className="w-4 h-4" />
                      </div>
                    </div>
                    <div className="absolute left-3 right-14 bottom-4 p-2 rounded-lg bg-rose-500/15 border border-dashed border-rose-400/50 text-[10px] text-rose-200">
                      Vùng Caption & Nhạc TikTok (Tránh đặt chữ ở đây)
                    </div>
                  </div>
                )}
              </>
            )}
          </div>

          {project?.output_video_url && (
            <div className="space-y-2">
              <a
                href={`/api/outputs/download/${project.output_video_url.split('/').pop()}`}
                className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-white/[0.08] hover:bg-white/[0.14] text-white text-sm font-semibold border border-white/[0.1]"
              >
                <Download className="w-4 h-4 text-[#C4F82A]" />
                Tải Video MP4 Về Máy
              </a>
              <button
                type="button"
                onClick={handleSendVideoTelegram}
                disabled={sendingTelegram}
                className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl bg-sky-500/15 hover:bg-sky-500/25 disabled:opacity-50 text-sky-200 text-xs font-semibold border border-sky-400/30"
              >
                {sendingTelegram ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
                Gửi Video & Caption Lên Telegram
              </button>
            </div>
          )}
        </div>

        {/* Lịch sử video đã xuất gần đây */}
        <div className="rounded-2xl bg-[#121217] border border-white/[0.08] p-4 space-y-2.5">
          <h4 className="font-display text-sm font-bold text-white">Video Đã Xuất Gần Đây</h4>
          {outputs?.length ? (
            <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
              {outputs.map((out) => (
                <div
                  key={out.name}
                  className="flex items-center justify-between gap-2 rounded-xl bg-[#09090B] border border-white/[0.06] px-3 py-2"
                >
                  <div className="min-w-0">
                    <div className="text-xs font-medium text-zinc-200 truncate">{out.name}</div>
                    <div className="text-[11px] font-mono text-zinc-500">
                      {out.size_mb} MB · {out.created_at}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => {
                        setProject((prev) =>
                          prev ? { ...prev, output_video_url: out.url } : { job_id: 'preview', cards: [], render_config: {}, output_video_url: out.url }
                        );
                        setPreviewMode('video');
                      }}
                      className="p-1.5 rounded-lg bg-white/[0.06] hover:bg-white/[0.12] text-[#C4F82A]"
                      title="Xem thử"
                    >
                      <Play className="w-3.5 h-3.5" />
                    </button>
                    <a
                      href={`/api/outputs/download/${out.name}`}
                      className="p-1.5 rounded-lg bg-white/[0.06] hover:bg-white/[0.12] text-zinc-200"
                      title="Tải xuống"
                    >
                      <Download className="w-3.5 h-3.5" />
                    </a>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-zinc-500">Chưa có video nào được xuất.</p>
          )}
        </div>
      </aside>
    </div>
  );
}
