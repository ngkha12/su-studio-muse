import { useMemo, useState } from 'react';
import {
  MagnifyingGlassIcon,
  ArrowDownIcon,
  ArrowUpIcon,
  ChartBarIcon,
  CrownSimpleIcon,
  LightningIcon,
  CaretDownIcon,
  ArrowSquareOutIcon,
  PlayIcon,
} from '@phosphor-icons/react';
import { siThreads, siReddit } from 'simple-icons';
import {
  demo,
  format,
  signed,
  vnDate,
  series,
  totalVideoMetric,
  dailyDelta,
  metricChartSeries,
  videoTotals,
  channelBoard,
} from './analytics';

const palette = ['#9ec8ff', '#ffb38a', '#c9a8ff', '#ffb3d1', '#ffe58a'];
const metrics = [
  ['followers', null, 'Người theo dõi', '/clay/followers.png', 'var(--clay-blue)', 'var(--blue)'],
  ['views', 'view_count', 'Lượt xem', '/clay/views.png', 'var(--clay-purple)', 'var(--purple)'],
  ['likes', null, 'Lượt tim', '/clay/likes.png', 'var(--clay-pink)', 'var(--rose)'],
  ['shares', 'share_count', 'Lượt chia sẻ', '/clay/shares.png', 'var(--clay-orange)', 'var(--orange)'],
];
const columns = {
  view_count: 'Lượt xem',
  like_count: 'Lượt tim',
  like_rate: 'Tỷ lệ tim',
  comment_count: 'Bình luận',
  share_count: 'Chia sẻ',
  create_time: 'Ngày đăng',
};
const shortDay = (day) => day.slice(8) + '/' + day.slice(5, 7);

function Picture({ account, index, cover }) {
  const [failed, setFailed] = useState('');
  const url = cover ? cover.cover_image_url : account.avatar;
  const Icon = [null, null, ChartBarIcon, CrownSimpleIcon, LightningIcon][index] || PlayIcon;
  return (
    <span className={cover ? 'art' : 'avatar'} style={{ '--tone': palette[index % 5] }}>
      {url && failed !== url ? (
        <img src={url} alt="" onError={() => setFailed(url)} referrerPolicy="no-referrer" />
      ) : account.sample && index < 2 ? (
        <svg viewBox="0 0 24 24" fill="currentColor">
          <path d={(index === 0 ? siThreads : siReddit).path} />
        </svg>
      ) : account.sample || cover ? (
        <Icon />
      ) : (
        account.name?.slice(0, 1) || '?'
      )}
    </span>
  );
}

function Chart({ items, lag, color }) {
  const [hover, setHover] = useState(null);
  const values = items.map((d) => d.value).filter((x) => x != null);
  if (!values.length)
    return (
      <div className="empty">
        {lag
          ? 'Cần số liệu ở hai ngày cách nhau ' + lag + ' ngày để so sánh.'
          : 'Chưa có dữ liệu cho khoảng thời gian này.'}
      </div>
    );
  const low = Math.min(...values),
    high = Math.max(...values);
  const step = Math.max(1, Math.ceil((high - low) / 4));
  const bottom = Math.floor((high + low) / 2) - step * 2;
  const x = (i) => (1000 * i) / (items.length - 1);
  const y = (n) => 220 - ((n - bottom) * 50) / step;
  const lines = [];
  items.forEach(({ value }, i) => {
    if (value == null) return;
    if (items[i - 1]?.value == null) lines.push([]);
    lines.at(-1).push([x(i), y(value)]);
  });
  const last = items.findLastIndex((d) => d.value != null);
  const chosen = hover ?? last;
  return (
    <div className="graph" style={{ '--tone': color }}>
      {[0, 1, 2, 3, 4].map((i) => (
        <div key={i} className="guide" style={{ top: (20 + i * 50) / 2.4 + '%' }}>
          <span>{format(bottom + (4 - i) * step)}</span>
        </div>
      ))}
      <svg
        preserveAspectRatio="none"
        viewBox="0 0 1000 240"
        role="img"
        aria-label={'Từ ' + format(values[0]) + ' đến ' + format(values.at(-1))}
      >
        {lines.map((points, i) => {
          const d = 'M' + points.join(' L');
          return (
            <g key={i}>
              <path
                d={d + ' L' + points.at(-1)[0] + ',240 L' + points[0][0] + ',240 Z'}
                fill={color}
                fillOpacity=".065"
              />
              <path
                d={d}
                fill="none"
                stroke={color}
                strokeWidth="2.5"
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
              />
            </g>
          );
        })}
      </svg>
      {items.map(({ day, value }, i) => (
        <button
          key={day}
          className="point"
          style={{ left: x(i) / 10 + '%', width: 100 / (items.length - 1) + '%' }}
          aria-label={day + ' ' + format(value)}
          onPointerEnter={() => setHover(i)}
          onPointerLeave={() => setHover(null)}
          onFocus={() => setHover(i)}
          onBlur={() => setHover(null)}
        >
          {(i === chosen || (items[i - 1]?.value == null && items[i + 1]?.value == null)) &&
            value != null && <i style={{ top: y(value) / 2.4 + '%' }} />}
          {hover === i && (
            <span
              className="hint"
              style={{
                left: i / (items.length - 1) < 0.2 ? '100%' : i / (items.length - 1) > 0.8 ? '0%' : '50%',
              }}
            >
              {shortDay(day)} · {value == null ? 'Chưa có' : lag ? signed(value) : format(value)}
            </span>
          )}
        </button>
      ))}
      {Array.from({ length: 7 }, (_, i) => {
        const j = Math.round((i * (items.length - 1)) / 6);
        return (
          <span className="tick" key={i} style={{ left: x(j) / 10 + '%' }}>
            {shortDay(items[j].day)}
          </span>
        );
      })}
    </div>
  );
}

