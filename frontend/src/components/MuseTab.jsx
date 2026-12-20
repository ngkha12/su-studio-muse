import { useEffect, useState } from 'react';
import { Brain, ChartBar, Clapperboard, Crown, Download, FileJson, Loader2, LogIn, MessagesSquare, RotateCcw } from 'lucide-react';
import { api } from '../api';

const formats = [
  ['browser_story', 'Bar chart race', 'race', 'Bố cục 3 phần có vùng an toàn TikTok (150px trên / 260px dưới): Header chỉ chứa Comment + Năm, Chart có đơn vị nổi góc dưới phải, Footer chỉ Title + Nguồn.'],
  ['race_countries', 'Cờ quốc gia', 'race_countries', 'Mẫu cờ + tên quốc gia chạy liên tục từng hàng đơn vị. Muse chọn style_preset (modern, classy, playful) hoặc chỉnh màu riêng qua theme.'],
  ['race_absolute', 'Top 20', 'race_absolute', 'Mẫu số tuyệt đối 20 ứng viên. Đặt top_n để đổi số hàng và scale_mode để chọn trục tự co giãn hoặc cố định.'],
  ['data_fetch_ssi', 'Kéo SSI Cổ phiếu', null, 'Nhịp 1 kéo dữ liệu giá cổ phiếu VN thật từ SSI FastConnect API (trả về manifest + draft_data_story sẵn để biên tập).'],
  ['data_fetch_fred', 'Kéo FRED Vĩ mô', null, 'Nhịp 1 kéo dữ liệu kinh tế vĩ mô thật từ FRED API (hoặc đổi provider sang imf / worldbank / vnstock).'],
  ['chess_replay', 'Chess Replay', 'chess_replay', 'Nhịp 1 dùng chess_analyze lấy đánh giá Stockfish. Nhịp 2 chọn style_preset (classic, modern_pop, 8bit, avant), pauses, notes rồi xuất video.'],
  ['quiz', 'Quiz / Trivia', 'quiz', 'Mỗi câu có 2–5 lựa chọn. Điền chữ A–E vào answer và lời giải vào explanation. Có thể đặt thời gian riêng cho từng câu.'],
  ['threads_scrape', 'Quét Threads', null, 'Thay threads_url bằng link bài thật. Mở ảnh các mốc thời gian để chọn đoạn muốn phát.'],
  ['threads_video', 'Video Threads', null, 'Thay URL và permalink theo bản quét. Dùng clip với start_time và end_time, hoặc chọn full và bỏ hai mốc.'],
  ['reddit_live', 'Reddit từ link', 'reddit_live', 'Với bài có cả tiêu đề và thân bài, đặt headline ở dòng đầu translation rồi xuống dòng cho phần thân. Dùng media để phát video sau lời đọc.'],
  ['reddit', 'Ảnh chụp Reddit', 'reddit', 'Đặt vùng crop trên ảnh gốc và text_box trên phần đã cắt. Các tọa độ tính bằng pixel.'],
  ['reddit_scrape', 'Quét Reddit', null, 'Đổi reddit_url để lấy bài và bình luận cấp một. Tải JSON kết quả cho Muse chọn bình luận và dịch.'],
  ['reddit_login', 'Phiên Reddit', null, 'Muse dùng mode login để kiểm tra phiên. Đặt renew thành true để đăng nhập lại trên máy.'],
];

const racePresets = {
  modern: 'Hiện đại (Đen · Đỏ)',
  classy: 'Classy (Kem · Đen)',
  playful: 'Vui nhộn (Nhiều màu)',
};

const chessPresets = {
  classic: 'Classic · Kem–Đen',
  modern_pop: 'Modern Pop · Anarcandy',
  '8bit': '8-Bit · Pixel Arcade',
  avant: 'Avant · Swiss Gallery',
};

