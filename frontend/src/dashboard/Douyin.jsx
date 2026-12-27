import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowsClockwiseIcon,
  ArrowSquareOutIcon,
  CaretDownIcon,
  CaretRightIcon,
  CheckCircleIcon,
  CopyIcon,
  CurrencyDollarIcon,
  FolderOpenIcon,
  FunnelIcon,
  PulseIcon,
  SparkleIcon,
  TagIcon,
  TelevisionIcon,
  XIcon,
} from '@phosphor-icons/react';

function fmtDate(raw) {
  if (!raw) return '—';
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return String(raw).slice(0, 10);
  return d.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit', year: '2-digit' });
}

function fmtDateTime(raw) {
  if (!raw) return '—';
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return String(raw).slice(0, 16);
  return d.toLocaleString('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function fmtDur(sec) {
  if (sec == null || sec === '') return '—';
  const s = Math.max(0, Math.round(Number(sec)));
  return s >= 60 ? `${Math.floor(s / 60)}p${String(s % 60).padStart(2, '0')}s` : `${s}s`;
}

// Gọt hashtag và rút gọn tiêu đề còn 1 dòng sạch sẽ, tránh vỡ bảng
function cleanCaption(raw) {
  if (!raw) return 'Chưa có tiêu đề';
  const cleaned = String(raw)
    .replace(/#[^\s#@]+/g, '')
    .replace(/@[^\s#@]+/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  return cleaned || String(raw).trim();
}

const CLUSTER_SHORT = {
  food: 'Ẩm thực',
  life_aff: 'Đời sống & SP',
  pets: 'Thú cưng',
};

// Dùng chung 1 cấu trúc bảng duy nhất cho cả "Đề xuất dựng tiếp" và "Bài đăng"
function VideoTable({ videos, emptyText, updatingId, onCopyCode, onToggleReject }) {
  if (!videos.length) {
    return (
      <div className="dy-table-scroll">
        <div className="dy-empty">{emptyText}</div>
      </div>
    );
  }
  return (
    <div className="dy-table-scroll">
      <table className="dy-table">
        <colgroup>
          <col style={{ width: 118 }} />
          <col style={{ width: 118 }} />
          <col style={{ width: 175 }} />
          <col />
          <col style={{ width: 88 }} />
          <col style={{ width: 78 }} />
          <col style={{ width: 186 }} />
        </colgroup>
        <thead>
          <tr>
            <th>Mã</th>
            <th>Nhánh</th>
            <th>Kênh</th>
            <th>Tiêu đề</th>
            <th>Ngày đăng</th>
            <th>Thời lượng</th>
            <th>Thao tác</th>
          </tr>
        </thead>
        <tbody>
          {videos.map((v) => {
            const cap = cleanCaption(v.summary_vi);
            return (
              <tr key={v.aweme_id}>
                <td>
                  <button
                    type="button"
                    className="dy-code-btn"
                    onClick={() => onCopyCode(v.short_code)}
                    title="Bấm để sao chép mã video"
                  >
                    <CopyIcon size={12} weight="bold" />
                    {v.short_code}
                  </button>
                </td>
                <td>
                  <span className="dy-meta-tag" title={v.sub_niche_label}>
                    {v.cluster_emoji || '🎬'} {v.sub_niche_label}
                  </span>
                </td>
                <td>
                  <div className="dy-cell-clip" style={{ fontWeight: 800 }} title={v.channel_name_vi}>
                    {v.channel_name_vi}
                  </div>
                </td>
                <td>
                  <div className="dy-cell-clip" title={v.summary_vi}>
                    {cap}
                  </div>
                </td>
                <td className="dy-cell-nowrap">{fmtDate(v.published_at)}</td>
                <td className="dy-cell-nowrap" style={{ fontWeight: 800 }}>
                  {fmtDur(v.duration_seconds)}
                </td>
                <td>
                  <div className="dy-row-actions">
                    {v.share_url && (
                      <a
                        className="dy-btn-sm blue"
                        href={v.share_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Douyin <ArrowSquareOutIcon />
                      </a>
                    )}
                    {v.tiktok_url && (
                      <a
                        className="dy-btn-sm lime"
                        href={v.tiktok_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        TikTok <ArrowSquareOutIcon />
                      </a>
                    )}
                    {v.bucket !== 'rendered' && (
                      <button
                        type="button"
                        className={`dy-btn-sm${v.bucket === 'rejected' ? ' lime' : ' coral'}`}
                        disabled={updatingId === v.aweme_id}
                        onClick={() => onToggleReject(v)}
                        title={
                          v.bucket === 'rejected'
                            ? 'Khôi phục lại vào hàng đề xuất và trong kho'
                            : 'Chuyển sang Đã loại để ẩn khỏi danh sách đề xuất'
                        }
                      >
                        <TagIcon weight="bold" />
                        {v.bucket === 'rejected' ? 'Khôi phục' : 'Loại'}
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default function Douyin({ request }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [expanded, setExpanded] = useState(() => new Set(['food']));
  const [tikhubEpOpen, setTikhubEpOpen] = useState(false);
  const [tikhubHistoryOpen, setTikhubHistoryOpen] = useState(false);
  const [runFromDate, setRunFromDate] = useState('');
  const [runToDate, setRunToDate] = useState('');
  const [proposedTab, setProposedTab] = useState('balanced'); // balanced | food | life_aff | pets
  const [proposedSub, setProposedSub] = useState('all');
  const [activeBucket, setActiveBucket] = useState('inbox'); // inbox | rendered | rejected
  const [filterCluster, setFilterCluster] = useState('all');
  const [filterChannel, setFilterChannel] = useState('all');
  const [search, setSearch] = useState('');
  const [toast, setToast] = useState('');
  const [updatingId, setUpdatingId] = useState('');
  const vaultRef = useRef(null);

  function showToast(msg) {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? '' : cur)), 2400);
  }

  async function copyCode(code) {
    try {
      await navigator.clipboard.writeText(code);
      showToast(`Đã sao chép mã ${code}`);
    } catch {
      showToast(`Mã video: ${code}`);
    }
  }

  async function load(quiet = false, forceRefresh = false) {
    if (!quiet) setLoading(true);
    try {
      const res = await request(forceRefresh ? '/douyin?refresh=1' : '/douyin', 'GET');
      if (res) setData(res);
      setError('');
    } catch (err) {
      setError(err.message || 'Không tải được dữ liệu kho Douyin.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function toggleReject(video) {
    const nextStatus = video.bucket === 'rejected' ? 'discovered' : 'rejected';
    setUpdatingId(video.aweme_id);
    try {
      await request(`/douyin/videos/${encodeURIComponent(video.aweme_id)}/status`, 'PATCH', {
        status: nextStatus,
      });
      await load(true);
      showToast(
        nextStatus === 'rejected'
          ? `Đã chuyển ${video.short_code} sang mục Đã loại`
          : `Đã khôi phục ${video.short_code} về lại Trong kho`,
      );
    } catch (err) {
      showToast(err.message || 'Không cập nhật được trạng thái.');
    } finally {
      setUpdatingId('');
    }
  }

  function toggleCluster(id) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function focusChannel(ch) {
    setFilterCluster(ch.cluster);
    setFilterChannel(ch.id);
    setActiveBucket('inbox');
    vaultRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  const allVideos = data?.videos || [];
  const clusters = data?.clusters || [];
  const tikhubRuns = data?.tikhub_runs || [];
  const tikhubLive = data?.tikhub_live || {};
  const kpis = data?.kpis || {};
  const proposed = data?.proposed_posts || { summary_note: '', balanced: [], by_cluster: [] };

  // Lọc bảng Lịch sử thu thập theo khoảng ngày (Từ ngày -> Đến ngày theo giờ VN)
  const filteredTikhubRuns = useMemo(() => {
    if (!runFromDate && !runToDate) return tikhubRuns;
    return tikhubRuns.filter((r) => {
      if (!r.started_at) return false;
      const d = new Date(r.started_at);
      if (Number.isNaN(d.getTime())) return false;
      // Quy đổi sang YYYY-MM-DD theo múi giờ Việt Nam (UTC+7)
      const vnIso = new Date(d.getTime() + 7 * 3600 * 1000).toISOString().slice(0, 10);
      if (runFromDate && vnIso < runFromDate) return false;
      if (runToDate && vnIso > runToDate) return false;
      return true;
    });
  }, [tikhubRuns, runFromDate, runToDate]);

  // Danh sách kênh hiển thị trong dropdown lọc kênh (tự lọc theo Chủ đề đang chọn)
  const channelOptions = useMemo(() => {
    return clusters
      .filter((cl) => filterCluster === 'all' || cl.id === filterCluster)
      .flatMap((cl) =>
        (cl.channels || []).map((ch) => ({
          id: ch.id,
          label: `${cl.emoji} ${ch.name_vi}`,
          cluster: cl.id,
        })),
      );
  }, [clusters, filterCluster]);

  const selectedProposedCluster = useMemo(
    () => (proposed.by_cluster || []).find((c) => c.id === proposedTab) || null,
    [proposed.by_cluster, proposedTab],
  );

  const visibleProposed = useMemo(() => {
    if (proposedTab === 'balanced') return proposed.balanced || [];
    if (!selectedProposedCluster) return [];
    if (proposedSub === 'all') return selectedProposedCluster.top_videos || [];
    const subObj = (selectedProposedCluster.sub_niches || []).find((s) => s.id === proposedSub);
    return subObj ? subObj.videos || [] : [];
  }, [proposed.balanced, proposedTab, proposedSub, selectedProposedCluster]);

  const filteredBase = useMemo(() => {
    const q = search.trim().toLowerCase();
    return allVideos.filter((v) => {
      if (filterCluster !== 'all' && v.cluster !== filterCluster) return false;
      if (filterChannel !== 'all' && v.channel_id !== filterChannel) return false;
      if (!q) return true;
      return (
        v.short_code.toLowerCase().includes(q) ||
        v.summary_vi.toLowerCase().includes(q) ||
        v.channel_name.toLowerCase().includes(q) ||
        v.channel_name_vi.toLowerCase().includes(q)
      );
    });
  }, [allVideos, filterCluster, filterChannel, search]);

  const bucketCounts = useMemo(() => {
    const c = { inbox: 0, rendered: 0, rejected: 0 };
    for (const v of filteredBase) {
      if (c[v.bucket] !== undefined) c[v.bucket] += 1;
    }
    return c;
  }, [filteredBase]);

  const visibleVideos = useMemo(
    () => filteredBase.filter((v) => v.bucket === activeBucket),
    [filteredBase, activeBucket],
  );

  if (loading && !data) {
    return (
      <div className="dy-wrap">
        <div className="panel" style={{ padding: 24 }}>
          Đang tải kho nội dung Douyin…
        </div>
      </div>
    );
  }

  return (
    <div className="dy-wrap">
      <div className="heading row" style={{ margin: '26px 0 4px' }}>
        <div>
          <h1>Kho nội dung Douyin</h1>
          <p>
            Quản lý {kpis.total_channels || 0} kênh nguồn, đề xuất sản xuất và danh sách bài đăng
            {kpis.last_crawl_at ? ` · Quét gần nhất ${fmtDate(kpis.last_crawl_at)}` : ''}
          </p>
        </div>
        <div className="actions">
          <button className="btn" disabled={loading} onClick={() => load(false, true)}>
            <ArrowsClockwiseIcon className={loading ? 'spin' : ''} />
            Làm mới
          </button>
        </div>
      </div>

      {error && (
        <p className="warning" role="alert">
          {error}
        </p>
      )}

      {/* KHỐI 1: 4 THẺ CHỈ SỐ TỔNG QUAN */}
      <section className="dy-kpis" aria-label="Chỉ số tổng quan kho Douyin">
        <div className="dy-kpi kpi-yellow">
          <div className="dy-kpi-label">
            <span>Kênh nguồn</span>
            <TelevisionIcon weight="bold" />
          </div>
          <div className="dy-kpi-value">{kpis.total_channels ?? 0}</div>
          <div className="dy-kpi-sub">Đã cố định 15/15 kênh · tối đa 20 tập/lượt</div>
        </div>

        <div className="dy-kpi kpi-blue">
          <div className="dy-kpi-label">
            <span>Chủ đề chính</span>
            <SparkleIcon weight="bold" />
          </div>
          <ul className="dy-kpi-bullets">
            <li>🍜 Ẩm thực</li>
            <li>🧹 Đời sống & Sản phẩm</li>
            <li>🐶 Thú cưng</li>
          </ul>
        </div>

        <div className="dy-kpi kpi-lime">
          <div className="dy-kpi-label">
            <span>Đã dựng</span>
            <CheckCircleIcon weight="bold" />
          </div>
          <div className="dy-kpi-value">{kpis.rendered_videos ?? 0}</div>
          <div className="dy-kpi-sub">Trong kho: {kpis.inbox_videos ?? 0}</div>
        </div>

        <div className="dy-kpi kpi-coral">
          <div className="dy-kpi-label">
            <span>{kpis.tikhub_live ? 'Số dư TikHub' : 'Chi phí'}</span>
            <CurrencyDollarIcon weight="bold" />
          </div>
          <div className="dy-kpi-value">
            {kpis.tikhub_live && kpis.tikhub_balance_usd != null
              ? `$${Number(kpis.tikhub_balance_usd).toFixed(4)}`
              : `$${Number(kpis.estimated_cost_usd || 0).toFixed(3)}`}
          </div>
          <div className="dy-kpi-sub">
            {kpis.tikhub_live
              ? `Chi hôm nay: $${Number(kpis.tikhub_daily_spend_usd || 0).toFixed(4)} · ${kpis.tikhub_daily_requests ?? 0} lượt`
              : `Tổng ${kpis.requests_total ?? 0} lượt · Hôm nay ${kpis.requests_today ?? 0}/${kpis.daily_max_requests ?? 30}`}
          </div>
        </div>
      </section>

      {/* KHỐI 2+3 GỘP GỌN: DANH SÁCH KÊNH THEO CHỦ ĐỀ */}
      <section>
        <div className="dy-section-head" style={{ marginBottom: 12 }}>
          <h2>Danh sách kênh theo chủ đề</h2>
        </div>

        <div className="dy-clusters">
          {clusters.map((cl) => {
            const isOpen = expanded.has(cl.id);
            return (
              <div key={cl.id} className={`dy-cluster${isOpen ? ' open' : ''}`}>
                <button
                  type="button"
                  className="dy-cluster-bar"
                  onClick={() => toggleCluster(cl.id)}
                  aria-expanded={isOpen}
                >
                  <div className="dy-cluster-title">
                    <span className="dy-cluster-dot" style={{ background: cl.color || '#FFDC58' }}>
                      {cl.emoji}
                    </span>
                    <div>
                      <div className="dy-cluster-name">
                        {cl.label} ({cl.channel_count} kênh)
                      </div>
                      {cl.description && <div className="dy-cluster-desc">{cl.description}</div>}
                    </div>
                  </div>
                  <div className="dy-cluster-stats">
                    <span className="dy-meta-tag t-done">Đã dựng: {cl.rendered_count}</span>
                    <span className="dy-meta-tag t-wait">Trong kho: {cl.inbox_count}</span>
                    <span className="dy-meta-tag t-muted">Đã loại: {cl.rejected_count}</span>
                    <span className="dy-caret-icon">
                      {isOpen ? <CaretDownIcon weight="bold" /> : <CaretRightIcon weight="bold" />}
                    </span>
                  </div>
                </button>

                {isOpen && (
                  <div className="dy-ch-grid">
                    {cl.channels.map((ch) => (
                      <article
                        key={ch.id}
                        className={`dy-ch-card${filterChannel === ch.id ? ' selected' : ''}`}
                      >
                        <div className="dy-ch-top">
                          <div style={{ minWidth: 0 }}>
                            <div className="dy-ch-vi">{ch.name_vi}</div>
                            <div className="dy-ch-zh-row">
                              <span className="dy-ch-zh">{ch.name}</span>
                              <span className="dy-meta-tag">{ch.sub_niche_label}</span>
                            </div>
                          </div>
                          {ch.douyin_url && (
                            <a
                              className="dy-btn-sm"
                              href={ch.douyin_url}
                              target="_blank"
                              rel="noreferrer"
                              title="Mở trang kênh Douyin gốc"
                            >
                              Douyin <ArrowSquareOutIcon />
                            </a>
                          )}
                        </div>

                        {ch.content_summary_vi && (
                          <p className="dy-ch-summary">{ch.content_summary_vi}</p>
                        )}

                        <div className="dy-ch-meta">
                          <span className="dy-meta-tag t-done">Đã dựng: {ch.rendered_count}</span>
                          <span className="dy-meta-tag t-wait">Trong kho: {ch.inbox_count}</span>
                          <span className="dy-meta-tag t-muted">Đã loại: {ch.rejected_count}</span>
                        </div>

                        <div className="dy-ch-actions">
                          <button
                            type="button"
                            className="dy-btn-sm blue"
                            onClick={() => focusChannel(ch)}
                          >
                            <FolderOpenIcon weight="bold" />
                            Lọc video ({ch.total_count})
                          </button>
                        </div>
                      </article>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* KHỐI TIKHUB: Khung tổng quan cố định (không đóng/mở), bên trong gồm 2 bảng con đóng/mở độc lập */}
      <section aria-label="TikHub">
        <div className="dy-section-head" style={{ marginBottom: 12 }}>
          <h2>TikHub</h2>
        </div>

        <div className="dy-cluster dy-tikhub-box open">
          <div className="dy-tikhub-head">
            <div className="dy-cluster-title">
              <span className="dy-cluster-dot" style={{ background: 'var(--neo-coral)' }}>
                <PulseIcon weight="bold" />
              </span>
              <div>
                <div className="dy-cluster-name">Tổng quan API & Chi phí</div>
                <div className="dy-cluster-desc">
                  {tikhubLive.ok
                    ? `Đồng bộ trực tiếp từ TikHub (${tikhubLive.daily_date || 'hôm nay'}) · Free credit: $${Number(tikhubLive.free_credit || 0).toFixed(4)}`
                    : 'Theo dõi tài khoản, lượt gọi API và lịch sử các đợt thu thập'}
                </div>
              </div>
            </div>
            <div className="dy-cluster-stats">
              {tikhubLive.ok ? (
                <>
                  <span className="dy-meta-tag t-done">
                    Số dư: ${Number(tikhubLive.balance || 0).toFixed(4)}
                  </span>
                  <span className="dy-meta-tag t-wait">
                    Hôm nay: {tikhubLive.daily_requests ?? 0} lượt
                  </span>
                  <span className="dy-meta-tag t-muted">
                    Chi: ${Number(tikhubLive.daily_balance_spend_usd || 0).toFixed(4)}
                  </span>
                </>
              ) : (
                <>
                  <span className="dy-meta-tag t-wait">Tổng: {kpis.requests_total ?? 0} lượt</span>
                  <span className="dy-meta-tag t-done">
                    Hôm nay: {kpis.requests_today ?? 0}/{kpis.daily_max_requests ?? 30}
                  </span>
                  <span className="dy-meta-tag t-muted">${Number(kpis.estimated_cost_usd || 0).toFixed(3)}</span>
                </>
              )}
            </div>
          </div>

          <div className="dy-tikhub-body">
            {/* BẢNG CON 1: THỐNG KÊ TRỰC TIẾP THEO ENDPOINT (EXPAND / THU GỌN) */}
            {tikhubLive.ok && (
              <div className={`dy-sub-accordion${tikhubEpOpen ? ' open' : ''}`}>
                <button
                  type="button"
                  className="dy-sub-acc-bar"
                  onClick={() => setTikhubEpOpen((v) => !v)}
                  aria-expanded={tikhubEpOpen}
                >
                  <div className="dy-sub-acc-title">
                    <span>Thống kê trực tiếp theo endpoint</span>
                    <span className="dy-meta-tag t-wait">
                      {(tikhubLive.endpoints || []).length} endpoint · {tikhubLive.daily_date || 'hôm nay'}
                    </span>
                  </div>
                  <span className="dy-caret-icon">
                    {tikhubEpOpen ? <CaretDownIcon weight="bold" /> : <CaretRightIcon weight="bold" />}
                  </span>
                </button>

                {tikhubEpOpen && (
                  <div className="dy-sub-acc-body">
                    {(tikhubLive.endpoints || []).length === 0 ? (
                      <div className="dy-empty">Chưa có lượt gọi nào trong ngày.</div>
                    ) : (
                      <div className="dy-table-scroll">
                        <table className="dy-table" style={{ minWidth: 520 }}>
                          <colgroup>
                            <col />
                            <col style={{ width: 120 }} />
                          </colgroup>
                          <thead>
                            <tr>
                              <th>Endpoint TikHub</th>
                              <th>Lượt gọi</th>
                            </tr>
                          </thead>
                          <tbody>
                            {tikhubLive.endpoints.map((ep) => (
                              <tr key={ep.endpoint}>
                                <td style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', fontSize: 12 }}>
                                  {ep.endpoint}
                                </td>
                                <td className="dy-cell-nowrap" style={{ fontWeight: 900 }}>
                                  {ep.calls} lượt
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* BẢNG CON 2: LỊCH SỬ THU THẬP (EXPAND / THU GỌN + BỘ LỌC TỪ NGÀY -> ĐẾN NGÀY) */}
            <div className={`dy-sub-accordion${tikhubHistoryOpen ? ' open' : ''}`}>
              <button
                type="button"
                className="dy-sub-acc-bar"
                onClick={() => setTikhubHistoryOpen((v) => !v)}
                aria-expanded={tikhubHistoryOpen}
              >
                <div className="dy-sub-acc-title">
                  <span>Lịch sử thu thập</span>
                  <span className="dy-meta-tag t-muted">{filteredTikhubRuns.length} đợt</span>
                </div>
                <span className="dy-caret-icon">
                  {tikhubHistoryOpen ? <CaretDownIcon weight="bold" /> : <CaretRightIcon weight="bold" />}
                </span>
              </button>

              {tikhubHistoryOpen && (
                <div className="dy-sub-acc-body">
                  <div className="dy-date-filter-bar">
                    <div className="dy-date-field">
                      <label htmlFor="dy-run-from">Từ ngày</label>
                      <input
                        id="dy-run-from"
                        type="date"
                        className="dy-date-input"
                        value={runFromDate}
                        onChange={(e) => setRunFromDate(e.target.value)}
                      />
                    </div>
                    <div className="dy-date-field">
                      <label htmlFor="dy-run-to">Đến ngày</label>
                      <input
                        id="dy-run-to"
                        type="date"
                        className="dy-date-input"
                        value={runToDate}
                        onChange={(e) => setRunToDate(e.target.value)}
                      />
                    </div>
                    {(runFromDate || runToDate) && (
                      <button
                        type="button"
                        className="dy-btn-sm accent dy-clear-filter"
                        onClick={() => {
                          setRunFromDate('');
                          setRunToDate('');
                        }}
                      >
                        Xóa lọc <XIcon weight="bold" />
                      </button>
                    )}
                  </div>

                  <div className="dy-table-scroll">
                    {filteredTikhubRuns.length === 0 ? (
                      <div className="dy-empty">Không có đợt thu thập nào trong khoảng ngày đã chọn.</div>
                    ) : (
                      <table className="dy-table">
                        <colgroup>
                          <col style={{ width: 135 }} />
                          <col />
                          <col style={{ width: 120 }} />
                          <col style={{ width: 105 }} />
                          <col style={{ width: 115 }} />
                          <col style={{ width: 115 }} />
                        </colgroup>
                        <thead>
                          <tr>
                            <th>Thời gian</th>
                            <th>Đợt quét</th>
                            <th>Trạng thái</th>
                            <th>Lượt gọi</th>
                            <th>Video thu về</th>
                            <th>Chi phí</th>
                          </tr>
                        </thead>
                        <tbody>
                          {filteredTikhubRuns.map((r) => (
                            <tr key={r.id}>
                              <td className="dy-cell-nowrap">{fmtDateTime(r.started_at)}</td>
                              <td>
                                <div className="dy-cell-clip" title={r.scope_vi}>
                                  {r.scope_vi}
                                </div>
                              </td>
                              <td>
                                <span
                                  className={`dy-meta-tag${
                                    r.status === 'ok' ? ' t-done' : r.status === 'partial' ? ' t-wait' : ' t-muted'
                                  }`}
                                >
                                  {r.status_vi}
                                </span>
                              </td>
                              <td className="dy-cell-nowrap" style={{ fontWeight: 800 }}>
                                {r.requests} lượt
                              </td>
                              <td className="dy-cell-nowrap">{r.videos_seen} video</td>
                              <td className="dy-cell-nowrap" style={{ fontWeight: 800 }}>
                                {r.exact_cost ? '' : '~'}${Number(r.cost_usd || 0).toFixed(r.exact_cost ? 4 : 3)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* KHỐI 4: KHO BÀI ĐĂNG (CÓ TIÊU ĐỀ SECTION RIÊNG) — gồm Hộp Đề xuất dựng tiếp + Hộp Bài đăng */}
      <section className="dy-vault-stack" aria-label="Kho bài đăng">
        <div className="dy-section-head" style={{ marginBottom: -4 }}>
          <h2>Kho bài đăng</h2>
        </div>
        {/* HỘP RIÊNG BIỆT: ĐỀ XUẤT DỰNG TIẾP */}
        <div className="dy-proposed-box" aria-label="Đề xuất dựng tiếp">
          <div className="dy-section-head">
            <div>
              <div className="dy-proposed-title-row">
                <span className="dy-kicker">ĐỀ XUẤT</span>
                <h2>Đề xuất dựng tiếp</h2>
              </div>
              {proposed.summary_note && <p className="dy-proposed-note">{proposed.summary_note}</p>}
            </div>

            <div className="dy-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={proposedTab === 'balanced'}
                className={`dy-tab t-balanced${proposedTab === 'balanced' ? ' active' : ''}`}
                onClick={() => {
                  setProposedTab('balanced');
                  setProposedSub('all');
                }}
              >
                ⚖️ Cân bằng <span className="dy-tab-count">{(proposed.balanced || []).length}</span>
              </button>
              {(proposed.by_cluster || []).map((cl) => (
                <button
                  key={cl.id}
                  type="button"
                  role="tab"
                  aria-selected={proposedTab === cl.id}
                  className={`dy-tab${proposedTab === cl.id ? ' active' : ''}`}
                  style={
                    proposedTab === cl.id
                      ? { background: cl.color || '#FFDC58', color: '#000000' }
                      : undefined
                  }
                  onClick={() => {
                    setProposedTab(cl.id);
                    setProposedSub('all');
                  }}
                >
                  {cl.emoji} {CLUSTER_SHORT[cl.id] || cl.label.split('·')[0].trim()}{' '}
                  <span className="dy-tab-count">{cl.inbox_count}</span>
                </button>
              ))}
            </div>
          </div>

          {selectedProposedCluster && (selectedProposedCluster.sub_niches || []).length > 0 && (
            <div className="dy-sub-bar">
              <span className="dy-sub-label">Nhánh:</span>
              <button
                type="button"
                className={`dy-sub-pill${proposedSub === 'all' ? ' active' : ''}`}
                onClick={() => setProposedSub('all')}
              >
                Tất cả ({selectedProposedCluster.top_videos?.length || 0})
              </button>
              {selectedProposedCluster.sub_niches.map((sn) => (
                <button
                  key={sn.id}
                  type="button"
                  className={`dy-sub-pill${proposedSub === sn.id ? ' active' : ''}`}
                  onClick={() => setProposedSub(sn.id)}
                >
                  {sn.label} ({sn.inbox_count})
                </button>
              ))}
            </div>
          )}

          <VideoTable
            videos={visibleProposed}
            emptyText="Chưa có video mới trong nhóm này."
            updatingId={updatingId}
            onCopyCode={copyCode}
            onToggleReject={toggleReject}
          />
        </div>

        {/* HỘP BÀI ĐĂNG — 3 TRẠNG THÁI (Trong kho · Đã dựng · Đã loại), CẤU TRÚC BẢNG HỆT NHƯ ĐỀ XUẤT */}
        <div className="dy-vault" ref={vaultRef}>
          <div className="dy-section-head">
            <h2>Bài đăng</h2>
            <div className="dy-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={activeBucket === 'inbox'}
                className={`dy-tab t-inbox${activeBucket === 'inbox' ? ' active' : ''}`}
                onClick={() => setActiveBucket('inbox')}
              >
                📦 Trong kho <span className="dy-tab-count">{bucketCounts.inbox}</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeBucket === 'rendered'}
                className={`dy-tab t-rendered${activeBucket === 'rendered' ? ' active' : ''}`}
                onClick={() => setActiveBucket('rendered')}
              >
                🎬 Đã dựng <span className="dy-tab-count">{bucketCounts.rendered}</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeBucket === 'rejected'}
                className={`dy-tab t-rejected${activeBucket === 'rejected' ? ' active' : ''}`}
                onClick={() => setActiveBucket('rejected')}
              >
                🏷️ Đã loại <span className="dy-tab-count">{bucketCounts.rejected}</span>
              </button>
            </div>
          </div>

          <div className="dy-filter-bar">
            <div className="dy-filter-controls">
              <FunnelIcon weight="bold" className="dy-filter-icon" />
              <select
                aria-label="Lọc theo chủ đề"
                value={filterCluster}
                onChange={(e) => {
                  setFilterCluster(e.target.value);
                  setFilterChannel('all');
                }}
                className="dy-select"
              >
                <option value="all">Tất cả chủ đề</option>
                {clusters.map((cl) => (
                  <option key={cl.id} value={cl.id}>
                    {cl.emoji} {CLUSTER_SHORT[cl.id] || cl.label}
                  </option>
                ))}
              </select>

              <select
                aria-label="Lọc theo kênh"
                value={filterChannel}
                onChange={(e) => setFilterChannel(e.target.value)}
                className="dy-select dy-select-channel"
              >
                <option value="all">Tất cả kênh ({channelOptions.length})</option>
                {channelOptions.map((ch) => (
                  <option key={ch.id} value={ch.id}>
                    {ch.label}
                  </option>
                ))}
              </select>

              {(filterCluster !== 'all' || filterChannel !== 'all') && (
                <button
                  type="button"
                  className="dy-btn-sm accent dy-clear-filter"
                  onClick={() => {
                    setFilterCluster('all');
                    setFilterChannel('all');
                  }}
                >
                  Xóa lọc <XIcon weight="bold" />
                </button>
              )}
            </div>

            <input
              className="dy-search"
              type="search"
              placeholder="Tìm tiêu đề, mã DY-, tên kênh…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          {activeBucket === 'rejected' && (
            <div className="dy-note-banner">
              🏷️ <strong>Ghi chú:</strong> “Đã loại” chỉ ẩn video khỏi mục <strong>Đề xuất dựng tiếp</strong> — video
              vẫn nằm trong kho và có thể gửi mã cho Muse dựng bất cứ lúc nào. Bấm <strong>Khôi phục</strong> để đưa
              lại vào hàng đề xuất.
            </div>
          )}

          <VideoTable
            videos={visibleVideos}
            emptyText="Không có bài đăng nào trong mục này theo bộ lọc hiện tại."
            updatingId={updatingId}
            onCopyCode={copyCode}
            onToggleReject={toggleReject}
          />
        </div>
      </section>

      {toast && (
        <div className="dy-toast" role="status">
          {toast}
        </div>
      )}
    </div>
  );
}
