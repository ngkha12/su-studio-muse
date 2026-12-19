import { lazy, Suspense, useState } from 'react';
import { Pencil, Github, Clock3, ArrowUpRight, Bot, Crown, CheckCheck, CheckSquare, Square } from 'lucide-react';
import { Modal } from './Modal';
import { vnDate } from './analytics';

const Scene = lazy(() => import('./Scene'));

// Render inline Markdown an toàn (bold, italic, inline code), không dùng innerHTML.
function inline(text) {
  const parts = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g;
  let last = 0,
    m,
    key = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith('**')) parts.push(<strong key={key++}>{tok.slice(2, -2)}</strong>);
    else if (tok.startsWith('`')) parts.push(<code key={key++}>{tok.slice(1, -1)}</code>);
    else parts.push(<em key={key++}>{tok.slice(1, -1)}</em>);
    last = re.lastIndex;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

// Render Markdown đơn giản cho nội dung báo cáo của Muse (heading, danh sách, đoạn văn).
function Markdown({ text }) {
  const lines = text.replace(/\r\n/g, '\n').split('\n');
  const blocks = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i].trim();
    if (!line) {
      i++;
      continue;
    }
    const h = line.match(/^#{1,3}\s+(.+)$/);
    if (h) {
      blocks.push(<h4 key={blocks.length}>{inline(h[1])}</h4>);
      i++;
      continue;
    }
    if (/^[-*•]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        items.push(<li key={items.length}>{inline(lines[i].trim().replace(/^[-*•]\s+/, ''))}</li>);
        i++;
      }
      blocks.push(<ul key={blocks.length}>{items}</ul>);
      continue;
    }
    if (/^\d+\.\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(<li key={items.length}>{inline(lines[i].trim().replace(/^\d+\.\s+/, ''))}</li>);
        i++;
      }
      blocks.push(<ol key={blocks.length}>{items}</ol>);
      continue;
    }
    const para = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^#{1,3}\s+/.test(lines[i].trim()) &&
      !/^[-*•]\s+/.test(lines[i].trim()) &&
      !/^\d+\.\s+/.test(lines[i].trim())
    ) {
      para.push(lines[i].trim());
      i++;
    }
    blocks.push(<p key={blocks.length}>{inline(para.join(' '))}</p>);
  }
  return <div className="md">{blocks}</div>;
}

function Editor({ person, save, busy, close }) {
  const [profile, setProfile] = useState({
    name: person.name,
    role: person.role,
    code: person.code || person.id,
    color: person.color,
  });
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
          ['name', 'Tên hiển thị', 32, '.*\\S.*'],
          ['code', 'Mã nhân sự (trường agent trong JSON)', 32, '[A-Za-z0-9_-]{1,32}'],
          ['role', 'Chức vụ', 120, '.*\\S.*'],
          ['color', 'Màu bàn làm việc'],
        ].map(([k, label, max, pattern]) => (
          <label key={k}>
            {label}
            <input
              required
              maxLength={max}
              pattern={pattern}
              type={max ? 'text' : 'color'}
              value={profile[k]}
              onChange={(e) => setProfile({ ...profile, [k]: e.target.value })}
            />
          </label>
        ))}
        <p>
          Khi gửi báo cáo, Muse truyền <code>"agent": "{profile.code || person.id}"</code> (chỉ gồm chữ, số,{' '}
          <code>-</code>, <code>_</code>).
        </p>
        {failed && <p className="warning">Chưa lưu được thay đổi (kiểm tra mã nhân sự không bị trùng).</p>}
        <button className="primary btn" disabled={busy}>
          Lưu thay đổi
        </button>
      </form>
    </Modal>
  );
}

