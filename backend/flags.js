// Crisp offline SVG country flags (3:2 aspect) so macOS and Linux CI render identical flags.
// Supports "flag:ru", "ru", or Unicode flag emoji like "🇷🇺".
const FLAG_MAP = {
  ru: [
    ['#FFFFFF', 0, 0, 30, 6.7],
    ['#0039A6', 0, 6.7, 30, 6.7],
    ['#D52B1E', 0, 13.3, 30, 6.7],
  ],
  vn: { bg: '#DA251D', star: ['#FFCD00', 15, 10, 5.2] },
  cn: { bg: '#DE2910', star: ['#FFDE00', 6.5, 6, 3.2], dots: [[11.5, 3], [13.2, 5], [13.2, 7.6], [11.5, 9.6]] },
  us: { us: true },
  jp: { bg: '#FFFFFF', circle: ['#BC002D', 15, 10, 5.6] },
  kr: { kr: true },
  gb: { gb: true },
  fr: [
    ['#002395', 0, 0, 10, 20],
    ['#FFFFFF', 10, 0, 10, 20],
    ['#ED2939', 20, 0, 10, 20],
  ],
  de: [
    ['#000000', 0, 0, 30, 6.7],
    ['#DD0000', 0, 6.7, 30, 6.7],
    ['#FFCE00', 0, 13.3, 30, 6.7],
  ],
  it: [
    ['#009246', 0, 0, 10, 20],
    ['#FFFFFF', 10, 0, 10, 20],
    ['#CE2B37', 20, 0, 10, 20],
  ],
  es: [
    ['#AA151B', 0, 0, 30, 5],
    ['#F1BF00', 0, 5, 30, 10],
    ['#AA151B', 0, 15, 30, 5],
  ],
  in: {
    rects: [
      ['#FF9933', 0, 0, 30, 6.7],
      ['#FFFFFF', 0, 6.7, 30, 6.7],
      ['#138808', 0, 13.3, 30, 6.7],
    ],
    ring: ['#000080', 15, 10, 2.5],
  },
  br: { bg: '#009C3B', diamond: '#FFDF00', circle: ['#002776', 15, 10, 4.2] },
  ca: {
    rects: [
      ['#D80621', 0, 0, 7.5, 20],
      ['#FFFFFF', 7.5, 0, 15, 20],
      ['#D80621', 22.5, 0, 7.5, 20],
    ],
    leaf: true,
  },
  au: { bg: '#012169', canton: true, stars: [[7.5, 14.5], [22, 6], [25, 9.5], [22, 14.5], [19, 10.5]] },
  nz: { bg: '#012169', canton: true, stars: [[22, 5.5], [25, 9], [22, 15], [19, 9.5]], starColor: '#CC142B' },
  ua: [
    ['#0057B7', 0, 0, 30, 10],
    ['#FFD700', 0, 10, 30, 10],
  ],
  pl: [
    ['#FFFFFF', 0, 0, 30, 10],
    ['#DC143C', 0, 10, 30, 10],
  ],
  id: [
    ['#CE1126', 0, 0, 30, 10],
    ['#FFFFFF', 0, 10, 30, 10],
  ],
  nl: [
    ['#AE1C28', 0, 0, 30, 6.7],
    ['#FFFFFF', 0, 6.7, 30, 6.7],
    ['#21468B', 0, 13.3, 30, 6.7],
  ],
  be: [
    ['#000000', 0, 0, 10, 20],
    ['#FDDA24', 10, 0, 10, 20],
    ['#EF3340', 20, 0, 10, 20],
  ],
  at: [
    ['#ED2939', 0, 0, 30, 6.7],
    ['#FFFFFF', 0, 6.7, 30, 6.7],
    ['#ED2939', 0, 13.3, 30, 6.7],
  ],
  ie: [
    ['#169B62', 0, 0, 10, 20],
    ['#FFFFFF', 10, 0, 10, 20],
    ['#FF883E', 20, 0, 10, 20],
  ],
  th: [
    ['#A51931', 0, 0, 30, 3.3],
    ['#F4F5F8', 0, 3.3, 30, 3.3],
    ['#2D2A4A', 0, 6.6, 30, 6.8],
    ['#F4F5F8', 0, 13.4, 30, 3.3],
    ['#A51931', 0, 16.7, 30, 3.3],
  ],
  sg: {
    rects: [
      ['#EF3340', 0, 0, 30, 10],
      ['#FFFFFF', 0, 10, 30, 10],
    ],
    crescent: ['#FFFFFF', 7.5, 5, 3.1],
  },
  my: {
    stripes: ['#CC0001', '#FFFFFF', 10],
    box: ['#010066', 0, 0, 14, 11],
    crescent: ['#FFCC00', 5.8, 5.5, 3.0],
  },
  ph: {
    rects: [
      ['#0038A8', 0, 0, 30, 10],
      ['#CE1126', 0, 10, 30, 10],
    ],
    tri: ['#FFFFFF', '0,0 13,10 0,20'],
    circle: ['#FCD116', 4.6, 10, 2.3],
  },
  se: { bg: '#006AA7', cross: ['#FECC00', 9, 8.5, 3.2] },
  fi: { bg: '#FFFFFF', cross: ['#003580', 9, 8.5, 3.6] },
  dk: { bg: '#C60C30', cross: ['#FFFFFF', 9, 8.5, 3.0] },
  no: { bg: '#BA0C2F', cross: ['#FFFFFF', 8.5, 8, 4.4], innerCross: ['#00205B', 9.5, 9, 2.2] },
  ch: {
    bg: '#D52B1E',
    rects: [
      ['#FFFFFF', 13, 4.5, 4, 11],
      ['#FFFFFF', 9.5, 8, 11, 4],
    ],
  },
  tr: { bg: '#E30A17', crescent: ['#FFFFFF', 12, 10, 4.8], star: ['#FFFFFF', 18.2, 10, 2.1] },
  sa: {
    bg: '#006C35',
    rects: [
      ['#FFFFFF', 7, 8, 16, 2.2],
      ['#FFFFFF', 8, 12.2, 14, 1.4],
    ],
  },
  ae: [
    ['#FF0000', 0, 0, 7.5, 20],
    ['#00732F', 7.5, 0, 22.5, 6.7],
    ['#FFFFFF', 7.5, 6.7, 22.5, 6.7],
    ['#000000', 7.5, 13.3, 22.5, 6.7],
  ],
  il: {
    bg: '#FFFFFF',
    rects: [
      ['#0038B8', 0, 2.2, 30, 2.5],
      ['#0038B8', 0, 15.3, 30, 2.5],
    ],
    ring: ['#0038B8', 15, 10, 3.0],
  },
  ir: [
    ['#239F40', 0, 0, 30, 6.7],
    ['#FFFFFF', 0, 6.7, 30, 6.7],
    ['#DA0000', 0, 13.3, 30, 6.7],
  ],
  pk: {
    rects: [
      ['#FFFFFF', 0, 0, 7.5, 20],
      ['#01411C', 7.5, 0, 22.5, 20],
    ],
    crescent: ['#FFFFFF', 18.5, 10, 4.4],
  },
  mx: {
    rects: [
      ['#006847', 0, 0, 10, 20],
      ['#FFFFFF', 10, 0, 10, 20],
      ['#CE1126', 20, 0, 10, 20],
    ],
    circle: ['#7A5230', 15, 10, 2.2],
  },
  ar: {
    rects: [
      ['#74ACDF', 0, 0, 30, 6.7],
      ['#FFFFFF', 0, 6.7, 30, 6.7],
      ['#74ACDF', 0, 13.3, 30, 6.7],
    ],
    circle: ['#F6B40E', 15, 10, 2.3],
  },
  cl: {
    rects: [
      ['#0039A6', 0, 0, 10, 10],
      ['#FFFFFF', 10, 0, 20, 10],
      ['#D52B1E', 0, 10, 30, 10],
    ],
    star: ['#FFFFFF', 5, 5, 2.6],
  },
  co: [
    ['#FCD116', 0, 0, 30, 10],
    ['#003893', 0, 10, 30, 5],
    ['#CE1126', 0, 15, 30, 5],
  ],
  za: {
    rects: [
      ['#E03C31', 0, 0, 30, 8],
      ['#001489', 0, 12, 30, 8],
      ['#FFFFFF', 0, 7, 30, 6],
      ['#007749', 0, 8.2, 30, 3.6],
    ],
    tri: ['#000000', '0,2.5 9,10 0,17.5'],
  },
  eg: {
    rects: [
      ['#CE1126', 0, 0, 30, 6.7],
      ['#FFFFFF', 0, 6.7, 30, 6.7],
      ['#000000', 0, 13.3, 30, 6.7],
    ],
    circle: ['#C09300', 15, 10, 1.9],
  },
  ng: [
    ['#008751', 0, 0, 10, 20],
    ['#FFFFFF', 10, 0, 10, 20],
    ['#008751', 20, 0, 10, 20],
  ],
  pt: {
    rects: [
      ['#006600', 0, 0, 12, 20],
      ['#FF0000', 12, 0, 18, 20],
    ],
    circle: ['#FFCC00', 12, 10, 3.4],
  },
  gr: {
    stripes: ['#0D5EAF', '#FFFFFF', 9],
    box: ['#0D5EAF', 0, 0, 11.1, 11.1],
    rects: [
      ['#FFFFFF', 4.6, 0, 2, 11.1],
      ['#FFFFFF', 0, 4.6, 11.1, 2],
    ],
  },
  cz: {
    rects: [
      ['#FFFFFF', 0, 0, 30, 10],
      ['#D7141A', 0, 10, 30, 10],
    ],
    tri: ['#11457E', '0,0 14,10 0,20'],
  },
  tw: {
    bg: '#FE0000',
    box: ['#000095', 0, 0, 15, 10],
    circle: ['#FFFFFF', 7.5, 5, 2.8],
  },
  hk: { bg: '#DE2910', circle: ['#FFFFFF', 15, 10, 3.8] },
  kp: {
    rects: [
      ['#024FA2', 0, 0, 30, 3.5],
      ['#FFFFFF', 0, 3.5, 30, 1],
      ['#ED1C27', 0, 4.5, 30, 11],
      ['#FFFFFF', 0, 15.5, 30, 1],
      ['#024FA2', 0, 16.5, 30, 3.5],
    ],
    circle: ['#FFFFFF', 10, 10, 3.8],
    star: ['#ED1C27', 10, 10, 3.2],
  },
  eu: { bg: '#003399', eu: true },
};

