export const format = (value) => (value == null ? '—' : value.toLocaleString('vi-VN'));
export const signed = (value) => (value > 0 ? '+' : '') + format(value);
export const vnDate = (value, time = false) =>
  new Date(value).toLocaleString('vi-VN', {
    timeZone: 'Asia/Ho_Chi_Minh',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    ...(time && { hour: '2-digit', minute: '2-digit' }),
  });
export const offset = (day, n) => new Date(Date.parse(day) + n * 86400000).toISOString().slice(0, 10);

// Only compare like-for-like sets of channels. Absence is never a zero.
export function totals(accounts) {
  const days = new Map();
  const keys = ['followers', 'likes', 'posts', 'views', 'shares'];
  for (const account of accounts) {
    for (const row of account.history) {
      let total = days.get(row.day);
      if (!total) {
        total = { count: 0, counts: { followers: 0, likes: 0, posts: 0, views: 0, shares: 0 } };
        for (const k of keys) total[k] = 0;
        days.set(row.day, total);
      }
      for (const key of keys) {
        const val = row[key];
        if (val != null && Number.isFinite(Number(val))) {
          total[key] += Number(val);
          total.counts[key]++;
        }
      }
      total.count++;
    }
  }
  const result = new Map();
  for (const [day, entry] of days) {
    if (entry.count !== accounts.length) continue;
    const out = { count: entry.count };
    for (const key of keys) {
      out[key] = entry.counts[key] === accounts.length ? entry[key] : null;
    }
    result.set(day, out);
  }
  return result;
}

export function dailyDelta(accounts, today, metric) {
  const values = totals(accounts);
  const now = values.get(today)?.[metric];
  const yest = values.get(offset(today, -1))?.[metric];
  if (now != null && yest != null) return { value: now - yest, label: 'so với hôm qua' };
  // Nếu hôm nay chưa có snapshot (ví dụ đầu ngày), so sánh mốc gần nhất với ngày liền trước.
  const days = [...values.keys()].filter((d) => d <= today && values.get(d)?.[metric] != null).sort();
  const last = days.at(-1);
  if (last && last !== today) {
    const prev = values.get(offset(last, -1))?.[metric];
    if (prev != null) return { value: values.get(last)[metric] - prev, label: 'so với ngày trước' };
  }
  return { value: null, label: 'so với hôm qua' };
}

export function metricChartSeries(accounts, today, count, key, videoField) {
  const hist = series(accounts, today, count, key, 0);
  if (!videoField) return hist;
  const fallback = videoMetricSeries(accounts, today, count, videoField);
  return hist.map((pt, i) => (pt.value != null ? pt : fallback[i]));
}

export function series(accounts, today, count, metric, lag = 0) {
  const values = totals(accounts);
  return Array.from({ length: count }, (_, i) => {
    const day = offset(today, i + 1 - count);
    const now = values.get(day)?.[metric];
    const before = lag ? values.get(offset(day, -lag))?.[metric] : 0;
    return { day, value: now == null || before == null ? null : now - before };
  });
}

const vnDay = (sec) =>
  new Date(sec * 1000).toLocaleDateString('en-CA', { timeZone: 'Asia/Ho_Chi_Minh' });

export function totalVideoMetric(accounts, field) {
  let sum = 0;
  let found = false;
  for (const a of accounts) {
    for (const v of a.videos || []) {
      const val = Number(v[field]);
      if (Number.isFinite(val)) {
        sum += val;
        found = true;
      }
    }
  }
  return found ? sum : null;
}

export const totalViews = (accounts) => totalVideoMetric(accounts, 'view_count');

export function videoTotals(videos) {
  const sum = { view_count: 0, like_count: 0, comment_count: 0, share_count: 0 };
  for (const v of videos) {
    for (const key of Object.keys(sum)) {
      const n = Number(v[key]);
      if (Number.isFinite(n)) sum[key] += n;
    }
  }
  return { ...sum, like_rate: sum.view_count > 0 ? (sum.like_count / sum.view_count) * 100 : null };
}

export function videoMetricSeries(accounts, today, count, field) {
  const dated = [];
  for (const a of accounts) {
    for (const v of a.videos || []) {
      const val = Number(v[field]);
      if (!Number.isFinite(val)) continue;
      const day = v.create_time ? vnDay(v.create_time) : today;
      dated.push({ day, val });
    }
  }
  if (!dated.length) {
    return Array.from({ length: count }, (_, i) => ({
      day: offset(today, i + 1 - count),
      value: null,
    }));
  }
  dated.sort((a, b) => (a.day < b.day ? -1 : a.day > b.day ? 1 : 0));
  let ptr = 0;
  let running = 0;
  return Array.from({ length: count }, (_, i) => {
    const day = offset(today, i + 1 - count);
    while (ptr < dated.length && dated[ptr].day <= day) {
      running += dated[ptr].val;
      ptr++;
    }
    return { day, value: running };
  });
}