function Detail({ report, onMarkRead }) {
  const { _meta, agent, received_at, summary, content, markdown, body, status, test, to, ...rest } = report;
  const md = [content, markdown, body].find((v) => typeof v === 'string' && v.trim());
  const labels = { done: 'Đã hoàn thành', next: 'Tiếp theo', metrics: 'Kết quả', blockers: 'Vướng mắc' };
  const display = (val) => (typeof val === 'string' ? val : JSON.stringify(val));
  return (
    <article className="report-view">
      <div className="meta-bar" aria-label="Thông tin hệ thống">
        <span className="stamp">
          <Clock3 />
          {vnDate(received_at, true)}
        </span>
        <span className="meta-tag">@{agent}</span>
        {status && <span className="meta-tag accent">{display(status)}</span>}
        {test === true && <span className="meta-tag">Thử nghiệm</span>}
        {!_meta.read && onMarkRead && (
          <button
            type="button"
            className="mark-one"
            onClick={() => onMarkRead(_meta.path, _meta.sha)}
          >
            <CheckCheck />
            Đánh dấu đã đọc
          </button>
        )}
      </div>
      <div className="report-body">
        {summary && <h3>{summary}</h3>}
        {md && <Markdown text={md} />}
        {Object.entries(rest).map(([k, value]) => (
          <div key={k} className="report-section">
            <h4>{Object.hasOwn(labels, k) ? labels[k] : k}</h4>
            {Array.isArray(value) ? (
              <ul>
                {value.map((v, i) => (
                  <li key={i}>{inline(display(v))}</li>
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
              <p>{inline(display(value))}</p>
            )}
          </div>
        ))}
      </div>
    </article>
  );
}

const owns = (person, agent) => agent === (person.code || person.id) || agent === person.id;

export default function Office({ data, save, busy, dark, markRead, markReadBatch }) {
  const [index, setIndex] = useState(0);
  const [editing, setEditing] = useState(false);
  const [path, setPath] = useState(null);
  const [selecting, setSelecting] = useState(false);
  const [selectedPaths, setSelectedPaths] = useState([]);
  const { staff, github, reports } = data;
  const person = staff[index];
  // Số thông báo (callout) trên mỗi Muse chỉ đếm báo cáo CHƯA ĐỌC.
  const counts = staff.map((p) => reports.filter((r) => owns(p, r.agent) && !r._meta.read).length);
  const unreadTotal = reports.filter((r) => !r._meta.read).length;
  const feedItems = reports.slice(0, 12);
  const readIfUnread = (r) => {
    if (r && !r._meta.read && markRead) markRead(r._meta.path, r._meta.sha);
  };
  const select = (i) => {
    setIndex(i);
    setPath(null);
    const latest = reports.find((r) => owns(staff[i], r.agent));
    readIfUnread(latest);
  };
  const history = reports.filter((r) => owns(person, r.agent));
  const report = history.find((r) => r._meta.path === path) || history[0];
  const findStaff = (agent) => staff.findIndex((p) => owns(p, agent));
  const color = (agent) => staff[findStaff(agent)]?.color;
  const selectedSet = new Set(selectedPaths);
  const allFeedSelected = feedItems.length > 0 && feedItems.every((r) => selectedSet.has(r._meta.path));
  const selectedUnread = reports.filter((r) => selectedSet.has(r._meta.path) && !r._meta.read);

  const toggleSelectItem = (itemPath) => {
    setSelectedPaths((prev) =>
      prev.includes(itemPath) ? prev.filter((p) => p !== itemPath) : [...prev, itemPath],
    );
  };
  const toggleSelectAll = () => {
    setSelectedPaths(allFeedSelected ? [] : feedItems.map((r) => r._meta.path));
  };
  const exitSelect = () => {
    setSelecting(false);
    setSelectedPaths([]);
  };
  const handleMarkSelectedOrAll = async () => {
    if (!markReadBatch) return;
    if (selecting && selectedPaths.length > 0 && !allFeedSelected) {
      const items = selectedUnread.map((r) => ({ path: r._meta.path, sha: r._meta.sha }));
      if (items.length) await markReadBatch(items);
      exitSelect();
    } else if (unreadTotal > 0) {
      await markReadBatch([]);
      exitSelect();
    }
  };

  return (
    <>
      {github.error && <p className="warning">{github.error}</p>}
      <div className="office" style={{ '--tone': person.color }}>
        <section className="panel floor">
          <Suspense fallback={<div className="room empty">Đang mở Office 3D…</div>}>
            <Scene dark={dark} counts={counts} staff={staff} index={index} select={select} />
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
              <button
                type="button"
                className="staff-code"
                title="Bấm để đổi mã nhân sự"
                onClick={() => setEditing(true)}
              >
                Mã nhân sự: <code>{person.code || person.id}</code>
              </button>
            </div>
            <button className="icon" aria-label="Sửa hồ sơ" onClick={() => setEditing(true)}>
              <Pencil />
            </button>
          </div>
          {report ? (
            <>
              {history.length > 1 && (
                <select
                  aria-label="Lịch sử báo cáo"
                  value={report._meta.path}
                  onChange={(e) => {
                    const nextPath = e.target.value;
                    setPath(nextPath);
                    readIfUnread(history.find((r) => r._meta.path === nextPath));
                  }}
                >
                  {history.map((r, i) => (
                    <option key={r._meta.path} value={r._meta.path}>
                      {!r._meta.read ? '● ' : ''}
                      {i === 0 ? 'Mới nhất · ' : ''}
                      {vnDate(r.received_at, true)} · {(r.summary || r.content || '').slice(0, 45)}
                    </option>
                  ))}
                </select>
              )}
              <Detail report={report} onMarkRead={markRead} />
            </>
          ) : (
            <div className="empty">
              <Bot size={42} />
              <b>Chưa có báo cáo</b>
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
          <div className="feed-title">
            <h2>Luồng báo cáo</h2>
            {unreadTotal > 0 && <span className="unread-pill">{unreadTotal} chưa đọc</span>}
          </div>
          {reports.length > 0 && (
            <div className="feed-actions">
              {selecting ? (
                <>
                  <button type="button" className="btn subtle" onClick={toggleSelectAll}>
                    {allFeedSelected ? 'Bỏ chọn tất cả' : 'Chọn tất cả'}
                  </button>
                  <button
                    type="button"
                    className="btn subtle"
                    disabled={selectedPaths.length > 0 && !allFeedSelected ? selectedUnread.length === 0 : unreadTotal === 0}
                    onClick={handleMarkSelectedOrAll}
                  >
                    <CheckCheck />
                    {selectedPaths.length > 0 && !allFeedSelected
                      ? `Đánh dấu đã đọc (${selectedUnread.length})`
                      : 'Đánh dấu tất cả đã đọc'}
                  </button>
                  <button type="button" className="btn subtle" onClick={exitSelect}>
                    Xong
                  </button>
                </>
              ) : (
                <>
                  {unreadTotal > 0 && (
                    <button type="button" className="btn subtle" onClick={handleMarkSelectedOrAll}>
                      <CheckCheck />
                      Đánh dấu tất cả đã đọc
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn subtle"
                    onClick={() => {
                      setSelecting(true);
                      setSelectedPaths([]);
                    }}
                  >
                    <CheckSquare />
                    Chọn
                  </button>
                </>
              )}
            </div>
          )}
        </div>
        {reports.length ? (
          <ol>
            {feedItems.map((r) => {
              const i = findStaff(r.agent);
              const preview = r.summary || (typeof r.content === 'string' ? r.content.split('\n')[0] : '');
              const isSelected = selectedSet.has(r._meta.path);
              return (
                <li key={r._meta.path}>
                  <button
                    type="button"
                    className={selecting && isSelected ? 'selected' : undefined}
                    aria-current={!selecting && report === r ? 'true' : undefined}
                    onClick={() => {
                      if (selecting) {
                        toggleSelectItem(r._meta.path);
                        return;
                      }
                      if (i >= 0) setIndex(i);
                      setPath(r._meta.path);
                      readIfUnread(r);
                    }}
                  >
                    {selecting ? (
                      <span className="feed-check" aria-hidden="true">
                        {isSelected ? <CheckSquare /> : <Square />}
                      </span>
                    ) : (
                      <i style={{ background: color(r.agent) || 'var(--accent)' }} />
                    )}
                    <span>
                      <strong>
                        {staff[i]?.name || r.agent}
                        {!r._meta.read && <span className="dot" title="Chưa đọc" aria-label="Chưa đọc" />}
                      </strong>
                      <small>{preview}</small>
                    </span>
                    <time>{vnDate(r.received_at, true)}</time>
                  </button>
                </li>
              );
            })}
          </ol>
        ) : (
          <p className="empty">Chưa có báo cáo nào.</p>
        )}
      </section>
      {editing && <Editor person={person} busy={busy} save={save} close={() => setEditing(false)} />}
    </>
  );
}