const tracks = {
  five_armies: ['cinematic', 'Cinematic · Five Armies'],
  impact_prelude: ['cinematic', 'Cinematic · Impact Prelude'],
  interloper: ['cinematic', 'Cinematic · Interloper'],
  measured_paces: ['chess', 'Chess Classic · Measured Paces'],
  the_escalation: ['chess', 'Chess Classic · The Escalation'],
  constance: ['chess', 'Chess Classic · Constance'],
  funk_game_loop: ['chess_pop', 'Chess Pop · Funk Game Loop'],
  pamgaea: ['chess_pop', 'Chess Pop · Pamgaea'],
  bit_quest: ['chess_8bit', 'Chess 8-Bit · Bit Quest'],
  '8bit_dungeon_boss': ['chess_8bit', 'Chess 8-Bit · Dungeon Boss'],
  cool_vibes: ['chess_avant', 'Chess Avant · Cool Vibes'],
  bass_walker: ['chess_avant', 'Chess Avant · Bass Walker'],
  lobby_time: ['trivia', 'Trivia · Lobby Time'],
  cipher: ['trivia', 'Trivia · Cipher'],
  funkorama: ['trivia', 'Trivia · Funkorama'],
};

export default function MuseTab({ inventory, health, onDone, onRefreshHealth }) {
  const [examples, setExamples] = useState({});
  const [drafts, setDrafts] = useState({});
  const [selected, setSelected] = useState(0);
  const [job, setJob] = useState(null);
  const [error, setError] = useState('');
  const [chessExample, setChessExample] = useState('chess_replay');
  const [format, label, preview, hint] = formats[selected];
  const key = format === 'chess_replay' ? chessExample : format;
  const poster = format === 'chess_replay' ? (chessExample === 'chess_analyze' ? null : chessExample) : preview;
  const busy = job?.status === 'running';
  const draft = drafts[key] ?? examples[key] ?? '';

  let config;
  try { config = JSON.parse(draft); } catch { /* Cho phép chỉnh JSON chưa hoàn tất. */ }
  const base = config?.client_payload?.payload ?? config?.payload ?? config;
  const track = base?.bgm_track ?? base?.bgm_file ?? base?.bgm;
  const social = base?.mode === 'storyboard';
  const socialTracks = inventory?.bgm_tracks ?? [];
  const currentSong = socialTracks.find(song => [song.stem, song.name, song.rel_path].includes(track));
  const login = base?.mode === 'login';
  const chessAnalyze = base?.mode === 'chess_analyze' || base?.mode === 'chess_review';
  const dataFetch = ['data_fetch', 'macro_fetch', 'market_fetch'].includes(base?.mode);
  const chess = base?.mode === 'chess_replay';
  const quiz = ['quiz', 'trivia'].includes(base?.mode);
  const action = login ? 'Kiểm tra phiên' : dataFetch ? 'Kéo dữ liệu thật' : chessAnalyze ? 'Phân tích ván cờ' : base?.mode === 'scrape' ? 'Quét bài viết' : 'Xuất video';

  useEffect(() => {
    api.museExamples().then(setExamples).catch(e => setError(e.message));
  }, []);

  useEffect(() => {
    if (!busy || !job.job_id) return;
    let active = true;
    const timer = setTimeout(async () => {
      try {
        const next = await api.renderStatus(job.job_id);
        if (!active) return;
        setJob(next);
        if (next.status === 'failed') setError(next.message);
        if (next.status === 'done') { onDone(); onRefreshHealth(); }
      } catch (e) {
        if (active) { setError(e.message); setJob(null); }
      }
    }, 900);
    return () => { active = false; clearTimeout(timer); };
  }, [job, busy, onDone, onRefreshHealth]);

  function resetResult() {
    setJob(null);
    setError('');
  }

  function update(text) {
    setDrafts({ ...drafts, [key]: text });
    resetResult();
  }

  function editField(name, value) {
    base[name] = value;
    update(JSON.stringify(config, null, 2));
  }

  async function run() {
    setError('');
    try {
      const payload = JSON.parse(draft);
      setJob({ status: 'running', message: 'Đang đọc JSON…', progress: 0 });
      setJob(await api.museRender(payload));
    } catch (e) {
      setJob(null);
      setError(e instanceof SyntaxError ? 'Kiểm tra cú pháp JSON. ' + e.message : e.message);
    }
  }

  return (
    <div className="mx-auto max-w-6xl">
      <div className="flex flex-wrap justify-between items-end mb-5 gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold tracking-tight">Kịch bản Muse AI</h1>
          <p className="text-zinc-400 text-sm mt-1">Chạy thử JSON trên máy. Video và bản quét chỉ lưu cục bộ.</p>
        </div>
        <span className="text-xs text-zinc-400">Reddit · {health?.reddit_logged_in ? 'Đã lưu phiên' : 'Chế độ khách'}</span>
      </div>
      <div className="grid lg:grid-cols-[1fr_350px] gap-6 items-start">
        <section className="min-w-0">
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-3 xl:grid-cols-4 gap-1.5 mb-4">
            {formats.map(([id, title], i) => {
              const Icon = {chess_replay: Crown, quiz: Brain, reddit_login: LogIn}[id] ?? (id.startsWith('reddit') || id.startsWith('threads') ? MessagesSquare : ChartBar);
              const color = {chess_replay: 'text-lime-300', quiz: 'text-amber-300'}[id] ?? (id.startsWith('reddit') ? 'text-orange-400' : 'text-blue-400');
              return <button type="button" key={id} disabled={busy} aria-pressed={selected === i}
                onClick={() => { setSelected(i); resetResult(); }}
                className="flex items-center gap-2 py-2 px-2.5 text-xs font-semibold text-zinc-400 hover:text-white aria-pressed:bg-white/10 aria-pressed:text-white rounded-lg">
                <Icon size={16} className={color + ' shrink-0'}/>{title}
              </button>;
            })}
          </div>
          {format === 'chess_replay' && <fieldset disabled={busy} className="mb-4 flex flex-wrap items-center gap-3 text-sm">
            <label htmlFor="chess-example" className="text-zinc-400">Ván mẫu</label>
            <select id="chess-example" value={chessExample} className="bg-zinc-900 rounded-lg px-3 py-2"
              onChange={e => { setChessExample(e.target.value); resetResult(); }}>
              <option value="chess_analyze">Nhịp 1 · Phân tích Stockfish (JSON)</option>
              <option value="chess_replay">Nhịp 2 · Khai cuộc & Chiếu hết sau 4 nước</option>
              <option value="chess_brilliant">Nhịp 2 · Thí hậu Brilliant + Đếm ngược dừng video</option>
            </select>
          </fieldset>}
          <div className="overflow-hidden rounded-2xl bg-[#101014] border border-white/10">
            <div className="px-4 py-3 bg-white/[.035] flex justify-between text-xs text-zinc-400">
              <span className="font-mono flex gap-2 items-center"><FileJson size={16}/>{key}.json</span>
              <button type="button" disabled={busy} className="inline-flex gap-2 items-center hover:text-white"
                onClick={() => update(examples[key])}><RotateCcw size={14}/>Khôi phục mẫu</button>
            </div>
            <textarea aria-label="JSON Muse AI" className="block w-full resize-y h-[48vh] min-h-72 p-5 text-[13px] font-mono leading-6 text-blue-100 outline-none focus:ring-1 focus:ring-inset focus:ring-blue-400/70"
              readOnly={busy} value={draft} onChange={e => update(e.target.value)} spellCheck={false}/>
          </div>
          {chess && <fieldset disabled={busy} className="mt-4 flex flex-wrap gap-3 items-center text-sm">
            <label htmlFor="chess-style" className="text-zinc-400">Theme</label>
            <select id="chess-style" className="bg-zinc-900 rounded-lg px-3 py-2" value={base.style_preset || 'classic'}
              onChange={e => editField('style_preset', e.target.value)}>
              {Object.entries(chessPresets).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
            <label htmlFor="orientation" className="text-zinc-400">Góc nhìn</label>
            <select id="orientation" className="bg-zinc-900 rounded-lg px-3 py-2" value={base.orientation || 'white'}
              onChange={e => editField('orientation', e.target.value)}>
              <option value="white">Bên trắng</option>
              <option value="black">Bên đen</option>
            </select>
            <label htmlFor="depth" className="text-zinc-400">Stockfish</label>
            <select id="depth" className="bg-zinc-900 rounded-lg px-3 py-2"
              value={base.analysis_enabled === false ? 'off' : base.stockfish_depth ?? 14}
              onChange={e => {
                base.analysis_enabled = e.target.value !== 'off';
                if (base.analysis_enabled) base.stockfish_depth = Number(e.target.value);
                update(JSON.stringify(config, null, 2));
              }}>
              <option value="off">Tắt</option>
              {Array.from({ length: 9 }, (_, i) => i + 8).map(d => <option key={d} value={d}>Độ sâu {d}</option>)}
            </select>
            {[['show_avatars', 'Avatar kỳ thủ', true], ['show_badges', 'Biểu tượng', true], ['show_opening', 'Tên khai cuộc', true],
              ['show_move_notation', 'Ký hiệu nước đi', false], ['dramatic_brilliant', 'Hiệu ứng Brilliant', true]].map(([name, caption, def]) =>
              <label key={name} className="inline-flex items-center gap-2">
                <input type="checkbox" className="accent-lime-400" checked={base[name] ?? def}
                  onChange={e => editField(name, e.target.checked)}/>{caption}
              </label>)}
            {base.show_avatars !== false && <div className="flex flex-wrap gap-3 w-full">
              {['white', 'black'].map(side => (
                <label key={side} className="flex flex-col flex-1 gap-1 min-w-48 text-zinc-400">
                  {side === 'white' ? 'Avatar Trắng' : 'Avatar Đen'}
                  <input className="rounded-lg bg-zinc-900 px-3 py-2 text-zinc-100"
                    placeholder="auto" value={base[side + '_avatar'] ?? ''}
                    onChange={e => editField(side + '_avatar', e.target.value || undefined)}/>
                </label>
              ))}
              <p className="w-full text-xs text-zinc-400">Dùng auto, none, lichess:tên_tài_khoản, chess.com:tên_tài_khoản hoặc wikimedia:Tên kỳ thủ.</p>
            </div>}
            <p className="text-xs text-zinc-400">Ẩn nhãn từng lượt bằng <code>{'"move_labels": {"2": "none"}'}</code>. Các lượt khác vẫn được đánh giá tự động.</p>
          </fieldset>}
          {quiz && <fieldset disabled={busy} className="mt-4 flex flex-wrap gap-3 items-center text-sm">
            <label htmlFor="quiz-theme" className="text-zinc-400">Chế độ</label>
            <select id="quiz-theme" className="bg-zinc-900 rounded-lg px-3 py-2" value={base.theme_mode || 'dark'}
              onChange={e => editField('theme_mode', e.target.value)}>
              <option value="dark">Dark mode</option>
              <option value="light">Light mode</option>
            </select>
          </fieldset>}
          {base?.mode === 'data_story' && <fieldset disabled={busy} className="mt-4 flex flex-wrap gap-3 items-center text-sm">
            <label htmlFor="race-style" className="text-zinc-400">Phong cách</label>
            <select id="race-style" className="bg-zinc-900 rounded-lg px-3 py-2" value={base.style_preset || 'modern'}
              onChange={e => editField('style_preset', e.target.value)}>
              {Object.entries(racePresets).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
            <label className="inline-flex items-center gap-2">
              <input type="checkbox" className="accent-lime-400" checked={base.show_source !== false}
                onChange={e => editField('show_source', e.target.checked)}/>Hiện nguồn
            </label>
          </fieldset>}
          {(chess || quiz) && <fieldset disabled={busy} className="mt-4 flex flex-wrap gap-4 items-center text-sm">
            {(chess ? [['move_seconds', 'Mỗi lượt', 1.2, 0.4], ['hold_end', 'Giữ cuối', 2, 0]]
              : [['think_seconds', 'Suy nghĩ', 5, 1], ['reveal_seconds', 'Lời giải', 3, 0.4]]
            ).map(([name, caption, initial, min]) => <label key={name} className="flex gap-2 items-center text-zinc-400">
              {caption}
              <input className="w-24 accent-lime-400" type="range" min={min} max={name === 'hold_end' ? 15 : 30} step={chess ? "0.05" : "0.1"}
                value={base[name] ?? initial} onChange={e => editField(name, Number(e.target.value))}/>
              <span className="w-12 tabular-nums text-white">{base[name] ?? initial}s</span>
            </label>)}
          </fieldset>}
          {social && <fieldset disabled={busy} className="mt-4 flex flex-wrap gap-3 items-center text-sm">
            <label htmlFor="social-score" className="text-zinc-400">Nhạc nền</label>
            <select id="social-score" className="max-w-full bg-zinc-900 rounded-lg px-3 py-2"
              value={currentSong?.stem ?? track ?? 'random'} onChange={e => editField('bgm_track', e.target.value)}>
              <option value="random">Ngẫu nhiên</option>
              {['social', 'common'].map(group => <optgroup key={group} label={group === 'social' ? 'Threads và Reddit' : 'Thư viện chung'}>
                {socialTracks.filter(song => song.group === group).map(song =>
                  <option key={song.rel_path} value={song.stem}>
                    {song.stem === 'phan_bao_remix' ? 'Phan Bảo Remix' : song.stem.replaceAll('_', ' ')} · {song.duration}s
                  </option>)}
              </optgroup>)}
              {track && !currentSong && !['random','none'].includes(track) && <option value={track}>{track}</option>}
              <option value="none">Tắt nhạc</option>
            </select>
            {currentSong && <audio className="h-9 w-60" aria-label="Nghe thử nhạc nền" controls preload="none" src={currentSong.url}/>}
          </fieldset>}
          {(base?.mode === 'data_story' || chess || quiz) && <div className="mt-4 flex flex-wrap gap-3 items-center text-sm">
            <label htmlFor="score" className="text-zinc-400">Nhạc nền</label>
            <select id="score" value={track || (chess ? 'chess' : quiz ? 'trivia' : 'cinematic')} disabled={busy}
              className="bg-zinc-900 rounded-lg px-3 py-2" onChange={e => editField('bgm_track', e.target.value)}>
              <option value="chess">Nhóm Chess Classic (ngẫu nhiên)</option>
              <option value="chess_pop">Nhóm Chess Pop (ngẫu nhiên)</option>
              <option value="chess_8bit">Nhóm Chess 8-Bit (ngẫu nhiên)</option>
              <option value="chess_avant">Nhóm Chess Avant (ngẫu nhiên)</option>
              <option value="trivia">Nhóm Trivia (ngẫu nhiên)</option>
              <option value="cinematic">Nhóm Cinematic (ngẫu nhiên)</option>
              {Object.entries(tracks).map(([id, [, name]]) => <option key={id} value={id}>{name}</option>)}
              {track && ![...Object.keys(tracks), 'none', 'cinematic', 'chess', 'chess_pop', 'chess_8bit', 'chess_avant', 'trivia'].includes(track) && <option>{track}</option>}
              <option value="none">Tắt nhạc</option>
            </select>
            {Object.hasOwn(tracks, track) && <audio className="h-9 w-60" aria-label="Nghe thử nhạc nền" controls
              preload="none" src={'/media/assets/bgm/' + tracks[track][0] + '/' + track + '.mp3'} />}
          </div>}
          {error && <p role="alert" className="whitespace-pre-wrap break-words mt-3 text-rose-300 text-sm">{error}</p>}
          <div className="mt-5 flex flex-wrap gap-5 items-center justify-between">
            <p className="text-zinc-400 text-xs leading-5 max-w-sm">{hint}</p>
            <button type="button" disabled={busy || !draft} onClick={run}
              className="inline-flex gap-2 items-center bg-[#C4F82A] text-zinc-950 rounded-xl py-3 px-6 font-bold text-sm disabled:opacity-60">
              {busy ? <Loader2 size={18} className="animate-spin"/> : <Clapperboard size={18}/>}
              {busy ? job.progress+'%' : action}
            </button>
          </div>
        </section>
        <section className="mx-auto w-full max-w-[350px]">
          <div className="flex justify-between mb-3 text-xs text-zinc-400"><span>{job?.message && !error ? job.message : label}</span><span>{job?.video_url ? 'MP4' : job?.videos?.length ? 'Video đính kèm' : poster ? 'Khung hình mẫu' : 'JSON'}</span></div>
          {job?.video_url ? <video className="w-full rounded-2xl" src={job.video_url} controls playsInline /> :
            job?.videos?.length ? <div className="space-y-4">
              {job.videos.map(video => <figure key={video.id} className="rounded-xl bg-zinc-900 p-3">
                <figcaption className="flex justify-between gap-3 text-sm mb-2">
                  <span className="truncate">{video.card_type === 'op' ? 'Bài gốc' : '@'+video.username} · video {video.index}</span>
                  {video.duration && <span className="shrink-0 tabular-nums">{video.duration.toFixed(2)} s</span>}
                </figcaption>
                {video.contact_sheet ? <a href={video.contact_sheet} target="_blank" rel="noreferrer">
                  <img loading="lazy" className="w-full rounded-lg" src={video.contact_sheet} alt={'Mốc thời gian video '+video.index+' của '+video.username}/>
                </a> : <p className="text-xs text-zinc-400">{video.preview_error || 'Đã tắt xem trước.'}</p>}
                <p className="mt-2 text-xs text-zinc-400 break-all">{video.permalink}</p>
              </figure>)}
            </div> : poster ? <img className="w-full rounded-2xl" src={'/muse/'+poster+'.jpg'} alt={'Khung hình mẫu '+label}/> :
              <div className="rounded-2xl p-6 border border-white/10 text-sm text-zinc-300 leading-7">
                <FileJson className="mb-4 text-orange-400" size={32}/>
                {login
                  ? 'Reddit xác nhận phiên trong trình duyệt. Tệp kết quả chỉ báo trạng thái đăng nhập.'
                  : dataFetch
                    ? 'Kéo dữ liệu thật từ FRED, SSI FastConnect, IMF, World Bank hoặc Vnstock và trả về manifest.json kèm bản nháp draft_data_story để Muse biên tập.'
                    : chessAnalyze
                    ? 'Chạy Stockfish và sách khai cuộc, trả về JSON từng nước đi và gợi ý dừng để biên tập viên tự chọn pauses trước khi xuất MP4.'
                    : base?.mode === 'storyboard'
                    ? 'Thẻ bài và lời đọc xuất hiện trước. Ảnh và video phát theo thứ tự trong media của từng thẻ.'
                    : 'Tệp kết quả chứa bài gốc, bình luận, liên kết và các video tìm thấy.'}
              </div>}
          {busy && <progress aria-label="Tiến độ" className="w-full accent-lime-400 h-1.5" value={job.progress} max="100"/>}
          {job?.manifest_url && <div className="flex gap-5 mt-4 text-sm">
            {job.filename && <a className="text-lime-300 flex items-center gap-1" href={'/api/outputs/download/'+job.filename}><Download size={16}/>Tải MP4</a>}
            <a href={job.manifest_url} download="manifest.json" className="flex items-center gap-1"><Download size={16}/>Tải JSON</a>
          </div>}
        </section>
      </div>
    </div>
  );
}
