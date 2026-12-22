import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  ArrowDownIcon,
  AtIcon,
  CaretRightIcon,
  QuestionIcon,
  CloudSlashIcon,
  ArrowSquareOutIcon,
  FileTextIcon,
  HashIcon,
  ListIcon,
  MegaphoneIcon,
  ChatDotsIcon,
  ChatsCircleIcon,
  PaperclipIcon,
  ArrowsClockwiseIcon,
  ArrowBendUpLeftIcon,
  MagnifyingGlassIcon,
  PaperPlaneTiltIcon,
  SmileyIcon,
  UsersIcon,
  XIcon,
} from '@phosphor-icons/react';
import { Modal } from './Modal';
import { previewChat } from './chatDemo';
import './chat.css';

const palette = ['#406158', '#975636', '#685777', '#366c68', '#934c5f', '#475e78'];
const dateLabel = new Intl.DateTimeFormat('vi-VN', { day: 'numeric', month: 'long', year: 'numeric' });
const timeLabel = new Intl.DateTimeFormat('vi-VN', { hour: '2-digit', minute: '2-digit' });
const stamp = (post) => dateLabel.format(new Date(post.timestamp));
const avatarTone = (user) => palette[(Number(user.id.slice(-2)) + 5) % palette.length];

function Avatar({ user }) {
  return user.avatar ? (
    <img className="chat-avatar" src={user.avatar} alt="" />
  ) : (
    <span aria-hidden="true" className="chat-avatar" style={{ background: avatarTone(user) }}>
      {user.name
        .split(/\s+/)
        .map((x) => x[0])
        .slice(0, 2)
        .join('')
        .toUpperCase()}
    </span>
  );
}

function Tool({ title, children, ...props }) {
  return (
    <button type="button" className="chat-tool" title={title} aria-label={title} {...props}>
      {children}
    </button>
  );
}

function Setup({ close }) {
  return (
    <Modal title="Kết nối Discord" close={close}>
      <ol className="chat-setup">
        <li>
          Trong{' '}
          <a href="https://discord.com/developers/applications" target="_blank" rel="noreferrer">
            Developer Portal
          </a>
          , tạo ứng dụng và mở mục Bot. Bật <b>Server Members Intent</b> và <b>Message Content Intent</b>.
        </li>
        <li>
          Trong Installation, chọn Guild Install và scope <code>bot</code>. Cấp quyền xem kênh, đọc lịch sử,
          gửi tin, đính kèm tệp, thêm reaction, tạo thread công khai và gửi tin trong thread. Dùng Install
          Link để mời bot vào server.
        </li>
        <li>
          Bật Developer Mode trong Discord → Advanced. Nhấp phải vào biểu tượng server, chọn Copy Server ID.
        </li>
        <li>
          Đặt <code>DISCORD_GUILD_ID</code> và <code>DISCORD_BOT_TOKEN</code> trên máy chủ trong{' '}
          <code>.env</code> hoặc Vercel → Environment Variables. Có thể giới hạn kênh bằng{' '}
          <code>DISCORD_CHANNEL_IDS</code>, phân tách bằng dấu phẩy.
        </li>
        <li>
          Khởi động lại backend hoặc triển khai lại Vercel rồi tải lại tab Chat. Tin gửi đi mang tên bot.
          Không dán token vào khung chat.
        </li>
      </ol>
      <button className="btn primary" onClick={close}>
        Đã hiểu
      </button>
    </Modal>
  );
}

