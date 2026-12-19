import { useEffect, useRef, useState } from 'react';
import {
  Blocks,
  MessagesSquare,
  Moon,
  Sun,
  Clapperboard,
  RefreshCw,
  Plus,
  ExternalLink,
  Unplug,
  Settings2,
  LogOut,
  Lock,
} from 'lucide-react';
import { siTiktok } from 'simple-icons';
import '@fontsource/be-vietnam-pro/400.css';
import '@fontsource/be-vietnam-pro/500.css';
import '@fontsource/be-vietnam-pro/600.css';
import '@fontsource/be-vietnam-pro/700.css';
import './dashboard.css';
import { Modal } from './Modal';
import TikTok from './TikTok';
import Office from './Office';
import Chat from './Chat';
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
          <span className="brand">Su Studio</span>
          <button
            className="icon"
            type="button"
            title={dark ? 'Chế độ sáng' : 'Chế độ tối'}
            aria-label={dark ? 'Chế độ sáng' : 'Chế độ tối'}
            onClick={toggleTheme}
          >
            {dark ? <Sun /> : <Moon />}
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
            <Lock />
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
            <Unplug />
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
            Tiếp tục với TikTok <ExternalLink />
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

export default function Dashboard() {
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
  const [data, setData] = useState();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [modal, setModal] = useState(false);
  const running = useRef(false);
  const revision = useRef(null);
  const pendingReads = useRef(new Set());
  const applyPendingReads = (payload) => {
    if (!payload?.reports || !pendingReads.current.size) return payload;
    return {
      ...payload,
      reports: payload.reports.map((r) =>
        pendingReads.current.has(r._meta.path + '::' + r._meta.sha)
          ? { ...r, _meta: { ...r._meta, read: true } }
          : r,
      ),
    };
  };
  useEffect(() => watchAuth((u) => setUser(u || null)), []);
  async function run(fn, quiet = false) {
    if (running.current) return;
    running.current = true;
    if (!quiet) setBusy(true);
    try {
      const result = await fn();
      if (result) {
        revision.current = result.revision;
        setData(applyPendingReads(result));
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
    const key = path + '::' + sha;
    if (pendingReads.current.has(key)) return;
    pendingReads.current.add(key);
    setData((prev) =>
      prev
        ? {
            ...prev,
            reports: prev.reports.map((r) =>
              r._meta.path === path && r._meta.sha === sha ? { ...r, _meta: { ...r._meta, read: true } } : r,
            ),
          }
        : prev,
    );
    try {
      const result = await request('/reports/read', 'POST', { path, sha });
      pendingReads.current.delete(key);
      if (result) {
        revision.current = result.revision;
        setData(applyPendingReads(result));
      }
    } catch (e) {
      pendingReads.current.delete(key);
      setError(e.message);
    }
  }
  async function markReadBatch(items = []) {
    const targets = items.length
      ? items
      : (data?.reports || []).filter((r) => !r._meta.read).map((r) => ({ path: r._meta.path, sha: r._meta.sha }));
    if (!targets.length) return;
    const keys = targets.map((t) => t.path + '::' + t.sha);
    keys.forEach((k) => pendingReads.current.add(k));
    const keySet = new Set(keys);
    setData((prev) =>
      prev
        ? {
            ...prev,
            reports: prev.reports.map((r) =>
              keySet.has(r._meta.path + '::' + r._meta.sha) ? { ...r, _meta: { ...r._meta, read: true } } : r,
            ),
          }
        : prev,
    );
    try {
      const result = await request('/reports/read-batch', 'POST', { items });
      keys.forEach((k) => pendingReads.current.delete(k));
      if (result) {
        revision.current = result.revision;
        setData(applyPendingReads(result));
      }
    } catch (e) {
      keys.forEach((k) => pendingReads.current.delete(k));
      setError(e.message);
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
    run(async () => {
      const result = await request();
      if (outcome === '#tiktok-denied' || outcome === '#tiktok-failed') {
        setData(result);
        throw Error(
          outcome === '#tiktok-denied'
            ? 'Bạn chưa cấp quyền TikTok.'
            : 'Kết nối thất bại. Kiểm tra Client key, secret, ba quyền và Redirect URI rồi thử lại.',
        );
      }
      return result;
    });
    const poll = setInterval(() => {
      if (!document.hidden) run(() => request('', 'GET', undefined, revision.current), true);
    }, 30000);
    return () => {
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
            Su Studio
          </a>
          <nav>
            <a href="#channels" aria-current={!office && !chat && 'page'}>
              <svg viewBox="0 0 24 24" fill="currentColor">
                <path d={siTiktok.path} />
              </svg>
              TikTok
            </a>
            <a href="#office" aria-current={office && 'page'}>
              <Blocks />
              Office
            </a>
            <a href="#chat" aria-current={chat && 'page'}>
              <MessagesSquare />
              Chat
            </a>
          </nav>
          <div className="utilities">
            <button
              className="icon"
              title={dark ? 'Chế độ sáng' : 'Chế độ tối'}
              aria-label={dark ? 'Chế độ sáng' : 'Chế độ tối'}
              onClick={toggleTheme}
            >
              {dark ? <Sun /> : <Moon />}
            </button>
            {authEnabled && (
              <button
                className="icon"
                title="Đăng xuất"
                aria-label="Đăng xuất"
                onClick={() => signOutUser()}
              >
                <LogOut />
              </button>
            )}
            <a href="/" className="studio">
              <Clapperboard />
              Phòng dựng
            </a>
          </div>
        </div>
      </header>
      {chat ? (
        <Chat request={request} dark={dark} />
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
                    <RefreshCw className={busy ? 'spin' : ''} />
                    {office && data.managed ? 'Làm mới' : 'Đồng bộ'}
                  </button>
                )}
                {!office && (
                  <button className="btn primary" onClick={() => setModal(true)}>
                    {demo ? <Plus /> : <Settings2 />}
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
              data={data}
              busy={busy}
              save={(id, profile) => run(() => request('/staff/' + id, 'PUT', profile))}
              markRead={markRead}
              markReadBatch={markReadBatch}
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
