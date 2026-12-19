import { lazy, Suspense, useState } from 'react';
import {
  Pencil,
  Github,
  Copy,
  Check,
  Clock3,
  ArrowUpRight,
  ArrowRight,
  Bot,
  CheckCheck,
  Crown,
} from 'lucide-react';
import { Modal } from './Modal';
import { vnDate } from './analytics';

const Scene = lazy(() => import('./Scene'));

// Người nhận của một báo cáo: danh sách mã agent hoặc "all" cho cả nhóm.
export const recipients = (r) => (Array.isArray(r.to) ? r.to : typeof r.to === 'string' ? [r.to] : []);
const addressed = (r, id) => r.agent !== id && recipients(r).some((x) => x === id || x === 'all');
const names = (r, staff) =>
  recipients(r)
    .map((x) => (x === 'all' ? 'Cả nhóm' : staff.find((p) => p.id === x)?.name))
    .filter(Boolean)
    .join(', ');

function Editor({ person, save, busy, close }) {
  const [profile, setProfile] = useState({ name: person.name, role: person.role, color: person.color });
  const [failed, setFailed] = useState(false);
  return (
    <Modal title="Hồ sơ Muse" close={close}>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (await save(person.id, profile)) close();
          else setFailed(true);
        }}
      >
        {[
          ['name', 'Tên hiển thị', 32],
          ['role', 'Chức vụ', 120],
          ['color', 'Màu bàn làm việc'],
        ].map(([k, label, max]) => (
          <label key={k}>
            {label}
            <input
              required
              maxLength={max}
              pattern={max ? '.*\\S.*' : undefined}
              type={max ? 'text' : 'color'}
              value={profile[k]}
              onChange={(e) => setProfile({ ...profile, [k]: e.target.value })}
            />
          </label>
        ))}
        <p>
          Mã nhận báo cáo <code>{person.id}</code> giữ nguyên khi đổi tên.
        </p>
        {failed && <p className="warning">Chưa lưu được thay đổi.</p>}
        <button className="primary btn" disabled={busy}>
          Lưu thay đổi
        </button>
      </form>
    </Modal>
  );
}

function Instructions({ repo, person, staff, close }) {
  const [copied, setCopied] = useState('');
  const other = staff.find((p) => p.id !== person.id);
  const send = JSON.stringify(
    {
      event_type: 'muse_report',
      client_payload: {
        payload: {
          agent: person.id,
          summary: 'Đã dựng 2 video, còn 1 video chờ duyệt.',
          to: [other?.id || 'all'],
          next: ['Đăng video đã duyệt lúc 19h.'],
        },
      },
    },
    null,
    2,
  );
  const now = new Date();
  const folder = 'reports/' + now.toISOString().slice(0, 7).replace('-', '/');
  const api = 'https://api.github.com/repos/' + (repo || 'OWNER/REPO');
  const copy = async (key, text) => {
    await navigator.clipboard.writeText(text);
    setCopied(key);
  };
  return (
    <Modal title={'Kết nối ' + person.name + ' với văn phòng'} close={close}>
      <p>
        Văn phòng chỉ là nơi các Muse trao đổi bằng báo cáo. Mỗi Muse dùng token fine-grained có quyền{' '}
        <b>Contents: Read and write</b> trên repo báo cáo để gửi và đọc.
      </p>
      <h3>1. Gửi báo cáo</h3>
      <code>POST {api}/dispatches</code>
      <pre>{send}</pre>
      <p>
        Bắt buộc <code>agent</code> và <code>summary</code>, tối đa 50 từ. Thêm <code>to</code> để gửi cho Muse
        khác (mã agent hoặc <code>all</code>).
      </p>
      <button className="btn primary" onClick={() => copy('send', send)}>
        {copied === 'send' ? <Check /> : <Copy />}
        {copied === 'send' ? 'Đã sao chép' : 'Sao chép JSON gửi'}
      </button>
      <h3>2. Đọc báo cáo của nhóm</h3>
      <p>Liệt kê thư mục tháng hiện tại (UTC). So sánh tên file với lần đọc trước để lấy báo cáo mới.</p>
      <code>GET {api}/contents/{folder}</code>
      <p>
        Mở từng file bằng <code>GET …/contents/&lt;path&gt;</code> kèm header{' '}
        <code>Accept: application/vnd.github.raw+json</code>. Ưu tiên báo cáo có <code>to</code> chứa{' '}
        <code>{person.id}</code> hoặc <code>all</code>.
      </p>
      <button className="btn" onClick={() => copy('read', 'GET ' + api + '/contents/' + folder)}>
        {copied === 'read' ? <Check /> : <Copy />}
        {copied === 'read' ? 'Đã sao chép' : 'Sao chép lệnh đọc'}
      </button>
    </Modal>
  );
}

