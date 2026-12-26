import { useEffect, useRef, useState } from 'react';
import {
  IconContext,
  BuildingsIcon,
  ChatCircleDotsIcon,
  MoonIcon,
  SunIcon,
  FilmSlateIcon,
  ArrowsClockwiseIcon,
  PlusIcon,
  ArrowSquareOutIcon,
  PlugsIcon,
  SlidersHorizontalIcon,
  SignOutIcon,
  LockIcon,
  VideoCameraIcon,
} from '@phosphor-icons/react';
import { siTiktok } from 'simple-icons';
import '@fontsource/nunito/500.css';
import '@fontsource/nunito/600.css';
import '@fontsource/nunito/700.css';
import '@fontsource/nunito/800.css';
import '@fontsource/nunito/900.css';
import './dashboard.css';
import './neobrutalism.css';
import { Modal } from './Modal';
import TikTok from './TikTok';
import Office from './Office';
import Chat from './Chat';
import Douyin from './Douyin';
import { vnDate } from './analytics';
import { authEnabled, getToken, signIn, signOutUser, watchAuth } from './auth';

async function request(path = '', method = 'GET', body, revision) {
  const token = await getToken();
  const multipart = body instanceof FormData;
  const res = await fetch('/api/dashboard' + path, {
    method,
    headers: {
      ...(revision && { 'If-None-Match': revision }),
      'X-Su-Dashboard': '1',
      ...(!multipart && { 'Content-Type': 'application/json' }),
      ...(token && { Authorization: 'Bearer ' + token }),
    },
    body: multipart ? body : body && JSON.stringify(body),
  });
  if (res.status === 304) return null;
  if (!res.headers.get('content-type')?.includes('json'))
    throw Error('Không truy cập được máy chủ dashboard.');
  const result = await res.json();
  if (!res.ok) {
    const error = Error(typeof result.detail === 'string' ? result.detail : 'Kiểm tra lại thông tin đã nhập.');
    error.retryAfter = Number(res.headers.get('Retry-After')) || 0;
    throw error;
  }
  return { ...result, revision: res.headers.get('ETag') };
}