export const viewSeries = (accounts, today, count) => videoMetricSeries(accounts, today, count, 'view_count');

export function channelBoard(accounts, today, days = 0) {
  const cutoff = days > 0 ? offset(today, 1 - days) : null;
  const rows = accounts.map((account, index) => {
    const latest = account.history.at(-1);
    const follow =
      days > 0
        ? series([account], today, 1, 'followers', days)[0].value
        : (latest?.followers ?? null);
    let likes = 0,
      views = 0,
      inWindow = 0;
    for (const v of account.videos || []) {
      if (cutoff) {
        if (!v.create_time || vnDay(v.create_time) < cutoff) continue;
      }
      inWindow++;
      const lc = Number(v.like_count),
        vc = Number(v.view_count);
      if (Number.isFinite(lc)) likes += lc;
      if (Number.isFinite(vc)) views += vc;
    }
    const videoCount =
      days > 0 ? inWindow : Math.max(latest?.posts ?? 0, (account.videos || []).length);
    const likeRate = views > 0 ? (likes / views) * 100 : null;
    return { account, index, latest, follow, likeRate, videoCount, isTopFollow: false, rateRank: null };
  });
  // Sắp xếp cố định giảm dần theo cột Follow.
  rows.sort((a, b) => {
    const af = a.follow == null ? -Infinity : a.follow;
    const bf = b.follow == null ? -Infinity : b.follow;
    if (bf !== af) return bf - af;
    const ar = a.likeRate == null ? -Infinity : a.likeRate;
    const br = b.likeRate == null ? -Infinity : b.likeRate;
    if (br !== ar) return br - ar;
    return a.index - b.index;
  });
  const topFollow = rows.find((r) => r.follow != null && r.follow > 0);
  if (topFollow) topFollow.isTopFollow = true;
  const byRate = rows
    .filter((r) => r.likeRate != null)
    .sort((a, b) => b.likeRate - a.likeRate || a.index - b.index);
  byRate.slice(0, 3).forEach((r, idx) => {
    r.rateRank = idx + 1;
  });
  return rows;
}

export function demo(today) {
  const names = [
    'Chuyện trên Threads',
    'Reddit kể gì?',
    'Data Chuyển Động',
    'Cờ Hay Mỗi Ngày',
    'Đố Vui Cùng Su',
  ];
  const titles = [
    [
      'Lần đầu đi làm, bạn đã tiêu tháng lương đầu tiên thế nào?',
      'Một lời khuyên bạn ước mình biết sớm hơn',
    ],
    ['Ngày tệ nhất lại thành một kỷ niệm đẹp', 'Bí mật của người bạn cùng phòng'],
    ['Top 10 nền kinh tế lớn nhất thế giới qua 30 năm', 'Cuộc đua thị phần trình duyệt web'],
    ['Thí hậu chiếu hết trong 3 nước', 'Đòn ghim khiến đối thủ phải đầu hàng'],
    ['Bạn nhận ra bao nhiêu quốc kỳ trong 15 giây?', 'Đoán tên thành phố qua 3 gợi ý'],
  ];
  return names.map((name, i) => {
    let followers = [42300, 33120, 23560, 18240, 9100][i];
    const history = Array.from({ length: 97 }, (_, j) => {
      followers -= Math.round(
        (100 - i * 16) *
          (0.7 + Math.sin(j * 2.13 + i) * 0.72 + Math.cos(j * 0.56) * 0.53 + (j % 9 === 4 ? 2.3 : 0)),
      );
      const likes = followers * (17 + i * 2) + 52000;
      const views = Math.round(likes * (7.2 - i * 0.45));
      const shares = Math.round(views / 165);
      return {
        day: offset(today, -j),
        followers,
        likes,
        posts: 156 - i * 17 - Math.floor(j * 0.62),
        views,
        shares,
      };
    }).reverse();
    const videos = Array.from({ length: 2 }, (_, j) => {
      const views = [87200, 56270, 181320, 135804, 63453][i] - j * 30572;
      return {
        id: i + '-' + j,
        title: titles[i][j],
        create_time: Date.parse(offset(today, -i - j * 5)) / 1000,
        view_count: views,
        like_count: Math.round(views / (8.7 - i * 0.73)),
        share_count: Math.round(views / 178),
        comment_count: Math.round(views / 216),
      };
    });
    return { id: String(i), name, history, videos, sample: true };
  });
}