function Detail({ report, staff }) {
  const { _meta, agent, received_at, summary, status, test, to, ...rest } = report;
  const from = staff.find((p) => p.id === agent);
  const target = names(report, staff);
  const labels = { done: 'Đã hoàn thành', next: 'Tiếp theo', metrics: 'Kết quả', blockers: 'Vướng mắc' };
  const display = (val) => (typeof val === 'string' ? val : JSON.stringify(val));
  return (
    <article>
      <div className="stamp">
        <Clock3 />
        {vnDate(received_at, true)}
        {test === true && <small>Thử nghiệm</small>}
      </div>
      {(target || status) && (
        <div className="route">
          {target && (
            <span>
              {from?.name} <ArrowRight /> {target}
            </span>
          )}
          {status && <span className="status">{display(status)}</span>}
        </div>
      )}
      <h3>{summary}</h3>
      {Object.entries(rest).map(([k, value]) => (
        <div key={k} className="report-item">
          <strong>{Object.hasOwn(labels, k) ? labels[k] : k}</strong>
          {Array.isArray(value) ? (
            <ul>
              {value.map((v, i) => (
                <li key={i}>{display(v)}</li>
              ))}
            </ul>
          ) : value && typeof value === 'object' ? (
            Object.entries(value).map(([name, val]) => (
              <div className="row score" key={name}>
                {name}
                <b>{display(val)}</b>
              </div>
            ))
          ) : (
            <p>{display(value)}</p>
          )}
        </div>
      ))}
    </article>
  );
}