function LoginGate({ theme, dark, toggleTheme }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(e) {
    e.preventDefault();
    const { email, password } = Object.fromEntries(new FormData(e.currentTarget));
    setBusy(true);
    setError('');
    try {
      await signIn(String(email || ''), String(password || ''));
    } catch (err) {
      const code = err?.code || '';
      setError(
        code.includes('invalid-credential') || code.includes('wrong-password') || code.includes('user-not-found')
          ? 'Email hoặc mật khẩu không đúng.'
          : code.includes('too-many-requests')
            ? 'Thử quá nhiều lần. Vui lòng đợi ít phút.'
            : 'Không đăng nhập được. Kiểm tra Email/Password trên Firebase Console.',
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="dash login-page" data-theme={theme}>
      <div className="login-box panel">
        <div className="row">
          <span className="brand">
            <Brand />
          </span>
          <button
            className="icon"
            type="button"
            title={dark ? 'Chế độ sáng' : 'Chế độ tối'}
            aria-label={dark ? 'Chế độ sáng' : 'Chế độ tối'}
            onClick={toggleTheme}
          >
            {dark ? <SunIcon /> : <MoonIcon />}
          </button>
        </div>
        <h1>Đăng nhập</h1>
        <form onSubmit={submit}>
          <label>
            Email
            <input name="email" type="email" autoComplete="username" required />
          </label>
          <label>
            Mật khẩu
            <input name="password" type="password" autoComplete="current-password" required />
          </label>
          {error && (
            <p className="warning" role="alert">
              {error}
            </p>
          )}
          <button className="btn primary" disabled={busy}>
            <LockIcon />
            {busy ? 'Đang xác thực…' : 'Đăng nhập'}
          </button>
        </form>
      </div>
    </div>
  );
}

function Connections({ data, run, close, busy, error }) {
  const [edit, setEdit] = useState(false);
  return (
    <Modal title="Kết nối TikTok" close={close}>
      {data.accounts.map((a) => (
        <div key={a.id} className="row connection">
          <span>{a.name || 'Kênh chưa cập nhật'}</span>
          <button
            className="btn"
            disabled={busy}
            onClick={() => {
              if (confirm('Thu hồi quyền và xóa lịch sử kênh này khỏi dashboard?'))
                run(async () => {
                  await request('/tiktok/' + encodeURIComponent(a.id), 'DELETE');
                  return request();
                });
            }}
          >
            <PlugsIcon />
            Ngắt kết nối
          </button>
        </div>
      ))}
      {error && (
        <p className="warning" role="alert">
          {error}
        </p>
      )}
      {data.managed && !data.configured ? (
        <p>Hãy cấu hình TikTok trong biến môi trường Vercel.</p>
      ) : data.configured && !edit ? (
        <>
          <p>
            Đăng nhập đúng tài khoản TikTok trước khi cấp quyền. Lặp lại cho từng kênh. Kết nối lại cùng tài
            khoản sẽ giữ lịch sử.
          </p>
          <button
            className="btn primary"
            disabled={busy}
            onClick={() =>
              run(async () => {
                location.assign((await request('/tiktok/start', 'POST')).url);
              })
            }
          >
            Tiếp tục với TikTok <ArrowSquareOutIcon />
          </button>
          {!data.managed && (
            <button className="btn" onClick={() => setEdit(true)}>
              Sửa cấu hình ứng dụng
            </button>
          )}
        </>
      ) : (
        <>
          <ol>
            <li>
              Tạo ứng dụng <b>Web</b> (hoặc <b>Desktop</b> nếu chạy cục bộ) trên{' '}
              <a href="https://developers.tiktok.com/apps/" target="_blank" rel="noreferrer">
                TikTok for Developers
              </a>
              . Chọn Sandbox, bật Login Kit và Display API.
            </li>
            <li>
              Thêm <code>user.info.basic</code>, <code>user.info.stats</code> và <code>video.list</code>.
              Đăng ký Redirect URI sau trong Login Kit.
            </li>
          </ol>
          <code>{location.origin}/dashboard/tiktok/callback/</code>
          <p>
            Thêm các tài khoản vào Target users, lưu cấu hình và nhập Client key / secret của Sandbox.
          </p>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const body = Object.fromEntries(new FormData(e.currentTarget));
              if (await run(() => request('/tiktok/app', 'PUT', body))) setEdit(false);
            }}
          >
            <label>
              Client key
              <input name="key" autoComplete="off" required />
            </label>
            <label>
              Client secret
              <input name="secret" type="password" autoComplete="new-password" required />
            </label>
            <button className="btn primary" disabled={busy}>
              Lưu cấu hình
            </button>
          </form>
        </>
      )}
    </Modal>
  );
}

const CACHE_KEY = 'su-dash-cache-v1';

function loadCache() {
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed?.data?.staff && Array.isArray(parsed?.data?.reports)) return parsed;
  } catch {
    /* Bỏ qua cache lỗi */
  }
  return null;
}

function saveCache(payload, rev) {
  if (!payload?.staff) return;
  try {
    localStorage.setItem(CACHE_KEY, JSON.stringify({ data: payload, revision: rev || null }));
  } catch {
    /* Vượt hạn mức localStorage thì bỏ qua */
  }
}

function clearCache() {
  try {
    localStorage.removeItem(CACHE_KEY);
  } catch {
    /* Bỏ qua */
  }
}

const preloadScene = () => {
  import('./Scene').catch(() => {});
};

const reportKey = ({ _meta }) => _meta.path + '::' + _meta.sha;

// A slow poll or another read response must not undo a confirmed read of the same revision.
function applyReads(payload, keys) {
  if (!payload?.reports || !keys.size) return payload;
  return {
    ...payload,
    reports: payload.reports.map((r) =>
      !r._meta.read && keys.has(reportKey(r)) ? { ...r, _meta: { ...r._meta, read: true } } : r,
    ),
  };
}

function confirmedReads(payload) {
  return new Set(payload?.reports?.filter((r) => r._meta.read).map(reportKey));
}

function Brand() {
  return (
    <>
      <img className="brand-mark" src="/muse-180.png" alt="" width="32" height="32" />
      Su Studio
    </>
  );
}

