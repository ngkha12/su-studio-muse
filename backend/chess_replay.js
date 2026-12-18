// chess.js supplies the legal positions. Keep both sides of a move for captures,
// en passant and promotion. Castling interpolates two pieces in the same beat.
// Estimate the immediate material conceded if the opponent accepts a sacrifice.
// Recaptures must be legal (pins and king safety matter). Either side can stop.
const values = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
function exchange(board, square, depth = 0) {
  if (depth === 6) return 0;
  let gain = 0;
  for (const take of board.moves({ verbose: true })) {
    if (take.to !== square || !take.captured) continue;
    board.move(take);
    const promotion = take.promotion ? values[take.promotion] - 1 : 0;
    gain = Math.max(gain, values[take.captured] + promotion - exchange(board, square, depth + 1));
    board.undo();
  }
  return gain;
}

const positions = [];
let names;
function loadChess(input, Chess) {
  const game = new Chess(input.fen || undefined);
  if (input.pgn) game.loadPgn(input.pgn);
  else
    for (const [i, san] of input.moves.entries()) {
      try {
        game.move(san);
      } catch {
        throw Error('Nước đi không hợp lệ ở lượt ' + (i + 1) + ': ' + san);
      }
    }
  const headers = game.getHeaders();
  let pgnResult = headers.Result && headers.Result !== '*' ? headers.Result : '';
  if (!pgnResult && input.pgn) {
    const tail = input.pgn.trim().match(/(1-0|0-1|1\/2-1\/2)\s*$/);
    if (tail) pgnResult = tail[1];
  }
  names = {
    w: input.white || (headers.White !== '?' && headers.White) || 'Trắng',
    b: input.black || (headers.Black !== '?' && headers.Black) || 'Đen',
  };
  const history = game.history({ verbose: true });
  if (!history.length || history.length > 300) throw Error('Cần 1–300 lượt đi.');
  positions.length = 0;
  const board = new Chess(history[0].before);
  positions.push(board.board().flat().filter(Boolean));
  return history.map((m, idx) => {
    if (m.san === '--') throw Error('Không thể bỏ lượt trong cờ vua.');
    if (board.isCheckmate() || board.isStalemate()) throw Error('Ván cờ đã kết thúc.');
    const number = board.moveNumber();
    board.move(m.san);
    positions.push(board.board().flat().filter(Boolean));
    return {
      before: m.before,
      uci: m.lan,
      sacrifice:
        values[m.piece] >= 3 && board.isAttacked(m.to, board.turn())
          ? Math.max(0, exchange(board, m.to) - (values[m.captured] || 0))
          : 0,
      stalemate: board.isStalemate(),
      san: m.san,
      from: m.from,
      to: m.to,
      color: m.color,
      number,
      capture: !!m.captured,
      castle: m.isKingsideCastle() || m.isQueensideCastle(),
      check: board.isCheck(),
      mate: board.isCheckmate(),
      draw: board.isDraw(),
      pgn_result: idx === history.length - 1 ? pgnResult : '',
      fen: board.fen(),
    };
  });
}