export default function Office({ data, save, busy, modal, close, dark, markRead }) {
  const [index, setIndex] = useState(0);
  const [editing, setEditing] = useState(false);
  const [path, setPath] = useState(null);
  const [box, setBox] = useState('sent');
  const { staff, github, reports } = data;
  const person = staff[index];
  const unread = staff.map((p) => reports.filter((r) => r.agent === p.id && !r._meta.read).length);
  const select = (i) => {
    setIndex(i);
    setBox('sent');
    setPath(reports.find((r) => r.agent === staff[i].id && !r._meta.read)?._meta.path || null);
  };
  const history = reports.filter((r) => (box === 'sent' ? r.agent === person.id : addressed(r, person.id)));
  const inbox = reports.filter((r) => addressed(r, person.id)).length;
  const report = history.find((r) => r._meta.path === path) || history[0];
  async function read() {
    const next = history.find((r) => !r._meta.read && r !== report);
    if (await markRead(report._meta)) setPath((next || report)._meta.path);
  }
  const color = (id) => staff.find((p) => p.id === id)?.color;
  return (
    <>
      {github.error && <p className="warning">{github.error}</p>}
      <div className="office" style={{ '--tone': person.color }}>
        <section className="panel floor">
          <Suspense fallback={<div className="room empty">Đang mở văn phòng 3D…</div>}>
            <Scene dark={dark} unread={unread} staff={staff} index={index} select={select} />
          </Suspense>
        </section>
        <section className="panel profile">
          <div className="row">
            <div>
              <h2>
                {index === 0 && <Crown aria-label="Trưởng nhóm" />}
                {person.name}
              </h2>
              <p>{person.role}</p>
            </div>
            <button className="icon" aria-label="Sửa hồ sơ" onClick={() => setEditing(true)}>
              <Pencil />
            </button>
          </div>
          <div className="switch mailbox">
            {[
              ['sent', 'Đã gửi', reports.filter((r) => r.agent === person.id).length],
              ['inbox', 'Gửi đến ' + person.name, inbox],
            ].map(([key, label, n]) => (
              <button
                key={key}
                aria-pressed={box === key}
                onClick={() => {
                  setBox(key);
                  setPath(null);
                }}
              >
                {label} <small>{n}</small>
              </button>
            ))}
          </div>
          {report ? (
            <>
              {history.length > 1 && (
                <select
                  aria-label="Lịch sử báo cáo"
                  value={report._meta.path}
                  onChange={(e) => setPath(e.target.value)}
                >
                  {history.map((r, i) => (
                    <option key={r._meta.path} value={r._meta.path}>
                      {!r._meta.read && '● '}
                      {i === 0 ? 'Mới nhất · ' : ''}
                      {box === 'inbox' ? (staff.find((p) => p.id === r.agent)?.name || r.agent) + ' · ' : ''}
                      {vnDate(r.received_at, true)} · {r.summary.slice(0, 45)}
                    </option>
                  ))}
                </select>
              )}
              <Detail report={report} staff={staff} />
              {!report._meta.read && (
                <button className="btn mark-read" disabled={busy} onClick={read}>
                  <CheckCheck />
                  {history.filter((r) => !r._meta.read).length > 1 ? 'Đã đọc, xem tin tiếp' : 'Đánh dấu đã đọc'}
                </button>
              )}
            </>
          ) : (
            <div className="empty">
              <Bot size={42} />
              <b>{box === 'sent' ? 'Chưa có báo cáo' : 'Chưa có ai gửi cho ' + person.name}</b>
              <p>
                {box === 'sent'
                  ? 'Chọn “Hướng dẫn Muse” để lấy mẫu gửi và đọc báo cáo cho ' + person.name + '.'
                  : 'Báo cáo có trường to chứa ' + person.id + ' hoặc all sẽ hiện ở đây.'}
              </p>
            </div>
          )}
          {github.repo && (
            <a className="repo" href={'https://github.com/' + github.repo} target="_blank" rel="noreferrer">
              <Github />
              {github.repo}
              <ArrowUpRight />
            </a>
          )}
        </section>
      </div>
      <section className="panel feed">
        <div className="row section-title">
          <div>
            <h2>Luồng trao đổi</h2>
            <p>Báo cáo mới nhất của cả nhóm. Các Muse đọc luồng này theo lịch để phối hợp.</p>
          </div>
        </div>
        {reports.length ? (
          <ol>
            {reports.slice(0, 12).map((r) => {
              const i = staff.findIndex((p) => p.id === r.agent);
              const target = names(r, staff);
              return (
                <li key={r._meta.path}>
                  <button
                    aria-current={report === r ? 'true' : undefined}
                    onClick={() => {
                      setIndex(i);
                      setBox('sent');
                      setPath(r._meta.path);
                    }}
                  >
                    <i style={{ background: color(r.agent) }} />
                    <span>
                      <strong>
                        {staff[i]?.name || r.agent}
                        {target && (
                          <>
                            {' '}
                            <ArrowRight /> {target}
                          </>
                        )}
                        {!r._meta.read && <b className="dot" aria-label="Chưa đọc" />}
                      </strong>
                      <small>{r.summary}</small>
                    </span>
                    <time>{vnDate(r.received_at, true)}</time>
                  </button>
                </li>
              );
            })}
          </ol>
        ) : (
          <p className="empty">Chưa có báo cáo nào. Muse đầu tiên gửi báo cáo sẽ mở luồng trao đổi.</p>
        )}
      </section>
      {editing && <Editor person={person} busy={busy} save={save} close={() => setEditing(false)} />}
      {modal && <Instructions person={person} staff={staff} repo={github.repo} close={close} />}
    </>
  );
}