function starPath(cx, cy, r) {
  const pts = [];
  for (let i = 0; i < 10; i++) {
    const a = -Math.PI / 2 + (i * Math.PI) / 5;
    const d = i % 2 ? r * 0.39 : r;
    pts.push((cx + d * Math.cos(a)).toFixed(2) + ',' + (cy + d * Math.sin(a)).toFixed(2));
  }
  return pts.join(' ');
}

function resolveFlagCode(raw) {
  if (!raw) return null;
  const s = String(raw).trim();
  const m = s.match(/^flag:([a-zA-Z]{2})$/);
  if (m) return m[1].toLowerCase();
  if (/^[a-zA-Z]{2}$/.test(s) && Object.hasOwn(FLAG_MAP, s.toLowerCase())) return s.toLowerCase();
  const cps = [...s].map((c) => c.codePointAt(0));
  if (cps.length === 2 && cps.every((c) => c >= 0x1f1e6 && c <= 0x1f1ff)) {
    const code = String.fromCharCode(cps[0] - 0x1f1e6 + 97, cps[1] - 0x1f1e6 + 97);
    if (Object.hasOwn(FLAG_MAP, code)) return code;
  }
  return null;
}

function buildFlagSvg(code) {
  const spec = FLAG_MAP[code];
  if (!spec) return null;
  const parts = [];
  const rect = (fill, x, y, w, h) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}"/>`;
  if (Array.isArray(spec)) {
    for (const r of spec) parts.push(rect(...r));
  } else if (spec.us) {
    for (let i = 0; i < 13; i++) parts.push(rect(i % 2 ? '#FFFFFF' : '#B22234', 0, (i * 20) / 13, 30, 20 / 13 + 0.1));
    parts.push(rect('#3C3B6E', 0, 0, 12.5, (20 * 7) / 13));
    for (let r = 0; r < 4; r++)
      for (let c = 0; c < 5; c++)
        parts.push(`<circle cx="${1.4 + c * 2.4}" cy="${1.4 + r * 2.6}" r="0.6" fill="#FFFFFF"/>`);
  } else if (spec.gb) {
    parts.push(rect('#012169', 0, 0, 30, 20));
    parts.push('<path d="M0 0L30 20M30 0L0 20" stroke="#FFFFFF" stroke-width="4.2"/>');
    parts.push('<path d="M0 0L30 20M30 0L0 20" stroke="#C8102E" stroke-width="2"/>');
    parts.push('<path d="M15 0V20M0 10H30" stroke="#FFFFFF" stroke-width="6.4"/>');
    parts.push('<path d="M15 0V20M0 10H30" stroke="#C8102E" stroke-width="3.6"/>');
  } else if (spec.kr) {
    parts.push(rect('#FFFFFF', 0, 0, 30, 20));
    parts.push('<circle cx="15" cy="10" r="4.8" fill="#CD2E3A"/>');
    parts.push('<path d="M10.2 10A4.8 4.8 0 0 0 19.8 10A2.4 2.4 0 0 1 15 10A2.4 2.4 0 0 0 10.2 10Z" fill="#0047A0"/>');
    parts.push('<path d="M5 4L8 7M25 4L22 7M5 16L8 13M25 16L22 13" stroke="#111111" stroke-width="2.2"/>');
  } else {
    if (spec.bg) parts.push(rect(spec.bg, 0, 0, 30, 20));
    if (spec.stripes) {
      const [c1, c2, count] = spec.stripes;
      for (let i = 0; i < count; i++) parts.push(rect(i % 2 ? c2 : c1, 0, (i * 20) / count, 30, 20 / count + 0.1));
    }
    if (spec.box) parts.push(rect(...spec.box));
    if (spec.rects) for (const r of spec.rects) parts.push(rect(...r));
    if (spec.diamond) parts.push(`<polygon points="15,2.4 27,10 15,17.6 3,10" fill="${spec.diamond}"/>`);
    if (spec.tri) parts.push(`<polygon points="${spec.tri[1]}" fill="${spec.tri[0]}"/>`);
    if (spec.canton) {
      parts.push(rect('#012169', 0, 0, 14, 10));
      parts.push('<path d="M0 0L14 10M14 0L0 10" stroke="#FFFFFF" stroke-width="2"/>');
      parts.push('<path d="M7 0V10M0 5H14" stroke="#FFFFFF" stroke-width="3"/>');
      parts.push('<path d="M7 0V10M0 5H14" stroke="#C8102E" stroke-width="1.6"/>');
    }
    if (spec.cross) {
      const [c, x, y, w] = spec.cross;
      parts.push(rect(c, x, 0, w, 20), rect(c, 0, y, 30, w));
    }
    if (spec.innerCross) {
      const [c, x, y, w] = spec.innerCross;
      parts.push(rect(c, x, 0, w, 20), rect(c, 0, y, 30, w));
    }
    if (spec.circle) parts.push(`<circle cx="${spec.circle[1]}" cy="${spec.circle[2]}" r="${spec.circle[3]}" fill="${spec.circle[0]}"/>`);
    if (spec.ring) parts.push(`<circle cx="${spec.ring[1]}" cy="${spec.ring[2]}" r="${spec.ring[3]}" fill="none" stroke="${spec.ring[0]}" stroke-width="1"/>`);
    if (spec.crescent) {
      const [c, cx, cy, r] = spec.crescent;
      const bg = spec.bg || (spec.box ? spec.box[0] : spec.rects[0][0]);
      parts.push(`<circle cx="${cx}" cy="${cy}" r="${r}" fill="${c}"/>`);
      parts.push(`<circle cx="${cx + r * 0.36}" cy="${cy}" r="${r * 0.84}" fill="${bg}"/>`);
    }
    if (spec.leaf) parts.push('<polygon points="15,4.2 16.5,8.2 19.5,7.4 18,11 19.8,12.2 15.8,13 15.8,16 14.2,16 14.2,13 10.2,12.2 12,11 10.5,7.4 13.5,8.2" fill="#D80621"/>');
    if (spec.star) parts.push(`<polygon points="${starPath(spec.star[1], spec.star[2], spec.star[3])}" fill="${spec.star[0]}"/>`);
    if (spec.dots) for (const [x, y] of spec.dots) parts.push(`<circle cx="${x}" cy="${y}" r="1.0" fill="#FFDE00"/>`);
    if (spec.stars) for (const [x, y] of spec.stars) parts.push(`<circle cx="${x}" cy="${y}" r="1.2" fill="${spec.starColor || '#FFFFFF'}"/>`);
    if (spec.eu) {
      for (let i = 0; i < 12; i++) {
        const a = (i * Math.PI) / 6;
        parts.push(`<circle cx="${(15 + 6 * Math.cos(a)).toFixed(2)}" cy="${(10 + 6 * Math.sin(a)).toFixed(2)}" r="0.95" fill="#FFCC00"/>`);
      }
    }
  }
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20">${parts.join('')}<rect x="0.35" y="0.35" width="29.3" height="19.3" fill="none" stroke="#00000024" stroke-width="0.7"/></svg>`;
  return 'data:image/svg+xml;utf8,' + encodeURIComponent(svg);
}