// Original silhouettes on a 100-unit grid. Opposite-color engraving keeps
// the shape of the dark pieces readable even against the dark squares.
const silhouettes = {
  p: 'M26 79 Q28 69 36 64 L42 48 A17 17 0 1 1 58 48 L64 64 Q72 69 74 79Z',
  r: 'M24 81 L29 70 L31 42 L22 33 V14 H35 V24 H44 V14 H56 V24 H65 V14 H78 V33 L69 42 L71 70 L76 81Z',
  n: 'M20 80 Q19 64 40 54 L53 38 L37 46 L23 59 L12 50 L23 29 L37 20 L39 8 L50 17 Q85 15 82 80Z',
  b: 'M23 80 L32 68 L38 54 Q10 42 50 12 Q90 42 62 54 L68 68 L77 80Z',
  q: 'M26 79 L31 66 L15 25 L36 46 L33 17 L50 43 L67 17 L64 46 L85 25 L69 66 L74 79Z',
  k: 'M24 80 L32 63 C5 39 22 24 39 35 L50 48 L61 35 C78 24 95 39 68 63 L76 80Z',
};
function piece(type, side, x, y, lift = 0) {
  g.save();
  g.translate(x, y - lift);
  g.scale(1.04, 1.04);
  const fill = side === 'w' ? white : '#171D26',
    edge = '#141A21';
  const mark = side === 'w' ? edge : '#E3E7E3';
  g.lineJoin = 'round';
  g.lineCap = 'round';
  function path(d, color, stroke, lw) {
    const p = new Path2D(d);
    if (color) {
      g.fillStyle = color;
      g.fill(p);
    }
    if (stroke) {
      g.strokeStyle = stroke;
      g.lineWidth = lw;
      g.stroke(p);
    }
  }
  if (type === 'k') path('M50 8V45M39 18H61', null, edge, 10);
  if (type === 'k') path('M50 8V45M39 18H61', null, fill, 4);
  path(silhouettes[type], fill, edge, 4);
  if (type === 'q')
    for (const [cx, cy] of [
      [15, 25],
      [33, 17],
      [67, 17],
      [85, 25],
    ]) {
      disk(cx, cy, 7, edge);
      disk(cx, cy, 4, fill);
    }
  if (type === 'n') {
    disk(34, 32, 3.5, mark);
    path('M52 25Q75 26 74 64', null, mark, 3);
  }
  if (type === 'b') path('M61 28L49 40', null, mark, 5);
  if (type === 'r') path('M34 40H66', null, mark, 3);
  if (type !== 'n') path('M35 65H65', null, mark, 3);
  path('M17 89 Q17 77 26 76 H74 Q83 77 83 89Z', fill, edge, 4);
  g.restore();
}

const cell = 117,
  left = 72,
  topBoard = 462;
function squareXY(square) {
  const x = square.charCodeAt(0) - 97,
    y = 8 - Number(square[1]);
  const black = story.orientation === 'black';
  return [left + (black ? 7 - x : x) * cell, topBoard + (black ? 7 - y : y) * cell];
}

// Original vector move grade icons so Linux and macOS render identically.
const grades = {
  book: ['Book move', '#99683D', '#FFCF93', 'book'],
  brilliant: ['Brilliant', '#008D88', '#53F1DC', '!!'],
  great: ['Great move', '#2577D6', '#86C9FF', '!'],
  best: ['Best move', '#4B862F', '#B4EF81', 'star'],
  excellent: ['Excellent', '#448449', '#96E5AB', 'check'],
  good: ['Good', '#4B786B', '#ACE3C9', '+'],
  inaccuracy: ['Inaccuracy', '#BC8210', '#FFD775', '?!'],
  mistake: ['Mistake', '#D95B19', '#FFAD6F', '?'],
  blunder: ['Blunder', '#D92D47', '#FF8591', '??'],
  miss: ['Miss', '#C0446C', '#FFA5BF', '×'],
  forced: ['Forced', '#51637B', '#CBD9ED', 'arrow'],
};

function badge(label, x, y, scale, aura = 0) {
  const [, fill, glow, symbol] = grades[label];
  g.save();
  g.translate(x, y);
  g.scale(scale, scale);
  if (aura > 0) {
    g.save();
    g.globalAlpha = aura * 0.55;
    disk(0, 0, 44, glow);
    g.restore();
  }
  disk(0, 0, 34, '#102321');
  disk(0, 0, 31, fill);
  g.fillStyle = white;
  if (symbol === 'book') {
    g.fill(
      new Path2D('M-20 -14 Q-10 -17 -2 -11 V17 Q-10 11 -20 14 Z M20 -14 Q10 -17 2 -11 V17 Q10 11 20 14Z'),
    );
  } else if (symbol === 'star') {
    g.fill(new Path2D('M0 -23 L7 -8 L23 -6 L11 5 L14 21 L0 13 L-14 21 L-11 5 L-23 -6 L-7 -8Z'));
  } else if (symbol === 'check' || symbol === 'arrow') {
    g.lineCap = 'round';
    g.lineJoin = 'round';
    g.lineWidth = 7;
    g.strokeStyle = white;
    g.stroke(new Path2D(symbol === 'check' ? 'M-16 0L-5 11L16 -12' : 'M-16 0H15M3 -13L16 0L3 13'));
  } else text(symbol, 0, 1, symbol.length === 1 ? 44 : 35, white, 'center', 'Heavy');
  g.restore();
}