export default function Dashboard() {
  return (
    <IconContext.Provider value={{ weight: 'bold' }}>
      <DashboardContent />
    </IconContext.Provider>
  );
}

function DashboardContent() {
  const [theme, setTheme] = useState(
    () =>
      localStorage.getItem('su-theme') ||
      (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'),
  );
  const dark = theme === 'dark';
  const toggleTheme = () => {
    const next = dark ? 'light' : 'dark';
    localStorage.setItem('su-theme', next);
    setTheme(next);
  };
  const [user, setUser] = useState(undefined);
  const [page, setPage] = useState(location.hash);
  const office = page === '#office';
  const chat = page === '#chat';
  const douyin = page === '#douyin';
  const initialCache = useRef(loadCache());
  const [data, setData] = useState(() => initialCache.current?.data);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [modal, setModal] = useState(false);
  const running = useRef(false);
  const revision = useRef(initialCache.current?.revision || null);
  const [pendingReads, setPendingReads] = useState(() => new Set());
  useEffect(
    () =>
      watchAuth((u) => {
        if (!u) {
          clearCache();
          setData(undefined);
          revision.current = null;
        }
        setUser(u || null);
      }),
    [],
  );
  async function run(fn, quiet = false) {
    if (running.current) return;
    running.current = true;
    if (!quiet) setBusy(true);
    try {
      const result = await fn();
      if (result) {
        revision.current = result.revision;
        setData((prev) => {
          const next = applyReads(result, confirmedReads(prev));
          saveCache(next, result.revision);
          return next;
        });
      }
      if (!quiet) setError('');
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  async function markRead(path, sha) {
    const keys = path
      ? [path + '::' + sha]
      : data.reports.filter((r) => !r._meta.read).map(reportKey);
    const targets = keys.filter((key) => !pendingReads.has(key));
    if (!targets.length) return;
    setPendingReads((prev) => new Set([...prev, ...targets]));
    try {
      const result = path
        ? await request('/reports/read', 'POST', { path, sha })
        : await request('/reports/read-batch', 'POST', { items: [] });
      if (result?.revision) revision.current = result.revision;
      const confirmed = result?.reports ? confirmedReads(result) : new Set(targets);
      setData((prev) => {
        const next = applyReads(prev, confirmed);
        saveCache(next, revision.current);
        return next;
      });
      setError('');
    } catch (e) {
      setError(e.message);
    } finally {
      setPendingReads((prev) => {
        const remaining = new Set(prev);
        targets.forEach((key) => remaining.delete(key));
        return remaining;
      });
    }
  }
  useEffect(() => {
    document.title = 'Su Studio · Dashboard';
    if (!user) return;
    const switchPage = () => {
      setPage(location.hash);
      setModal(false);
    };
    addEventListener('hashchange', switchPage);
    const outcome = location.hash;
    if (outcome.startsWith('#tiktok-')) history.replaceState(null, '', '/dashboard');
    const hasWarmCache = Boolean(revision.current && data);
    run(async () => {
      const result = await request('', 'GET', undefined, hasWarmCache ? revision.current : undefined);
      if (outcome === '#tiktok-denied' || outcome === '#tiktok-failed') {
        if (result) setData(result);
        throw Error(
          outcome === '#tiktok-denied'
            ? 'Bạn chưa cấp quyền TikTok.'
            : 'Kết nối thất bại. Kiểm tra Client key, secret, ba quyền và Redirect URI rồi thử lại.',
        );
      }
      return result;
    }, hasWarmCache);
    // Tải trước ngầm Office 3D (Three.js) khi trình duyệt rảnh để chuyển tab tức thì.
    const idleTimer = setTimeout(preloadScene, 700);
    const poll = setInterval(() => {
      if (!document.hidden) run(() => request('', 'GET', undefined, revision.current), true);
    }, 30000);
    return () => {
      clearTimeout(idleTimer);
      clearInterval(poll);
      removeEventListener('hashchange', switchPage);
    };
  }, [user]);
  if (user === undefined)
    return (
      <div className="dash login-page" data-theme={theme}>
        <p>Đang kiểm tra đăng nhập…</p>
      </div>
    );
  if (!user) return <LoginGate theme={theme} dark={dark} toggleTheme={toggleTheme} />;
  const demo = !data?.accounts.length;
  const github = data?.github;
  const updated = office ? github?.updated : Math.min(...(data?.accounts.map((a) => a.updated) || [0]));
  return (
    <div className="dash" data-theme={theme}>
      <header>
        <div className="wrap row">
          <a className="brand" href="/">
            <Brand />
          </a>
          <nav>
            <a href="#channels" aria-current={!office && !chat && !douyin && 'page'}>
              <svg viewBox="0 0 24 24" fill="currentColor">
                <path d={siTiktok.path} />
              </svg>
              TikTok
            </a>
            <a
              href="#office"
              aria-current={office && 'page'}
              onMouseEnter={preloadScene}
              onFocus={preloadScene}
            >
              <BuildingsIcon weight="fill" />
              Office
            </a>
            <a href="#chat" aria-current={chat && 'page'}>
              <ChatCircleDotsIcon weight="fill" />
              Chat
            </a>
            <a href="#douyin" aria-current={douyin && 'page'}>
              <VideoCameraIcon weight="fill" />
              Kho Douyin
            </a>
          </nav>
          <div className="utilities">
            <button
              className="icon"
              title={dark ? 'Chế độ sáng' : 'Chế độ tối'}
              aria-label={dark ? 'Chế độ sáng' : 'Chế độ tối'}
              onClick={toggleTheme}
            >
              {dark ? <SunIcon /> : <MoonIcon />}
            </button>
            {authEnabled && (
              <button
                className="icon"
                title="Đăng xuất"
                aria-label="Đăng xuất"
                onClick={() => {
                  clearCache();
                  signOutUser();
                }}
              >
                <SignOutIcon />
              </button>
            )}
            <a href="/" className="studio">
              <FilmSlateIcon />
              Phòng dựng
            </a>
          </div>
        </div>
      </header>
      {chat ? (
        <Chat request={request} />
      ) : douyin ? (
        <main className="wrap">
          <Douyin request={request} />
        </main>
      ) : (
        <main className="wrap">
          <div className="heading row">
            <div>
              <h1>
                {office ? 'Office' : 'Tổng quan TikTok'}
                {!office && data && demo && <span className="sample">Dữ liệu mẫu</span>}
              </h1>
              {data && (office || !demo) && (
                <p>
                  {(office ? '5 Muse' : data.accounts.length + ' kênh') +
                    ' · ' +
                    (updated ? 'Cập nhật lúc ' + vnDate(updated * 1000, true) : 'Chờ cập nhật')}
                </p>
              )}
            </div>
            {data && (
              <div className="actions">
                {(office || !demo) && (
                  <button
                    className="btn"
                    disabled={busy}
                    onClick={() => run(() => request('/sync/' + (office ? 'github' : 'tiktok'), 'POST'))}
                  >
                    <ArrowsClockwiseIcon className={busy ? 'spin' : ''} />
                    {office && data.managed ? 'Làm mới' : 'Đồng bộ'}
                  </button>
                )}
                {!office && (
                  <button className="btn primary" onClick={() => setModal(true)}>
                    {demo ? <PlusIcon /> : <SlidersHorizontalIcon />}
                    {demo ? 'Kết nối TikTok' : 'Quản lý kênh'}
                  </button>
                )}
              </div>
            )}
          </div>
          {error && (
            <p role="alert" className="warning">
              {error} <button onClick={() => run(() => request())}>Tải lại</button>
            </p>
          )}
          {!data ? (
            !error && <p>Đang tải dữ liệu…</p>
          ) : office ? (
            <Office
              dark={dark}
              data={applyReads(data, pendingReads)}
              busy={busy}
              save={(id, profile) => run(() => request('/staff/' + id, 'PUT', profile))}
              markRead={markRead}
              markAllRead={() => markRead()}
            />
          ) : (
            <>
              <TikTok data={data} />
              {modal && (
                <Connections error={error} data={data} run={run} busy={busy} close={() => setModal(false)} />
              )}
            </>
          )}
        </main>
      )}
    </div>
  );
}