function Posts({ accounts, selected }) {
  const [sort, setSort] = useState('like_count');
  const [asc, setAsc] = useState(false);
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(10);
  const videos = accounts
    .flatMap((a, index) =>
      selected && a.id !== selected
        ? []
        : a.videos.map((v) => ({
            ...v,
            like_rate: v.view_count > 0 ? (v.like_count / v.view_count) * 100 : null,
            account: a,
            index,
            label: v.title || v.video_description || 'Video ' + v.id,
          })),
    )
    .filter((v) => (v.label + ' ' + v.account.name).toLowerCase().includes(query.trim().toLowerCase()))
    .sort((a, b) => {
      const av = a[sort] ?? -1,
        bv = b[sort] ?? -1;
      return (av - bv) * (asc ? 1 : -1);
    });
  const totals = videoTotals(videos);
  const fmtRate = (v) => (v == null ? '—' : Math.round(v) + '%');
  return (
    <section className="panel videos">
      <div className="row section-title">
        <h2>Bài đăng</h2>
        <span className="published-count">
          Đã đăng <small>{format(videos.length)}</small>
        </span>
        <label className="search">
          <MagnifyingGlassIcon />
          <input
            aria-label="Tìm video"
            placeholder="Tìm video hoặc kênh"
            type="search"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setLimit(10);
            }}
          />
        </label>
      </div>
      <div className="scroll">
        <table aria-label="Bài đã đăng">
          <thead>
            <tr>
              <th>Video</th>
              {Object.entries(columns).map(([key, name]) => (
                <th key={key} aria-sort={key === sort ? (asc ? 'ascending' : 'descending') : 'none'}>
                  <button
                    onClick={() => {
                      setSort(key);
                      setAsc(sort === key ? !asc : false);
                    }}
                  >
                    {name}
                    {sort === key && (asc ? <ArrowUpIcon /> : <ArrowDownIcon />)}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {videos.length > 0 && (
              <tr className="summary-row">
                <td>
                  <strong>Tổng cộng</strong>
                  <span className="summary-count">{format(videos.length)} video</span>
                </td>
                {Object.keys(columns).map((k) => (
                  <td key={k} className={sort === k ? 'highlight' : ''}>
                    {k === 'create_time' ? '—' : k === 'like_rate' ? fmtRate(totals[k]) : format(totals[k])}
                  </td>
                ))}
              </tr>
            )}
            {videos.slice(0, limit).map((v) => (
              <tr key={v.id}>
                <td>
                  <div className="video">
                    <Picture account={v.account} index={v.index} cover={v} />
                    <div>
                      {v.share_url?.startsWith('https://') ? (
                        <a href={v.share_url} target="_blank" rel="noreferrer">
                          {v.label} <ArrowSquareOutIcon />
                        </a>
                      ) : (
                        <strong>{v.label}</strong>
                      )}
                      <p>{v.account.name}</p>
                    </div>
                  </div>
                </td>
                {Object.keys(columns).map((k) => (
                  <td key={k} className={sort === k ? 'highlight' : ''}>
                    {k === 'create_time'
                      ? vnDate(v[k] * 1000)
                      : k === 'like_rate'
                        ? fmtRate(v[k])
                        : format(v[k])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!videos.length && (
        <p className="empty">{query ? 'Không tìm thấy video phù hợp.' : 'Chưa có video công khai.'}</p>
      )}
      {videos.length > limit && (
        <button className="more btn" onClick={() => setLimit(limit + 20)}>
          Xem thêm <CaretDownIcon />
        </button>
      )}
    </section>
  );
}

export default function TikTok({ data }) {
  const { today } = data;
  const accounts = useMemo(
    () => (data.accounts.length ? data.accounts : demo(today)),
    [data.accounts, today],
  );
  const [id, setId] = useState('');
  const chosen = accounts.find((a) => a.id === id);
  const selected = chosen ? [chosen] : accounts;
  const [metric, setMetric] = useState(0);
  const [key, videoField, title, , , strokeTone] = metrics[metric];
  const [range, setRange] = useState(30);
  const [boardDays, setBoardDays] = useState(0);
  const items = metricChartSeries(selected, today, range, key, videoField);
  const board = useMemo(() => channelBoard(accounts, today, boardDays), [accounts, today, boardDays]);

  const latestTotal =
    series(selected, today, 97, 'followers').findLast((item) => item.value != null)?.day || today;
  const color = strokeTone;
  return (
    <>
      {accounts.map(
        (a) =>
          a.error && (
            <p className="warning" key={a.id}>
              {a.name} · {a.error}
            </p>
          ),
      )}
      {latestTotal !== today && (
        <p className="warning">
          Tổng số liệu gần nhất của các kênh đã chọn tính đến {vnDate(latestTotal)}. Hãy đồng bộ để cập nhật
          hôm nay.
        </p>
      )}
      <div className="kpis">
        {metrics.map(([k, vField, label, clayIcon, clayBg, inkTone], i) => {
          const histVal = series(selected, latestTotal, 1, k, 0)[0].value;
          const value = vField ? (totalVideoMetric(selected, vField) ?? histVal) : histVal;
          const { value: delta, label: deltaLabel } = dailyDelta(selected, today, k);
          const deltaClass =
            delta == null || delta === 0 ? 'kpi-delta' : delta > 0 ? 'kpi-delta up' : 'kpi-delta down';
          return (
            <button
              key={i}
              className="panel kpi-card"
              aria-pressed={metric === i}
              onClick={() => setMetric(i)}
              style={{ '--clay': clayBg, '--tone': inkTone }}
            >
              <div className="kpi-top">
                <span className="kpi-label">{label}</span>
                <span className="clay-blob" aria-hidden="true">
                  <img src={clayIcon} alt="" />
                </span>
              </div>
              <strong>{format(value)}</strong>
              <small className={deltaClass}>
                <b>{delta == null ? '—' : signed(delta)}</b> {deltaLabel}
              </small>
            </button>
          );
        })}
      </div>
      <div className="analytics">
        <section className="panel trend">
          <div className="section-title row">
            <div>
              <h2>{metric === 0 ? 'Tăng trưởng follower' : title}</h2>
              <p>
                {chosen?.name || 'Tất cả kênh'} · Tổng theo ngày
              </p>
            </div>
            <div className="switch">
              {[7, 30, 90].map((n) => (
                <button aria-pressed={n === range} onClick={() => setRange(n)} key={n}>
                  {n} ngày
                </button>
              ))}
            </div>
          </div>
          <Chart key={range + '-' + metric + '-' + id} items={items} lag={0} color={color} />
        </section>
        <section className="panel channels">
          <div className="row section-title">
            <h2>
              Kênh TikTok <small>{accounts.length}</small>
            </h2>
            <div className="switch" role="group" aria-label="Khoảng thời gian xếp hạng kênh">
              {[
                [0, 'Tất cả'],
                [7, '7 ngày'],
                [30, '30 ngày'],
              ].map(([d, label]) => (
                <button key={d} aria-pressed={boardDays === d} onClick={() => setBoardDays(d)}>
                  {label}
                </button>
              ))}
            </div>
          </div>
          <div className="channel-head" aria-hidden="true">
            <span>Kênh</span>
            <span>Follow</span>
            <span>Tỷ lệ tim</span>
          </div>
          <div className="channel-list">
            {board.map(({ account: a, index: i, follow, likeRate, videoCount, isTopFollow, rateRank }) => {
              const followText = boardDays ? signed(follow) : format(follow);
              const rateText = likeRate == null ? '—' : Math.round(likeRate) + '%';
              return (
                <button
                  key={a.id}
                  aria-pressed={id === a.id}
                  onClick={() => setId(id === a.id ? '' : a.id)}
                >
                  <span className="channel-info">
                    <Picture account={a} index={i} />
                    <span>
                      <strong>{a.name || 'Chờ kết nối'}</strong>
                      <small>{format(videoCount)} video</small>
                    </span>
                  </span>
                  <span className="follow-cell">
                    <span className={'follow-val' + (isTopFollow ? ' diamond' : '')}>
                      <span className="num">{followText}</span>
                      {isTopFollow && (
                        <img src="/clay/gem.png" className="gem clay-badge" alt="Dẫn đầu Follow" />
                      )}
                    </span>
                  </span>
                  <span className="rate-cell">
                    <span className={'rate-val' + (rateRank ? ' rank-' + rateRank : '')}>
                      {rateText}
                      {rateRank && (
                        <img
                          src={'/clay/medal-' + rateRank + '.png'}
                          className="medal clay-badge"
                          alt={'Top ' + rateRank + ' tỷ lệ tim'}
                        />
                      )}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        </section>
      </div>
      <Posts accounts={accounts} selected={chosen?.id} />
    </>
  );
}