// Icon kết thúc ván cờ trên ô Vua: Chiếu hết (#), Đầu hàng (cờ trắng), Chiến thắng (vương miện), Hòa (½).
function outcomeBadge(kind, x, y, scale) {
  const fills = {
    mate: '#D62839',
    resign: '#475569',
    win: '#5B9A32',
    draw: '#64748B',
  };
  g.save();
  g.translate(x, y);
  g.scale(scale, scale);
  disk(0, 0, 34, '#102321');
  disk(0, 0, 31, fills[kind]);
  if (kind === 'mate') {
    // Biểu tượng chiếu hết "#" sắc nét chuẩn Chess.com
    g.strokeStyle = white;
    g.lineWidth = 6.2;
    g.lineCap = 'round';
    g.stroke(new Path2D('M-7 -16 L-12 16 M12 -16 L7 16 M-17 -6 H17 M-17 6 H17'));
  } else if (kind === 'resign') {
    // Biểu tượng đầu hàng: lá cờ trắng phất phơ trên cán cờ
    g.strokeStyle = white;
    g.lineWidth = 4.5;
    g.lineCap = 'round';
    g.stroke(new Path2D('M-11 -15 V17'));
    g.fillStyle = white;
    g.fill(new Path2D('M-10 -14 C-2 -18 5 -10 14 -14 V3 C5 7 -2 -1 -10 3 Z'));
  } else if (kind === 'win') {
    // Vương miện cho bên chiến thắng
    g.fillStyle = white;
    g.fill(new Path2D('M-17 12 L-20 -7 L-8 1 L0 -14 L8 1 L20 -7 L17 12 Z'));
    box(-17, 14, 34, 4, white, 2);
  } else {
    text('½', 0, 1, 38, white, 'center', 'Heavy');
  }
  g.restore();
}

function drawStar4(cx, cy, r, color, alpha) {
  g.save();
  g.globalAlpha = alpha;
  g.fillStyle = color;
  g.beginPath();
  g.moveTo(cx, cy - r);
  g.quadraticCurveTo(cx, cy, cx + r, cy);
  g.quadraticCurveTo(cx, cy, cx, cy + r);
  g.quadraticCurveTo(cx, cy, cx - r, cy);
  g.quadraticCurveTo(cx, cy, cx, cy - r);
  g.fill();
  g.restore();
}

function drawBrilliantFX(f, m) {
  const df = f - m.land;
  if (df < 0) return;
  const [sx, sy] = squareXY(m.to);
  const cx = sx + cell / 2,
    cy = sy + cell / 2;

  // 1. Spotlight làm tối nhẹ phần còn lại của bàn cờ để hút mắt ngay vào nước thí quân thiên tài
  const dimPeak = df < 5 ? (df / 5) * 0.42 : Math.max(0.18, 0.42 - (df - 5) * 0.008);
  g.save();
  const grad = g.createRadialGradient(cx, cy, cell * 0.45, cx, cy, cell * 4.4);
  grad.addColorStop(0, 'rgba(2, 20, 22, 0)');
  grad.addColorStop(0.45, `rgba(2, 20, 22, ${(dimPeak * 0.55).toFixed(3)})`);
  grad.addColorStop(1, `rgba(2, 20, 22, ${dimPeak.toFixed(3)})`);
  g.fillStyle = grad;
  g.fillRect(left, topBoard, cell * 8, cell * 8);
  g.restore();

  // 2. Viền phát sáng màu ngọc lục bảo quanh ô đích
  g.save();
  g.strokeStyle = '#4FF6E0';
  g.lineWidth = 6;
  g.strokeRect(sx + 3, sy + 3, cell - 6, cell - 6);
  g.restore();

  // 3. Hai vòng xung kích lan tỏa từ tâm ô đích
  for (const [delay, dur, maxR] of [
    [0, 18, cell * 1.95],
    [4, 22, cell * 2.55],
  ]) {
    const p = (df - delay) / dur;
    if (p > 0 && p < 1) {
      g.save();
      g.globalAlpha = (1 - p) * (1 - p) * 0.85;
      g.strokeStyle = '#53F1DC';
      g.lineWidth = 7 * (1 - p) + 2;
      g.beginPath();
      g.arc(cx, cy, cell * 0.35 + maxR * ease(p), 0, Math.PI * 2);
      g.stroke();
      g.restore();
    }
  }

  // 4. Các ngôi sao 4 cánh lấp lánh quanh ô Brilliant
  const sparkles = [
    [-0.62, -0.58, 16, 0],
    [0.64, -0.52, 13, 3],
    [-0.66, 0.48, 12, 5],
    [0.58, 0.62, 15, 2],
    [0.05, -0.78, 11, 6],
  ];
  for (const [ox, oy, rad, delay] of sparkles) {
    const t = df - delay;
    if (t < 0) continue;
    const appear = ease(t / 6);
    const twinkle = 0.55 + 0.45 * Math.sin(t * 0.35);
    drawStar4(cx + ox * cell, cy + oy * cell, rad * appear, '#98FFF2', appear * twinkle);
  }
}