function Content({ text, space }) {
  return text.split(/(<@!?\d+>|<#\d+>|https?:\/\/[^\s<>]+|\*\*[^*]+\*\*)/g).map((piece, i) => {
    if (piece.startsWith('http') && /^https?:\/\//.test(piece))
      return (
        <a key={i} href={piece} target="_blank" rel="noreferrer">
          {piece}
        </a>
      );
    if (/^<[@#]/.test(piece)) {
      const id = piece.replace(/\D/g, '');
      const target = (piece[1] === '@' ? space.members : space.channels).find((m) => m.id === id);
      if (target)
        return (
          <mark key={i}>
            {piece[1]}
            {target.name}
          </mark>
        );
    }
    if (piece.startsWith('**') && piece.endsWith('**')) return <strong key={i}>{piece.slice(2, -2)}</strong>;
    return piece;
  });
}

function Attachment({ item }) {
  if (!/^(https:\/\/(cdn\.discordapp\.com|media\.discordapp\.net)\/|blob:|\/muse\/)/.test(item.url))
    return null;
  return (
    <a
      className="chat-file"
      href={item.url}
      target="_blank"
      rel="noreferrer"
      download={item.url.startsWith('blob:') ? item.filename : undefined}
    >
      {/^image\/(png|jpeg|webp|gif)$/.test(item.content_type) ? (
        <img src={item.url} alt={item.filename} />
      ) : (
        <>
          <FileTextIcon />
          {item.filename}
        </>
      )}
    </a>
  );
}

function useHistory(room, request, preview) {
  const [rows, setRows] = useState([]);
  const [more, setMore] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const generation = useRef(0);
  const loadedOlder = useRef(false);
  const refresh = () => setRevision((n) => n + 1);
  const path = '/chat/' + room.id + '/messages';
  useEffect(() => {
    if (preview) return;
    let stopped = false,
      timer;
    async function load() {
      if (stopped || document.hidden) return;
      const seq = ++generation.current;
      let delay = 5000;
      try {
        const data = await request(path);
        if (stopped || seq !== generation.current) return;
        setRows((current) => {
          if (!data.more) return data.messages;
          const previous = current.filter((m) => BigInt(m.id) < BigInt(data.messages[0].id));
          return [...previous, ...data.messages];
        });
        if (!loadedOlder.current) setMore(data.more);
        setError('');
      } catch (e) {
        if (!stopped) setError(e.message);
        delay = Math.max(10000, e.retryAfter * 1000 || 0);
      } finally {
        if (!stopped && seq === generation.current) {
          setLoading(false);
          timer = setTimeout(load, delay);
        }
      }
    }
    const resume = () => {
      clearTimeout(timer);
      if (!document.hidden) load();
    };
    load();
    document.addEventListener('visibilitychange', resume);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', resume);
    };
  }, [path, preview, request, revision]);
  async function older() {
    setLoading(true);
    try {
      const data = await request(path + '?before=' + rows[0].id);
      loadedOlder.current = true;
      setRows((current) => [...data.messages, ...current]);
      setMore(data.more);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }
  return { rows, more, error, loading: !preview && loading, older, refresh, path };
}

const emojis = ['👍', '❤️', '😂', '🎉', '🔥', '✅', '👀'];

function Conversation({
  room,
  space,
  request,
  openThread,
  editDemo,
  registerUrl,
  isThread = false,
  onClose,
  showMembers,
  showChannels,
  onSetup,
  memberPick,
}) {
  const preview = !space.configured;
  const history = useHistory(room, request, preview);
  const rows = preview ? space.messages[room.id] || [] : history.rows;
  const [draft, setDraft] = useState('');
  const [file, setFile] = useState(null);
  const [reply, setReply] = useState(null);
  const [picker, setPicker] = useState(null);
  const [threadPost, setThreadPost] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [showEnd, setShowEnd] = useState(false);
  const pane = useRef(null),
    input = useRef(null),
    upload = useRef(null);
  const sticky = useRef(!preview),
    previous = useRef(null);
  const selectedMentions = useRef(new Map());
  const last = rows.at(-1)?.id;
  const end = () => {
    pane.current.scrollTop = pane.current.scrollHeight;
    sticky.current = true;
    setShowEnd(false);
  };
  useLayoutEffect(() => {
    const watch = new ResizeObserver(() => {
      if (sticky.current) end();
    });
    watch.observe(pane.current);
    return () => watch.disconnect();
  }, []);
  useLayoutEffect(() => {
    if (previous.current && rows[0]?.id !== previous.current.id) {
      pane.current.scrollTop += pane.current.scrollHeight - previous.current.height;
      previous.current = null;
    } else if (sticky.current) end();
    else if (!preview) setShowEnd(true);
  }, [last, rows[0]?.id]);
  useEffect(() => {
    if (!picker) return;
    const dismiss = (e) => {
      if (e.key === 'Escape' || (e.type === 'pointerdown' && !e.target.closest('.chat-picker,.chat-pick')))
        setPicker(null);
    };
    document.addEventListener('keydown', dismiss);
    document.addEventListener('pointerdown', dismiss);
    return () => {
      document.removeEventListener('keydown', dismiss);
      document.removeEventListener('pointerdown', dismiss);
    };
  }, [picker]);
  async function act(task) {
    if (busy) return;
    setError('');
    setBusy(true);
    try {
      await task();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  function send(e) {
    e.preventDefault();
    const content = draft.trim();
    if ((!content && !file) || busy) return;
    act(async () => {
      const mentions = selectedMentions.current;
      const text = content.replace(/@\[([^\]]+)\]/g, (original, name) =>
        mentions.has(name) ? '<@' + mentions.get(name) + '>' : original,
      );
      if (text.length > 2000) throw Error('Tin nhắn sau khi gắn thẻ dài quá 2.000 ký tự.');
      if (preview) {
        const attachments = file
          ? [{ url: registerUrl(file), filename: file.name, content_type: file.type }]
          : [];
        editDemo(room.id, (old) => [
          ...old,
          {
            id: String(Date.now()),
            author: space.me,
            content: text,
            reply,
            attachments,
            reactions: [],
            timestamp: new Date().toISOString(),
          },
        ]);
      } else {
        const data = new FormData();
        data.append('content', text);
        if (reply) data.append('reply_to', reply.id);
        if (file) data.append('file', file);
        await request(history.path, 'POST', data);
        history.refresh();
      }
      sticky.current = true;
      selectedMentions.current.clear();
      setDraft('');
      setReply(null);
      setFile(null);
      setPicker(null);
      requestAnimationFrame(() => input.current?.focus());
    });
  }
  function react(post, emoji) {
    setPicker(null);
    const found = post.reactions.find((r) => r.emoji === emoji);
    act(async () => {
      if (!preview) {
        await request(history.path + '/' + post.id + '/reaction', 'PUT', { emoji, active: !found?.me });
        history.refresh();
      } else
        editDemo(room.id, (old) =>
          old.map((p) =>
            p.id !== post.id
              ? p
              : {
                  ...p,
                  reactions: [
                    ...p.reactions.filter((r) => r.emoji !== emoji),
                    { emoji, count: (found?.count || 0) + (found?.me ? -1 : 1), me: !found?.me },
                  ].filter((r) => r.count > 0),
                },
          ),
        );
    });
  }
  function mention(member) {
    const label = member.name.replaceAll(']', ')');
    const key = space.members.some((m) => m.id !== member.id && m.name === member.name)
      ? label + ' · ' + member.id
      : label;
    selectedMentions.current.set(key, member.id);
    const value = '@[' + key + '] ';
    setDraft((s) => s + (s && !s.endsWith(' ') ? ' ' : '') + value);
    setPicker(null);
    input.current.focus();
  }
  useEffect(() => {
    if (!memberPick) return;
    memberPick.current = mention;
    return () => {
      memberPick.current = null;
    };
  }, [memberPick, space.members]);
  const query = draft.match(/(?:^|\s)@([^\s\[\]]*)$/)?.[1];
  const suggestions = space.members.filter(
    (m) => m.id !== space.me.id && m.name.toLowerCase().includes((query || '').toLowerCase()),
  );
  const starter = isThread && space.messages?.[room.parent_id]?.find((m) => m.id === room.id);
  const headerIcon = isThread ? <ChatsCircleIcon /> : room.type === 5 ? <MegaphoneIcon /> : <HashIcon />;
  return (
    <section className={'chat-conversation' + (isThread ? ' chat-thread' : '')} aria-label={room.name}>
      <div className="chat-top">
        {showChannels && (
          <span className="chat-mobile">
            <Tool title="Danh sách kênh" onClick={showChannels}>
              <ListIcon />
            </Tool>
          </span>
        )}
        {headerIcon}
        <h2>{room.name}</h2>
        {room.topic && <span className="chat-topic">{room.topic}</span>}
        <div className="chat-tools">
          {!preview && (
            <>
              <Tool title="Làm mới tin" onClick={history.refresh}>
                <ArrowsClockwiseIcon />
              </Tool>
              <a
                className="chat-tool"
                target="_blank"
                rel="noreferrer"
                href={'https://discord.com/channels/' + space.guild.id + '/' + room.id}
                title="Mở trên Discord"
              >
                <ArrowSquareOutIcon />
              </a>
            </>
          )}
          {showMembers && (
            <Tool title="Thành viên" onClick={showMembers}>
              <UsersIcon />
            </Tool>
          )}
          {onClose && (
            <Tool title="Đóng thread" onClick={onClose}>
              <XIcon />
            </Tool>
          )}
        </div>
      </div>
      {preview && !isThread && (
        <div className="chat-sample">
          <span>Xem thử · Tin nhắn chỉ ở phiên này</span>
          <button onClick={onSetup}>
            Kết nối Discord <CaretRightIcon />
          </button>
        </div>
      )}
      <div
        className="chat-stream"
        ref={pane}
        onLoadCapture={() => {
          if (sticky.current) end();
        }}
        onScroll={(e) => {
          const el = e.currentTarget;
          sticky.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
          if (sticky.current) setShowEnd(false);
        }}
      >
        {starter && (
          <div className="chat-context">
            <ArrowBendUpLeftIcon />
            {starter.author.name} · {starter.content}
          </div>
        )}
        {history.more && (
          <button
            className="chat-older"
            disabled={history.loading}
            onClick={() => {
              previous.current = { height: pane.current.scrollHeight, id: rows[0].id };
              history.older();
            }}
          >
            Xem tin cũ hơn
          </button>
        )}
        {!rows.length && (
          <div className="chat-empty">
            {headerIcon}
            <b>{history.loading ? 'Đang tải…' : '# ' + room.name}</b>
            {!history.loading && !history.error && <p>Chưa có tin nhắn. Bắt đầu trò chuyện bên dưới.</p>}
          </div>
        )}
        {rows.map((post, index) => {
          const date = stamp(post);
          const thread = !isThread && space.threads.find((t) => t.id === post.id);
          return (
            <div key={post.id}>
              {(!index || date !== stamp(rows[index - 1])) && <div className="chat-date">{date}</div>}
              <article className="chat-post">
                <Avatar user={post.author} />
                <div className="chat-body">
                  <div className="chat-author">
                    <strong>{post.author.name}</strong>
                    {post.author.bot && <span>Bot</span>}
                    <time dateTime={post.timestamp}>{timeLabel.format(new Date(post.timestamp))}</time>
                    {post.edited && <small>đã sửa</small>}
                  </div>
                  {post.reply && (
                    <div className="chat-quote">
                      <ArrowBendUpLeftIcon />
                      <b>{post.reply.author.name}</b> {post.reply.content || 'Tệp đính kèm'}
                    </div>
                  )}
                  <div className="chat-text">
                    <Content space={space} text={post.content} />
                  </div>
                  {post.attachments.map((item) => (
                    <Attachment key={item.url} item={item} />
                  ))}
                  {!post.content && !post.attachments.length && (
                    <small>Nội dung này chỉ xem được trên Discord.</small>
                  )}
                  {!!post.reactions.length && (
                    <div className="chat-reactions">
                      {post.reactions.map((r) => (
                        <button key={r.emoji} aria-pressed={r.me} onClick={() => react(post, r.emoji)}>
                          {r.emoji} {r.count}
                        </button>
                      ))}
                    </div>
                  )}
                  {thread && (
                    <button className="chat-open-thread" onClick={() => openThread(thread)}>
                      <ChatsCircleIcon />
                      {thread.name}
                      <CaretRightIcon />
                    </button>
                  )}
                </div>
                <div className={'chat-post-actions' + (picker === post.id ? ' active' : '')}>
                  <button
                    type="button"
                    className="chat-tool chat-pick"
                    title="Thêm reaction"
                    aria-label="Thêm reaction"
                    onClick={() => setPicker(picker === post.id ? null : post.id)}
                  >
                    <SmileyIcon />
                  </button>
                  <Tool
                    title="Trả lời"
                    onClick={() => {
                      setReply(post);
                      input.current.focus();
                    }}
                  >
                    <ArrowBendUpLeftIcon />
                  </Tool>
                  {!isThread && !thread && (
                    <Tool title="Tạo thread" onClick={() => setThreadPost(post)}>
                      <ChatDotsIcon />
                    </Tool>
                  )}
                  {picker === post.id && (
                    <div
                      className={'chat-picker chat-emoji' + (index > 0 && post.id === last ? ' above' : '')}
                    >
                      {emojis.map((icon) => (
                        <button key={icon} onClick={() => react(post, icon)}>
                          {icon}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </article>
            </div>
          );
        })}
      </div>
      {showEnd && (
        <button className="chat-jump" onClick={end}>
          <ArrowDownIcon />
          Tin mới
        </button>
      )}
      {(error || history.error) && (
        <div className="chat-error" role="alert">
          {error || history.error}
          <Tool
            title="Đóng"
            onClick={() => {
              setError('');
              history.refresh();
            }}
          >
            <XIcon />
          </Tool>
        </div>
      )}
      <form className="chat-write" onSubmit={send}>
        {reply && (
          <div className="chat-context">
            <ArrowBendUpLeftIcon />
            Trả lời {reply.author.name}
            <Tool title="Huỷ trả lời" onClick={() => setReply(null)}>
              <XIcon />
            </Tool>
          </div>
        )}
        {file && (
          <div className="chat-context">
            <FileTextIcon />
            {file.name}
            <Tool title="Bỏ tệp" onClick={() => setFile(null)}>
              <XIcon />
            </Tool>
          </div>
        )}
        <div className="chat-editor">
          <input
            ref={upload}
            type="file"
            hidden
            onChange={(e) => {
              const next = e.target.files[0];
              e.target.value = '';
              if (!next) return;
              if (!next.size || next.size > 4194304) {
                setError('Chọn tệp có nội dung, tối đa 4 MB.');
                return;
              }
              setError('');
              setFile(next);
            }}
          />
          <Tool title="Đính kèm tệp" disabled={busy} onClick={() => upload.current.click()}>
            <PaperclipIcon />
          </Tool>
          <textarea
            ref={input}
            aria-label="Soạn tin nhắn"
            placeholder={isThread ? 'Trả lời thread…' : 'Nhắn vào #' + room.name}
            rows={1}
            value={draft}
            disabled={busy}
            maxLength={2000}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                e.currentTarget.form.requestSubmit();
              }
            }}
          />
          <button
            type="button"
            className="chat-tool chat-pick"
            aria-label="Nhắc thành viên"
            title="Nhắc thành viên"
            onClick={() => setPicker(picker === 'members' ? null : 'members')}
          >
            <AtIcon />
          </button>
          <button
            className="chat-submit"
            disabled={busy || (!draft.trim() && !file)}
            aria-label="Gửi tin"
            title="Gửi tin"
          >
            <PaperPlaneTiltIcon />
          </button>
        </div>
        {(picker === 'members' || query !== undefined) && !!suggestions.length && (
          <div className="chat-picker chat-suggest">
            {suggestions.slice(0, 50).map((m) => (
              <button
                type="button"
                key={m.id}
                onClick={() => {
                  if (query !== undefined) setDraft((d) => d.slice(0, -query.length - 1));
                  mention(m);
                }}
              >
                <Avatar user={m} />
                {m.name}
              </button>
            ))}
          </div>
        )}
      </form>
      {threadPost && (
        <Modal title="Tạo thread" close={() => setThreadPost(null)}>
          <p>{threadPost.content}</p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const name = e.currentTarget.elements.threadName.value.trim();
              if (!name) return;
              const post = threadPost;
              setThreadPost(null);
              act(async () => {
                const thread = preview
                  ? { id: post.id, parent_id: room.id, name, type: 11 }
                  : (await request(history.path + '/' + post.id + '/thread', 'POST', { name })).thread;
                openThread(thread);
              });
            }}
          >
            <label>
              Tên thread
              <input autoFocus name="threadName" required maxLength={100} />
            </label>
            <button className="btn primary">Tạo thread</button>
          </form>
        </Modal>
      )}
    </section>
  );
}

export default function Chat({ request }) {
  const [space, setSpace] = useState(null);
  const [channel, setChannel] = useState(null);
  const [thread, setThread] = useState(null);
  const [panel, setPanel] = useState(null);
  const [setup, setSetup] = useState(false);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const [search, setSearch] = useState('');
  const links = useRef([]);
  const memberPick = useRef(null);
  useEffect(() => {
    let stopped = false,
      timer,
      loaded = false;
    async function load() {
      let retry = 60000;
      try {
        if (document.hidden && loaded) {
          timer = setTimeout(load, retry);
          return;
        }
        const data = await request('/chat');
        if (stopped) return;
        setError('');
        if (!data.configured) {
          setSpace(previewChat());
          return;
        }
        loaded = true;
        setSpace(data);
        if (data.needsInvite) {
          setChannel(null);
          setThread(null);
          setPanel(null);
          retry = 15000;
        } else {
          setChannel((current) =>
            data.channels.some((c) => c.id === current) ? current : data.channels[0]?.id,
          );
          setThread((current) => data.threads.find((t) => t.id === current?.id) || null);
        }
      } catch (e) {
        if (!stopped) setError(e.message);
        retry = Math.max(30000, e.retryAfter * 1000 || 0);
      }
      if (!stopped) timer = setTimeout(load, retry);
    }
    load();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [request, reload]);
  useEffect(
    () => () => {
      links.current.forEach((url) => URL.revokeObjectURL(url));
      links.current = [];
    },
    [],
  );
  useEffect(() => {
    function escape(e) {
      if (e.key === 'Escape' && !document.querySelector('dialog[open],.chat-picker')) setPanel(null);
    }
    window.addEventListener('keydown', escape);
    return () => window.removeEventListener('keydown', escape);
  }, []);
  const registerUrl = (file) => {
    const url = URL.createObjectURL(file);
    links.current.push(url);
    return url;
  };
  const editDemo = (id, edit) =>
    setSpace((current) => ({
      ...current,
      messages: { ...current.messages, [id]: edit(current.messages[id] || []) },
    }));
  function openThread(t) {
    setSpace((current) =>
      current.threads.some((old) => old.id === t.id)
        ? current
        : { ...current, threads: [...current.threads, t] },
    );
    setChannel(t.parent_id);
    setThread(t);
    setPanel('side');
  }
  const room = space?.channels?.find((c) => c.id === channel) || space?.channels?.[0];
  const filtered = space?.channels?.filter((c) => c.name.toLowerCase().includes(search.toLowerCase()));
  const common = { space, request, openThread, registerUrl, editDemo, onSetup: () => setSetup(true) };
  return (
    <main className="wrap chat-page">
      {error && (
        <div role="alert" className="chat-error">
          {error}
          <button onClick={() => setReload((n) => n + 1)}>Thử lại</button>
          <button onClick={() => setSetup(true)}>Hướng dẫn</button>
        </div>
      )}
      {!space ? (
        !error && <p>Đang mở Chat…</p>
      ) : space.needsInvite ? (
        <section className="chat-empty" aria-live="polite">
          <Avatar user={space.me} />
          <h2>{space.me.name} chưa truy cập được server</h2>
          <p>Kiểm tra ID server <b>{space.guildId}</b>. Nếu đúng, mời bot bằng tài khoản có quyền quản lý server.</p>
          <a
            className="btn primary"
            href={`https://discord.com/oauth2/authorize?client_id=${space.me.id}&scope=bot&integration_type=0&permissions=309237746752&guild_id=${space.guildId}&disable_guild_select=true`}
            target="_blank"
            rel="noreferrer"
          >
            Mời bot vào server <ArrowSquareOutIcon />
          </a>
          <button className="btn" onClick={() => setReload((n) => n + 1)}>Kiểm tra lại</button>
        </section>
      ) : (
        <div className="chat-shell panel" data-show={panel}>
          {panel && (
            <button className="chat-backdrop" aria-label="Đóng bảng" onClick={() => setPanel(null)} />
          )}
          <aside className="chat-rooms">
            <div className="chat-top">
              <ListIcon />
              <h2 title={space.guild.name}>Kênh trò chuyện</h2>
              <span className="chat-mobile">
                <Tool title="Đóng danh sách kênh" onClick={() => setPanel(null)}>
                  <XIcon />
                </Tool>
              </span>
            </div>
            <label className="chat-search">
              <MagnifyingGlassIcon />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Tìm kênh"
                aria-label="Tìm kênh"
              />
            </label>
            <div className="chat-room-list">
              {filtered.map((c, i) => (
                <div key={c.id}>
                  {(!i || filtered[i - 1].group !== c.group) && <h3>{c.group || 'Kênh văn bản'}</h3>}
                  <button
                    aria-current={c.id === room?.id ? 'page' : undefined}
                    onClick={() => {
                      setChannel(c.id);
                      setThread(null);
                      setPanel(null);
                    }}
                  >
                    {c.type === 5 ? <MegaphoneIcon /> : <HashIcon />}
                    <span>{c.name}</span>
                  </button>
                  {space.threads
                    .filter((t) => t.parent_id === c.id)
                    .map((t) => (
                      <button
                        className="chat-sub"
                        key={t.id}
                        aria-pressed={thread?.id === t.id}
                        onClick={() => openThread(t)}
                      >
                        <ChatsCircleIcon />
                        <span>{t.name}</span>
                      </button>
                    ))}
                </div>
              ))}
              {!filtered.length && <p>Không tìm thấy kênh.</p>}
            </div>
            <div className="chat-self">
              <span title={space.me.name}>{space.configured ? 'Gửi bằng bot' : 'Bản xem thử'}</span>
              <Tool title="Hướng dẫn kết nối" onClick={() => setSetup(true)}>
                <QuestionIcon />
              </Tool>
            </div>
          </aside>
          {room ? (
            <Conversation
              {...common}
              room={room}
              key={room.id}
              memberPick={memberPick}
              showChannels={() => setPanel('rooms')}
              showMembers={() => {
                setThread(null);
                setPanel('side');
              }}
            />
          ) : (
            <div className="chat-empty">
              <CloudSlashIcon />
              <b>Chưa có kênh văn bản</b>
              <button className="btn" onClick={() => setSetup(true)}>
                Kiểm tra cấu hình
              </button>
            </div>
          )}
          <aside className="chat-side">
            {thread ? (
              <Conversation
                {...common}
                isThread
                room={thread}
                key={thread.id}
                onClose={() => {
                  setThread(null);
                  setPanel(null);
                }}
              />
            ) : (
              <>
                <div className="chat-top">
                  <UsersIcon />
                  <h2>Thành viên</h2>
                  <span>{space.members.length}</span>
                  <span className="chat-close-side">
                    <Tool title="Đóng danh sách" onClick={() => setPanel(null)}>
                      <XIcon />
                    </Tool>
                  </span>
                </div>
                <div className="chat-roster">
                  {space.members.map((m) => (
                    <button
                      key={m.id}
                      onClick={() => {
                        memberPick.current?.(m);
                        setPanel(null);
                      }}
                      title={'Nhắc @' + m.name}
                      disabled={!room}
                    >
                      <Avatar user={m} />
                      <div>
                        {m.id === space.me.id && m.name === space.guild.name ? (
                          <b>{m.label || 'Bot gửi tin'}</b>
                        ) : (
                          <>
                            <b>{m.name}</b>
                            {(m.label || m.bot) && <small>{m.label || 'Bot'}</small>}
                          </>
                        )}
                      </div>
                      <AtIcon />
                    </button>
                  ))}
                </div>
              </>
            )}
          </aside>
        </div>
      )}
      {setup && <Setup close={() => setSetup(false)} />}
    </main>
  );
}
