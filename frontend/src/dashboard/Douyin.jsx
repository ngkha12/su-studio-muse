import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowsClockwiseIcon,
  ArrowSquareOutIcon,
  CaretDownIcon,
  CaretRightIcon,
  CheckCircleIcon,
  CopyIcon,
  CurrencyDollarIcon,
  FilmStripIcon,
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
  return d.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric' });
}

function fmtDur(sec) {
  if (sec == null || sec === '') return '—';
  const s = Math.max(0, Math.round(Number(sec)));
  return s >= 60 ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}` : `${s}s`;
}

export default function Douyin({ request }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [expanded, setExpanded] = useState(() => new Set(['food', 'life_aff', 'pets']));
  const [proposedCluster, setProposedCluster] = useState('balanced'); // balanced | food | life_aff | pets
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
    setTimeout(() => setToast((cur) => (cur === msg ? '' : cur)), 2600);
  }

  async function copyText(text, label) {
    try {
      await navigator.clipboard.writeText(text);
      showToast(label || 'Đã copy lệnh gọi Muse!');
    } catch {
      showToast('Không copy được — hãy copy thủ công.');
    }
  }

  async function load(quiet = false) {
    if (!quiet) setLoading(true);
    try {
      const res = await request('/douyin', 'GET');
      if (res) setData(res);
      setError('');
    } catch (err) {
      setError(err.message || 'Không tải được dữ liệu Douyin.');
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
          ? `Đã gắn nhãn Reject cho ${video.short_code} (vẫn giữ trong kho)`
          : `Đã đưa ${video.short_code} về lại kho sẵn sàng render`,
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
    vaultRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  const allVideos = data?.videos || [];
  const clusters = data?.clusters || [];
  const kpis = data?.kpis || {};
  const proposed = data?.proposed_posts || { summary_note: '', balanced: [], by_cluster: [] };

  const selectedProposedClusterObj = useMemo(
    () => (proposed.by_cluster || []).find((c) => c.id === proposedCluster) || null,
    [proposed.by_cluster, proposedCluster],
  );

  const visibleProposed = useMemo(() => {
    if (proposedCluster === 'balanced') return proposed.balanced || [];
    if (!selectedProposedClusterObj) return [];
    if (proposedSub === 'all') return selectedProposedClusterObj.top_videos || [];
    const subObj = (selectedProposedClusterObj.sub_niches || []).find((s) => s.id === proposedSub);
    return subObj ? subObj.videos || [] : [];
  }, [proposed.balanced, proposedCluster, proposedSub, selectedProposedClusterObj]);

  const filteredBase = useMemo(() => {
    const q = search.trim().toLowerCase();
    return allVideos.filter((v) => {
      if (filterCluster !== 'all' && v.cluster !== filterCluster) return false;
      if (filterChannel !== 'all' && v.channel_id !== filterChannel) return false;
      if (!q) return true;
      return (
        v.short_code.toLowerCase().includes(q) ||
        v.summary_vi.toLowerCase().includes(q) ||
        v.title.toLowerCase().includes(q) ||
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
          Đang tải kho Douyin Studio & Manifest 15 kênh…
        </div>
      </div>
    );
  }

  return (
    <div className="dy-wrap">
      <div className="heading row" style={{ margin: '26px 0 4px' }}>
        <div>
          <h1>Phòng dựng Douyin</h1>
          <p>
            Manifest {kpis.total_channels || 0} kênh tủ · Nguồn kho:{' '}
            <strong>{data?.source === 'supabase' ? 'Supabase Live' : data?.source || 'Local'}</strong>
            {kpis.last_crawl_at ? ` · Quét gần nhất ${fmtDate(kpis.last_crawl_at)}` : ''}
          </p>
        </div>
        <div className="actions">
          <button className="btn" disabled={loading} onClick={() => load()}>
            <ArrowsClockwiseIcon className={loading ? 'spin' : ''} />
            Làm mới
          </button>
          <button
            className="btn primary"
            onClick={() =>
              copyText(
                '.venv/bin/python -m douyin.src.cli --config-json \'{"run_max_requests":15,"send_telegram":false}\' crawl --slot all',
                'Đã copy lệnh kéo max 20 video/kênh (im lặng vào kho)!',
              )
            }
          >
            <CopyIcon />
            Copy lệnh kéo kho
          </button>
        </div>
      </div>

      {error && (
        <p className="warning" role="alert">
          {error}
        </p>
      )}

      {/* KHỐI 1: 4 THẺ KPI (Tổng kênh · Các chủ đề · Video đã render · Chi phí / Request) */}
      <section className="dy-kpis" aria-label="Chỉ số tổng quan Douyin">
        <div className="dy-kpi kpi-yellow">
          <div className="dy-kpi-label">
            <span>Tổng kênh</span>
            <TelevisionIcon weight="bold" />
          </div>
          <div className="dy-kpi-value">{kpis.total_channels ?? 0}</div>
          <div className="dy-kpi-sub">Đã ghim 15/15 sec_user_id · 20 video/req</div>
        </div>

        <div className="dy-kpi kpi-blue">
          <div className="dy-kpi-label">
            <span>Các chủ đề</span>
            <SparkleIcon weight="bold" />
          </div>
          <div className="dy-kpi-value">{kpis.total_clusters ?? 0}</div>
          <div className="dy-kpi-sub">Ẩm thực · Đời sống/Aff · Thú cưng</div>
        </div>

        <div className="dy-kpi kpi-lime">
          <div className="dy-kpi-label">
            <span>Video đã render</span>
            <CheckCircleIcon weight="bold" />
          </div>
          <div className="dy-kpi-value">{kpis.rendered_videos ?? 0}</div>
          <div className="dy-kpi-sub">
            Tự cập nhật khi Muse chạy studio-render · Kho còn {kpis.inbox_videos ?? 0}
          </div>
        </div>

        <div className="dy-kpi kpi-coral">
          <div className="dy-kpi-label">
            <span>Chi phí / Request</span>
            <CurrencyDollarIcon weight="bold" />
          </div>
          <div className="dy-kpi-value">${Number(kpis.estimated_cost_usd || 0).toFixed(3)}</div>
          <div className="dy-kpi-sub">
            Tổng {kpis.requests_total ?? 0} req · Hôm nay {kpis.requests_today ?? 0}/{kpis.daily_max_requests ?? 30} req
          </div>
        </div>
      </section>

      {/* KHỐI 2+3 GỘP GỌN: CLUSTER CHỦ ĐỀ -> EXPAND THẲNG RA KÊNH */}
      <section>
        <div className="dy-section-head" style={{ marginBottom: 12 }}>
          <h2>Manifest kênh theo chủ đề</h2>
          <div className="actions">
            <button
              className="dy-btn-sm"
              onClick={() => setExpanded(new Set(clusters.map((c) => c.id)))}
            >
              Mở tất cả
            </button>
            <button className="dy-btn-sm" onClick={() => setExpanded(new Set())}>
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
                    <span className="dy-pill p-rendered">🎬 Đã render: {cl.rendered_count}</span>
                    <span className="dy-pill p-inbox">📦 Kho: {cl.inbox_count}</span>
                    <span className="dy-pill p-rejected">🏷️ Reject: {cl.rejected_count}</span>
                    {isOpen ? <CaretDownIcon weight="bold" /> : <CaretRightIcon weight="bold" />}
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
                          <div>
                            <div className="dy-ch-vi">{ch.name_vi}</div>
                            <div className="dy-ch-zh">{ch.name}</div>
                          </div>
                          {ch.douyin_url && (
                            <a
                              className="dy-btn-sm"
                              href={ch.douyin_url}
                              target="_blank"
                              rel="noreferrer"
                              title="Mở trang Douyin gốc"
                            >
                              Douyin <ArrowSquareOutIcon />
                            </a>
                          )}
                        </div>

                        {ch.content_summary_vi && (
                          <p className="dy-ch-summary">{ch.content_summary_vi}</p>
                        )}

                        <div className="dy-ch-meta">
                          <span className="dy-pill p-rendered">Render: {ch.rendered_count}</span>
                          <span className="dy-pill p-inbox">Kho: {ch.inbox_count}</span>
                          <span className="dy-pill p-rejected">Reject: {ch.rejected_count}</span>
                          <span className="dy-pill p-neutral">🎙️ {ch.voice_hint}</span>
                        </div>

                        <div className="dy-ch-actions">
                          <button
                            type="button"
                            className="dy-btn-sm blue"
                            onClick={() => focusChannel(ch)}
                          >
                            <FolderOpenIcon weight="bold" />
                            Xem kho ({ch.total_count})
                          </button>
                          <button
                            type="button"
                            className="dy-btn-sm accent"
                            onClick={() =>
                              copyText(
                                `Dựng giúp tôi 1 video mới nhất chưa làm của kênh "${ch.name_vi}" (${ch.name}) dùng giọng ${ch.voice_hint}: chạy pick --channel "${ch.name}" --approve rồi run-approved và studio-render --send-telegram.`,
                                `Đã copy lệnh gọi Muse dựng kênh ${ch.name_vi}`,
                              )
                            }
                          >
                            <FilmStripIcon weight="bold" />
                            Gọi Muse dựng
                          </button>
                          <button
                            type="button"
                            className="dy-btn-sm"
                            onClick={() =>
                              copyText(
                                `.venv/bin/python -m douyin.src.cli --config-json '{"billboards":["channels"],"channel_names":["${ch.name}"],"run_max_requests":1,"send_telegram":false}' crawl --older`,
                                `Đã copy lệnh đào thêm 20 tập cũ kênh ${ch.name_vi}`,
                              )
                            }
                            title="Đào thêm 20 video cũ hơn bằng max_cursor (1 req)"
                          >
                            +20 tập cũ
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

      {/* KHỐI 4: KHO VIDEO CHI TIẾT — gồm hộp Proposed Posts tách biệt + bảng 3 section */}
      <section className="dy-vault-stack" ref={vaultRef} aria-label="Kho video Douyin">
        {/* HỘP RIÊNG: PROPOSED POSTS (Mới nhất + Đa dạng theo 3 nội dung & sub-nội dung) */}
        <div className="dy-proposed-box" aria-label="Proposed Posts đề xuất dựng">
          <div className="dy-proposed-head">
            <div>
              <div className="dy-proposed-title-row">
                <span className="dy-proposed-tag">✨ PROPOSED POSTS</span>
                <h2>Đề xuất dựng tiếp (Mới nhất · Cân bằng đa dạng)</h2>
              </div>
              {proposed.summary_note && <p className="dy-proposed-note">{proposed.summary_note}</p>}
            </div>
            <div className="dy-proposed-cluster-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={proposedCluster === 'balanced'}
                className={`dy-pill-btn${proposedCluster === 'balanced' ? ' active' : ''}`}
                onClick={() => {
                  setProposedCluster('balanced');
                  setProposedSub('all');
                }}
              >
                ⚖️ Cân bằng ({(proposed.balanced || []).length})
              </button>
              {(proposed.by_cluster || []).map((cl) => (
                <button
                  key={cl.id}
                  type="button"
                  role="tab"
                  aria-selected={proposedCluster === cl.id}
                  className={`dy-pill-btn${proposedCluster === cl.id ? ' active' : ''}`}
                  style={proposedCluster === cl.id ? { background: cl.color || '#FFDC58', color: '#000' } : undefined}
                  onClick={() => {
                    setProposedCluster(cl.id);
                    setProposedSub('all');
                  }}
                >
                  {cl.emoji} {cl.label.split('·')[0].trim()} ({cl.inbox_count})
                </button>
              ))}
            </div>
          </div>

          {/* Sub-nội dung bên trong từng cụm khi chọn 1 trong 3 nội dung */}
          {selectedProposedClusterObj && (selectedProposedClusterObj.sub_niches || []).length > 0 && (
            <div className="dy-sub-bar">
              <span className="dy-sub-label">Sub-nội dung:</span>
              <button
                type="button"
                className={`dy-sub-pill${proposedSub === 'all' ? ' active' : ''}`}
                onClick={() => setProposedSub('all')}
              >
                Tất cả ({selectedProposedClusterObj.top_videos?.length || 0})
              </button>
              {selectedProposedClusterObj.sub_niches.map((sn) => (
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

          {visibleProposed.length === 0 ? (
            <div className="dy-empty" style={{ padding: '22px 12px' }}>
              Chưa có video mới chưa render trong nhóm này — hãy kéo thêm hoặc chọn nhóm khác.
            </div>
          ) : (
            <div className="dy-proposed-grid">
              {visibleProposed.map((v) => (
                <article key={v.aweme_id} className="dy-prop-card">
                  <div className="dy-prop-top">
                    <div className="dy-prop-badges">
                      <span className="dy-code">{v.short_code}</span>
                      <span
                        className="dy-pill"
                        style={{ background: v.cluster_color || '#FFDC58', fontSize: 11 }}
                      >
                        {v.cluster_emoji} {v.sub_niche_label}
                      </span>
                    </div>
                    <span className="dy-prop-dur">
                      {fmtDur(v.duration_seconds)}
                      {v.split_hint ? ' · ✂️' : ''}
                    </span>
                  </div>

                  <div className="dy-prop-title" title={v.summary_vi}>
                    {v.summary_vi}
                  </div>

                  <div className="dy-prop-meta">
                    <strong>{v.channel_name_vi}</strong>
                    <span>· {fmtDate(v.published_at)}</span>
                  </div>

                  <div className="dy-prop-reason">{v.proposal_badge}</div>

                  <div className="dy-prop-actions">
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
                      className="dy-btn-sm accent"
                      onClick={() =>
                        copyText(
                          `Dựng giúp tôi video ${v.short_code} (${v.channel_name_vi} · ${v.sub_niche_label}): chạy predub ${v.short_code} rồi studio-init + studio-render ${v.short_code} --voice ${v.voice_hint || 'nam_hong_bien'} --send-telegram.`,
                          `Đã copy lệnh dựng ${v.short_code} cho Muse!`,
                        )
                      }
                    >
                      <CopyIcon weight="bold" />
                      Copy gửi Muse
                    </button>
                    <button
                      type="button"
                      className="dy-btn-sm coral"
                      disabled={updatingId === v.aweme_id}
                      onClick={() => toggleReject(v)}
                      title="Gắn nhãn Reject (vẫn giữ trong kho) và đổi đề xuất khác"
                    >
                      <TagIcon weight="bold" />
                      Reject
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )}
        </div>

        {/* BẢNG KHO CHI TIẾT 3 SECTION (Mới kéo vào kho · Đã render · Đã reject) */}
        <div className="dy-vault">
        <div className="dy-section-head">
          <h2>Kho video sẵn sàng render</h2>
          <div className="dy-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={activeBucket === 'inbox'}
              className={`dy-tab t-inbox${activeBucket === 'inbox' ? ' active' : ''}`}
              onClick={() => setActiveBucket('inbox')}
            >
              📦 Mới kéo vào kho <span className="dy-tab-count">{bucketCounts.inbox}</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeBucket === 'rendered'}
              className={`dy-tab t-rendered${activeBucket === 'rendered' ? ' active' : ''}`}
              onClick={() => setActiveBucket('rendered')}
            >
              🎬 Đã render <span className="dy-tab-count">{bucketCounts.rendered}</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeBucket === 'rejected'}
              className={`dy-tab t-rejected${activeBucket === 'rejected' ? ' active' : ''}`}
              onClick={() => setActiveBucket('rejected')}
            >
              🏷️ Đã reject <span className="dy-tab-count">{bucketCounts.rejected}</span>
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
                Kênh: {selectedChannelLabel} <XIcon weight="bold" />
              </button>
            )}
          </div>

          <input
            className="dy-search"
            type="search"
            placeholder="Tìm tiêu đề tiếng Việt, mã DY-, tên kênh…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        {activeBucket === 'rejected' && (
          <div className="dy-note-banner">
            🏷️ <strong>Lưu ý:</strong> "Đã reject" chỉ là nhãn đánh dấu — video vẫn nằm nguyên trong kho. Khi bro
            yêu cầu mã <code>DY-XXXXXX</code> bất kỳ, Muse vẫn dựng bình thường!
          </div>
        )}

        <div className="dy-table-scroll">
          {visibleVideos.length === 0 ? (
            <div className="dy-empty">
              Chưa có video nào trong mục này theo bộ lọc hiện tại.
            </div>
          ) : (
            <table className="dy-table">
              <thead>
                <tr>
                  <th>Mã</th>
                  <th>Kênh</th>
                  <th>Nội dung (Tiếng Việt)</th>
                  <th>Ngày đăng</th>
                  <th>Thời lượng</th>
                  <th>Link</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {visibleVideos.map((v) => (
                  <tr key={v.aweme_id}>
                    <td>
                      <span className="dy-code">{v.short_code}</span>
                    </td>
                    <td>
                      <div style={{ fontWeight: 800 }}>{v.channel_name_vi}</div>
                      <div style={{ fontSize: 11.5, color: 'var(--muted)' }}>{v.channel_name}</div>
                    </td>
                    <td>
                      <div className="dy-vid-title">{v.summary_vi}</div>
                      {v.title && v.title !== v.summary_vi && (
                        <div className="dy-vid-zh">{v.title}</div>
                      )}
                    </td>
                    <td style={{ whiteSpace: 'nowrap', fontWeight: 700 }}>{fmtDate(v.published_at)}</td>
                    <td style={{ whiteSpace: 'nowrap', fontWeight: 800 }}>{fmtDur(v.duration_seconds)}</td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <div style={{ display: 'flex', gap: 6 }}>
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
                      </div>
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <div style={{ display: 'flex', gap: 6 }}>
                        <button
                          type="button"
                          className="dy-btn-sm accent"
                          onClick={() =>
                            copyText(
                              `Dựng giúp tôi video ${v.short_code} (${v.channel_name_vi}): chạy predub ${v.short_code} rồi studio-init + studio-render ${v.short_code} --send-telegram.`,
                              `Đã copy lệnh dựng ${v.short_code}`,
                            )
                          }
                        >
                          <FilmStripIcon weight="bold" />
                          Dựng
                        </button>
                        {v.bucket !== 'rendered' && (
                          <button
                            type="button"
                            className={`dy-btn-sm${v.bucket === 'rejected' ? ' lime' : ' coral'}`}
                            disabled={updatingId === v.aweme_id}
                            onClick={() => toggleReject(v)}
                            title={v.bucket === 'rejected' ? 'Bỏ nhãn reject, đưa lại về kho' : 'Gắn nhãn reject (vẫn giữ trong kho)'}
                          >
                            <TagIcon weight="bold" />
                            {v.bucket === 'rejected' ? 'Về kho' : 'Reject'}
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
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