// Thẻ đồng hồ đếm ngược đặt PHÍA TRÊN BÀN CỜ để người xem vừa đọc vừa nhìn thế cờ ngay bên dưới.
function pauseCard(f, m, pauseColor, remaining, urgent) {
  const enter = ease((f - m.pause_start) / 8);
  const dy = -12 * (1 - enter);
  const y0 = 138 + dy;
  const showRing = m.pause_show_countdown !== false;
  const secLeft = Math.max(1, Math.ceil((m.start - f) / fps));
  const beat = Math.sin((1 - ((m.start - f) % fps) / fps) * Math.PI);

  g.save();
  g.globalAlpha = 0.25 + 0.75 * enter;
  box(72, y0, 936, 198, '#17312E', 22);
  g.strokeStyle = pauseColor + '88';
  g.lineWidth = 2.5;
  g.beginPath();
  g.roundRect(72, y0, 936, 198, 22);
  g.stroke();

  if (showRing) {
    const cx = 154,
      cy = y0 + 99,
      r = 48;
    disk(cx, cy, r + 4, '#102321');
    g.lineWidth = 8;
    g.strokeStyle = '#FFFFFF22';
    g.beginPath();
    g.arc(cx, cy, r, 0, Math.PI * 2);
    g.stroke();
    g.strokeStyle = pauseColor;
    g.lineCap = 'round';
    g.beginPath();
    g.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + remaining * Math.PI * 2);
    g.stroke();
    text(String(secLeft), cx, cy + 2, 48 + (urgent ? 6 : 2.5) * beat, pauseColor, 'center', 'Heavy');
  }

  const rx = showRing ? 228 : 106,
    rw = showRing ? 750 : 868;
  box(rx, y0 + 26, 6, 22, pauseColor, 2);
  box(rx + 10, y0 + 26, 6, 22, pauseColor, 2);
  text((m.pause_cta || 'DỪNG VIDEO · SUY NGHĨ').toUpperCase(), rx + 28, y0 + 37, 27, pauseColor, 'left', 'Heavy');
  fit(m.pause_prompt || 'Dừng video và tìm nước đi tốt nhất!', rx, y0 + 104, rw, 88, 39, white);
  box(rx, y0 + 168, rw, 10, '#FFFFFF22', 5);
  box(rx, y0 + 168, rw * remaining, 10, pauseColor, 5);
  g.restore();
}

function resolveOutcome(m, idx) {
  if (idx !== cues.length - 1) return null;
  if (m.mate) return { type: 'mate', winner: m.color, loser: m.color === 'w' ? 'b' : 'w' };
  const res = story.result || 'auto';
  if (res === 'none') return null;
  if (res === 'white_resign') return { type: 'resign', winner: 'b', loser: 'w' };
  if (res === 'black_resign') return { type: 'resign', winner: 'w', loser: 'b' };
  if (res === 'draw' || m.draw) return { type: 'draw' };
  if (res === 'auto') {
    if (m.pgn_result === '1-0') return { type: 'resign', winner: 'w', loser: 'b' };
    if (m.pgn_result === '0-1') return { type: 'resign', winner: 'b', loser: 'w' };
    if (m.pgn_result === '1/2-1/2') return { type: 'draw' };
  }
  return null;
}

