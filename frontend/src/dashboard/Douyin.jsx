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

export default function Douyin({ request }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [expanded, setExpanded] = useState(() => new Set(['food']));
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

  async function load(quiet = false) {
    if (!quiet) setLoading(true);
    try {
      const res = await request('/douyin', 'GET');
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
          ? `Đã chuyển ${video.short_code} sang mục Tạm loại`
          : `Đã đưa ${video.short_code} về lại mục Chờ dựng`,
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
  const kpis = data?.kpis || {};
  const proposed = data?.proposed_posts || { summary_note: '', balanced: [], by_cluster: [] };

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

  const selectedChannelLabel = useMemo(() => {
    if (filterChannel === 'all') return '';
    for (const cl of clusters) {
      const found = cl.channels.find((c) => c.id === filterChannel);
      if (found) return found.name_vi;
    }
    return filterChannel;
  }, [clusters, filterChannel]);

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
            Quản lý {kpis.total_channels || 0} kênh nguồn, đề xuất sản xuất và kho video chờ dựng
            {kpis.last_crawl_at ? ` · Quét gần nhất ${fmtDate(kpis.last_crawl_at)}` : ''}
          </p>
        </div>
        <div className="actions">
          <button className="btn" disabled={loading} onClick={() => load()}>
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
          <div className="dy-kpi-value">{kpis.total_clusters ?? 0}</div>
          <div className="dy-kpi-sub">Ẩm thực · Đời sống & Sản phẩm · Thú cưng</div>
        </div>

        <div className="dy-kpi kpi-lime">
          <div className="dy-kpi-label">
            <span>Video đã dựng</span>
            <CheckCircleIcon weight="bold" />
          </div>
          <div className="dy-kpi-value">{kpis.rendered_videos ?? 0}</div>
          <div className="dy-kpi-sub">
            Muse chủ động cập nhật · Kho chờ {kpis.inbox_videos ?? 0} video
          </div>
        </div>

        <div className="dy-kpi kpi-coral">
          <div className="dy-kpi-label">
            <span>Chi phí thu thập</span>
            <CurrencyDollarIcon weight="bold" />
          </div>
          <div className="dy-kpi-value">${Number(kpis.estimated_cost_usd || 0).toFixed(3)}</div>
          <div className="dy-kpi-sub">
            Tổng {kpis.requests_total ?? 0} lượt · Hôm nay {kpis.requests_today ?? 0}/{kpis.daily_max_requests ?? 30}
          </div>
        </div>
      </section>

      {/* KHỐI 2+3 GỘP GỌN: DANH SÁCH KÊNH THEO CHỦ ĐỀ (NHÃN PHẲNG - NÚT CÓ VIỀN BÓNG RÕ RÀNG) */}
      <section>
        <div className="dy-section-head" style={{ marginBottom: 12 }}>
          <h2>Danh sách kênh theo chủ đề</h2>
          <div className="actions">
            <button
              type="button"
              className="dy-btn-sm"
              onClick={() => setExpanded(new Set(clusters.map((c) => c.id)))}
            >
              Mở tất cả
            </button>
            <button type="button" className="dy-btn-sm" onClick={() => setExpanded(new Set())}>
              Thu gọn
            </button>
          </div>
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
                    <span className="dy-meta-tag t-wait">Chờ dựng: {cl.inbox_count}</span>
                    <span className="dy-meta-tag t-muted">Tạm loại: {cl.rejected_count}</span>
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
                            <div className="dy-ch-zh">{ch.name}</div>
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

                        {/* Nhãn thông tin tĩnh (phẳng, không bóng -> không nhầm với nút bấm) */}
                        <div className="dy-ch-meta">
                          <span className="dy-meta-tag">{ch.sub_niche_label}</span>
                          <span className="dy-meta-tag t-done">Đã dựng: {ch.rendered_count}</span>
                          <span className="dy-meta-tag t-wait">Chờ dựng: {ch.inbox_count}</span>
                        </div>

                        {/* Nút chức năng duy nhất rõ ràng */}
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

      {/* KHỐI 4: KHO VIDEO — gồm Hộp Đề xuất dựng tiếp (dạng bảng) + Bảng Kho chi tiết 3 trạng thái */}
      <section className="dy-vault-stack" aria-label="Kho video Douyin">
        {/* HỘP RIÊNG BIỆT: ĐỀ XUẤT DỰNG TIẾP (DẠNG BẢNG, MỚI NHẤT + ĐA DẠNG) */}
        <div className="dy-proposed-box" aria-label="Đề xuất dựng tiếp">
          <div className="dy-section-head">
            <div>
              <div className="dy-proposed-title-row">
                <span className="dy-kicker">ĐỀ XUẤT</span>
                <h2>Đề xuất dựng tiếp</h2>
              </div>
              {proposed.summary_note && <p className="dy-proposed-note">{proposed.summary_note}</p>}
            </div>

            {/* Dùng đồng bộ cùng bộ tab gọn như phía dưới */}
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

          {/* Thanh chọn nhánh nội dung con khi đang xem 1 trong 3 chủ đề */}
          {selectedProposedCluster && (selectedProposedCluster.sub_niches || []).length > 0 && (
            <div className="dy-sub-bar">
              <span className="dy-sub-label">Nhánh nội dung:</span>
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

          <div className="dy-table-scroll">
            {visibleProposed.length === 0 ? (
              <div className="dy-empty">Chưa có video mới trong nhóm này.</div>
            ) : (
              <table className="dy-table">
                <colgroup>
                  <col style={{ width: 128 }} />
                  <col style={{ width: 175 }} />
                  <col style={{ width: 185 }} />
                  <col />
                  <col style={{ width: 92 }} />
                  <col style={{ width: 82 }} />
                  <col style={{ width: 178 }} />
                </colgroup>
                <thead>
                  <tr>
                    <th>Mã (bấm copy)</th>
                    <th>Nhánh nội dung</th>
                    <th>Kênh</th>
                    <th>Tiêu đề rút gọn</th>
                    <th>Ngày đăng</th>
                    <th>Thời lượng</th>
                    <th>Thao tác</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleProposed.map((v) => {
                    const cap = cleanCaption(v.summary_vi);
                    return (
                      <tr key={v.aweme_id}>
                        <td>
                          <button
                            type="button"
                            className="dy-code-btn"
                            onClick={() => copyCode(v.short_code)}
                            title="Bấm để sao chép mã gửi cho Muse"
                          >
                            <CopyIcon size={12} weight="bold" />
                            {v.short_code}
                          </button>
                        </td>
                        <td>
                          <span className="dy-meta-tag">
                            {v.cluster_emoji} {v.sub_niche_label}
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
                            <button
                              type="button"
                              className="dy-btn-sm coral"
                              disabled={updatingId === v.aweme_id}
                              onClick={() => toggleReject(v)}
                              title="Chuyển sang Tạm loại và đổi đề xuất khác"
                            >
                              <TagIcon weight="bold" />
                              Loại
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        </div>

        {/* BẢNG CHI TIẾT KHO VIDEO — 3 TRẠNG THÁI (Chờ dựng · Đã dựng · Tạm loại) */}
        <div className="dy-vault" ref={vaultRef}>
          <div className="dy-section-head">
            <h2>Danh sách video trong kho</h2>
            <div className="dy-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={activeBucket === 'inbox'}
                className={`dy-tab t-inbox${activeBucket === 'inbox' ? ' active' : ''}`}
                onClick={() => setActiveBucket('inbox')}
              >
                📦 Chờ dựng <span className="dy-tab-count">{bucketCounts.inbox}</span>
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
                🏷️ Tạm loại <span className="dy-tab-count">{bucketCounts.rejected}</span>
              </button>
            </div>
          </div>

          <div className="dy-filter-bar">
            <div className="actions" style={{ flexWrap: 'wrap' }}>
              <FunnelIcon weight="bold" />
              <select
                value={filterCluster}
                onChange={(e) => {
                  setFilterCluster(e.target.value);
                  setFilterChannel('all');
                }}
                style={{ padding: '7px 10px', background: 'var(--soft)', color: 'var(--text)', fontWeight: 800 }}
              >
                <option value="all">Tất cả chủ đề</option>
                {clusters.map((cl) => (
                  <option key={cl.id} value={cl.id}>
                    {cl.emoji} {cl.label}
                  </option>
                ))}
              </select>

              {filterChannel !== 'all' && (
                <button
                  type="button"
                  className="dy-btn-sm accent"
                  onClick={() => setFilterChannel('all')}
                >
                  Đang lọc: {selectedChannelLabel} <XIcon weight="bold" />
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
              🏷️ <strong>Ghi chú:</strong> “Tạm loại” chỉ là nhãn phân loại — video vẫn giữ nguyên trong kho. Khi cần
              dựng lại, chỉ cần bấm sao chép mã <strong>DY-…</strong> gửi cho Muse.
            </div>
          )}

          <div className="dy-table-scroll">
            {visibleVideos.length === 0 ? (
              <div className="dy-empty">Không có video nào trong mục này theo bộ lọc hiện tại.</div>
            ) : (
              <table className="dy-table">
                <colgroup>
                  <col style={{ width: 128 }} />
                  <col style={{ width: 195 }} />
                  <col />
                  <col style={{ width: 92 }} />
                  <col style={{ width: 82 }} />
                  <col style={{ width: 190 }} />
                </colgroup>
                <thead>
                  <tr>
                    <th>Mã (bấm copy)</th>
                    <th>Kênh</th>
                    <th>Tiêu đề rút gọn</th>
                    <th>Ngày đăng</th>
                    <th>Thời lượng</th>
                    <th>Thao tác</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleVideos.map((v) => {
                    const cap = cleanCaption(v.summary_vi);
                    return (
                      <tr key={v.aweme_id}>
                        <td>
                          <button
                            type="button"
                            className="dy-code-btn"
                            onClick={() => copyCode(v.short_code)}
                            title="Bấm để sao chép mã video"
                          >
                            <CopyIcon size={12} weight="bold" />
                            {v.short_code}
                          </button>
                        </td>
                        <td>
                          <div className="dy-cell-clip" style={{ fontWeight: 800 }} title={v.channel_name_vi}>
                            {v.channel_name_vi}
                          </div>
                          <div className="dy-cell-sub">{v.sub_niche_label}</div>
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
                                onClick={() => toggleReject(v)}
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
            )}
          </div>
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