function replay(f, idx) {
  const m = cues[idx],
    pausing = m.pause_start != null && f >= m.pause_start && f < m.start,
    started = f >= m.start,
    landed = f >= m.land;
  const t = clamp((f - m.start) / (m.land - m.start)),
    u = t * t * (3 - 2 * t);
  const { accent, light_square, dark_square } = story;
  const muted = '#ACBFB9',
    dark = '#102321',
    flip = story.orientation === 'black';
  const pauseSpan = pausing ? Math.max(1, m.start - m.pause_start) : 1;
  const pauseRemaining = pausing ? clamp((m.start - f) / pauseSpan) : 0;
  const pauseUrgent = pausing && pauseRemaining < 0.34;
  const pauseColor = pauseUrgent ? '#FF7E6B' : m.pause_accent || '#FFB84D';
  const showBadge = story.show_badges && landed && m.label;
  const dramatic = !!(story.dramatic_brilliant !== false && showBadge && m.label === 'brilliant');

  box(0, 0, 1080, 1920, dark);

  // VÙNG TRÊN BÀN CỜ: Đồng hồ đếm ngược (nếu pausing) hoặc Bình luận (notes[ply]) để dễ đọc nhất!
  const note = started && story.notes[m.ply];
  if (pausing) {
    pauseCard(f, m, pauseColor, pauseRemaining, pauseUrgent);
  } else if (note) {
    const enter = ease((f - m.start) / 8);
    g.save();
    g.globalAlpha = 0.2 + 0.8 * enter;
    box(72, 166 + 10 * (1 - enter), 8, 134, dramatic ? '#53F1DC' : accent, 4);
    fit(note, 102, 233 + 10 * (1 - enter), 904, 176, 46, white);
    g.restore();
  }

  // Tên 2 người chơi (ẩn ký hiệu nước đi 23. Be7# mặc định; chỉ hiện nếu show_move_notation === true)
  function player(color, y) {
    const active = (started || pausing) && color === m.color;
    disk(94, y, 20, color === 'w' ? white : muted);
    if (color === 'b') disk(94, y, 15, '#131922');
    fit(names[color], 136, y, 540, 68, 36, active ? white : muted);
    if (story.show_move_notation && started && color === m.color) {
      text(m.number + (color === 'w' ? '. ' : '... ') + m.san, 1006, y, 42, accent, 'right', 'Heavy');
    } else if (pausing && color === m.color) {
      text(color === 'w' ? 'LƯỢT TRẮNG' : 'LƯỢT ĐEN', 1006, y, 32, pauseColor, 'right', 'Heavy');
    }
  }
  player(flip ? 'w' : 'b', 414);
  player(flip ? 'b' : 'w', 1478);

  // Hiệu ứng rung cực nhẹ (micro impact) trong 5 frame đầu khi nổ Brilliant dramatic
  const df = f - m.land;
  const shakeX = dramatic && df >= 0 && df < 6 ? Math.sin(df * 2.4) * 4 * (1 - df / 6) : 0;
  const shakeY = dramatic && df >= 0 && df < 6 ? Math.cos(df * 2.9) * 3 * (1 - df / 6) : 0;

  g.save();
  g.translate(shakeX, shakeY);

  const after = positions[idx + 1];
  const prev = idx > 0 ? cues[idx - 1] : null;
  const checkedKing =
    landed && m.check
      ? after.find((p) => p.type === 'k' && p.color !== m.color)
      : !started && prev && prev.check
        ? positions[idx].find((p) => p.type === 'k' && p.color !== prev.color)
        : null;

  for (let i = 0; i < 8; i++) {
    const file = String.fromCharCode(97 + i);
    text(file, squareXY(file + '1')[0] + cell / 2, 1422, 22, muted, 'center');
    text(i + 1, 47, squareXY('a' + (i + 1))[1] + cell / 2, 22, muted, 'center');
    for (let j = 0; j < 8; j++) {
      const sq = file + (8 - j),
        [x, y] = squareXY(sq);
      box(x, y, cell, cell, (i + j) % 2 ? dark_square : light_square);
      if (started && (sq === m.from || sq === m.to)) {
        const hl = dramatic && sq === m.to ? '#26E6D0CC' : accent + (sq === m.from ? '90' : 'DD');
        box(x, y, cell, cell, hl);
      } else if (!started && prev && (sq === prev.from || sq === prev.to)) {
        box(x, y, cell, cell, accent + (sq === prev.from ? '55' : '88'));
      }
      if (checkedKing && sq === checkedKing.square) box(x, y, cell, cell, '#E05252');
    }
  }

  if (pausing) {
    const pulse = 0.55 + 0.35 * Math.sin(((f - m.pause_start) / fps) * Math.PI * 2);
    g.save();
    g.globalAlpha = pulse;
    g.strokeStyle = pauseColor;
    g.lineWidth = 6;
    g.strokeRect(left - 3, topBoard - 3, cell * 8 + 6, cell * 8 + 6);
    g.restore();
  }

  // Nếu Brilliant dramatic: vẽ spotlight trước quân cờ để quân cờ nổi bật rực rỡ trên ô đích
  if (dramatic) drawBrilliantFX(f, m);

  const moving = { [m.from]: m.to };
  if (m.castle) moving[(m.to[0] === 'g' ? 'h' : 'a') + m.from[1]] = (m.to[0] === 'g' ? 'f' : 'd') + m.from[1];
  const pending = [];
  for (const p of landed ? after : positions[idx]) {
    const [x, y] = squareXY(p.square);
    if (started && !landed && moving[p.square]) {
      const [tx, ty] = squareXY(moving[p.square]);
      pending.push([p.type, p.color, x + 6 + (tx - x) * u, y + 7 + (ty - y) * u, 13 * Math.sin(Math.PI * u)]);
    } else piece(p.type, p.color, x + 6, y + 7);
  }
  pending.forEach((args) => piece(...args));

  // Chỉ hiện icon đánh giá trực tiếp trên bàn cờ (bỏ hoàn toàn phần diễn giải chữ bên dưới)
  if (showBadge) {
    const [x, y] = squareXY(m.to);
    const pop = ease((df + 1) / 7);
    const scale = dramatic
      ? df < 7
        ? 0.55 + 0.74 * pop
        : 1.08 + 0.21 * Math.exp(-(df - 6) * 0.25)
      : 0.64 + 0.36 * pop;
    badge(m.label, x + cell - 7, y + 8, scale, dramatic ? Math.max(0.4, 1 - df * 0.025) : 0);
  }

  // Icon kết thúc ván cờ trên ô Vua: Chiếu hết (#), Đầu hàng (cờ trắng), Chiến thắng (vương miện), Hòa (½)
  const outcome = landed ? resolveOutcome(m, idx) : null;
  if (outcome) {
    const popEnd = ease((df + 1) / 8);
    const s = 0.62 + 0.38 * popEnd;
    const findKing = (c) => after.find((p) => p.type === 'k' && p.color === c);
    if (outcome.type === 'draw') {
      for (const c of ['w', 'b']) {
        const k = findKing(c);
        if (k) {
          const [kx, ky] = squareXY(k.square);
          outcomeBadge('draw', kx + cell - 7, ky + 8, s);
        }
      }
    } else {
      const loserK = findKing(outcome.loser);
      const winnerK = findKing(outcome.winner);
      if (loserK) {
        const [kx, ky] = squareXY(loserK.square);
        outcomeBadge(outcome.type, kx + cell - 7, ky + 8, s);
      }
      if (winnerK && winnerK.square !== m.to) {
        const [kx, ky] = squareXY(winnerK.square);
        outcomeBadge('win', kx + cell - 7, ky + 8, s);
      }
    }
  }
  g.restore();

  // VÙNG DƯỚI CÙNG: Tên ván cờ + Biến thể khai cuộc (Opening) + Thanh tiến độ mảnh
  const displayOpening = story.show_opening && cues.some((c) => c.opening);
  const opening = landed ? m.opening : cues[idx - 1]?.opening;
  if (displayOpening && opening) {
    fit(story.title, 72, 1600, 936, 118, 60, white, 'left', 'Heavy');
    text(opening.eco, 74, 1712, 34, accent, 'left', 'Heavy');
    fit(opening.name, 174, 1712, 834, 68, 36, muted);
  } else {
    fit(story.title, 72, 1650, 936, 152, 64, white, 'left', 'Heavy');
  }

  box(72, 1796, 936, 8, '#FFFFFF24', 4);
  box(72, 1796, (936 * (f + 1)) / cues.at(-1).end, 8, pausing ? pauseColor : dramatic ? '#53F1DC' : accent, 4);
}
