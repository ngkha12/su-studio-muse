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
  names = {
    w: input.white || (headers.White !== '?' && headers.White) || 'Trắng',
    b: input.black || (headers.Black !== '?' && headers.Black) || 'Đen',
  };
  const history = game.history({ verbose: true });
  if (!history.length || history.length > 300) throw Error('Cần 1–300 lượt đi.');
  positions.length = 0;
  const board = new Chess(history[0].before);
  positions.push(board.board().flat().filter(Boolean));
  return history.map((m) => {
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
  topBoard = 472;
function squareXY(square) {
  const x = square.charCodeAt(0) - 97,
    y = 8 - Number(square[1]);
  const black = story.orientation === 'black';
  return [left + (black ? 7 - x : x) * cell, topBoard + (black ? 7 - y : y) * cell];
}
// Original symbols rendered as vectors so Linux and macOS use the same icons.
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

function badge(label, x, y, scale) {
  const [, fill, , symbol] = grades[label];
  g.save();
  g.translate(x, y);
  g.scale(scale, scale);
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

function pauseCard(f, m, pauseColor, remaining, urgent) {
  const enter = ease((f - m.pause_start) / 8);
  const dy = 14 * (1 - enter);
  const y0 = 1538 + dy;
  const showRing = m.pause_show_countdown !== false;
  const secLeft = Math.max(1, Math.ceil((m.start - f) / fps));
  const beat = Math.sin((1 - ((m.start - f) % fps) / fps) * Math.PI);

  g.save();
  g.globalAlpha = 0.25 + 0.75 * enter;
  box(72, y0, 936, 186, '#17312E', 24);
  g.strokeStyle = pauseColor + '88';
  g.lineWidth = 2.5;
  g.beginPath();
  g.roundRect(72, y0, 936, 186, 24);
  g.stroke();

  if (showRing) {
    const cx = 152,
      cy = y0 + 93,
      r = 46;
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

  const rx = showRing ? 224 : 106,
    rw = showRing ? 754 : 868;
  // Biểu tượng tạm dừng dạng vector để hiển thị đồng nhất trên macOS và Linux.
  box(rx, y0 + 25, 6, 22, pauseColor, 2);
  box(rx + 10, y0 + 25, 6, 22, pauseColor, 2);
  text((m.pause_cta || 'DỪNG VIDEO · SUY NGHĨ').toUpperCase(), rx + 28, y0 + 36, 27, pauseColor, 'left', 'Heavy');
  fit(m.pause_prompt || 'Dừng video và tìm nước đi tốt nhất!', rx, y0 + 99, rw, 84, 38, white);
  box(rx, y0 + 157, rw, 10, '#FFFFFF22', 5);
  box(rx, y0 + 157, rw * remaining, 10, pauseColor, 5);
  g.restore();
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

  box(0, 0, 1080, 1920, dark);
  box(72, 120, 27, 27, pausing ? pauseColor : accent, 5);
  text('CHESS REPLAY', 119, 135, 32, pausing ? pauseColor : accent);
  text((started ? idx + 1 : idx) + ' / ' + cues.length, 1008, 135, 34, muted, 'right');
  const displayOpening = story.show_opening && cues.some((c) => c.opening);
  const opening = landed ? m.opening : cues[idx - 1]?.opening;
  if (displayOpening) {
    fit(story.title, 70, 220, 935, 115, 76, white, 'left', 'Heavy');
    if (opening) {
      text(opening.eco, 73, 321, 35, accent);
      fit(opening.name, 183, 321, 819, 86, 38, white);
    }
  } else fit(story.title, 70, 262, 935, 186, 78, white, 'left', 'Heavy');
  function player(color, y) {
    const active = (started || pausing) && color === m.color;
    disk(94, y, 21, color === 'w' ? white : muted);
    if (color === 'b') disk(94, y, 16, '#131922');
    fit(names[color], 138, y, 500, 72, 38, active ? white : muted);
    if (started && color === m.color)
      text(m.number + (color === 'w' ? '. ' : '... ') + m.san, 1004, y, 45, accent, 'right', 'Heavy');
    else if (pausing && color === m.color)
      text(color === 'w' ? 'LƯỢT TRẮNG' : 'LƯỢT ĐEN', 1004, y, 34, pauseColor, 'right', 'Heavy');
  }
  player(flip ? 'w' : 'b', 410);
  player(flip ? 'b' : 'w', 1494);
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
    text(file, squareXY(file + '1')[0] + cell / 2, 1430, 22, muted, 'center');
    text(i + 1, 47, squareXY('a' + (i + 1))[1] + cell / 2, 22, muted, 'center');
    for (let j = 0; j < 8; j++) {
      const sq = file + (8 - j),
        [x, y] = squareXY(sq);
      box(x, y, cell, cell, (i + j) % 2 ? dark_square : light_square);
      if (started && (sq === m.from || sq === m.to))
        box(x, y, cell, cell, accent + (sq === m.from ? '90' : 'DD'));
      else if (!started && prev && (sq === prev.from || sq === prev.to))
        box(x, y, cell, cell, accent + (sq === prev.from ? '55' : '88'));
      if (checkedKing && sq === checkedKing.square) box(x, y, cell, cell, '#FF8069');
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
  if (pausing) {
    pauseCard(f, m, pauseColor, pauseRemaining, pauseUrgent);
  } else {
    const state = landed && (m.mate ? 'Chiếu hết' : m.draw ? 'Hòa cờ' : m.check ? 'Chiếu' : '');
    const note = started && story.notes[m.ply];
    const show = story.show_badges && landed && m.label;
    if (show) {
      const [x, y] = squareXY(m.to);
      const [title, , color] = grades[m.label];
      const pop = ease((f - m.land + 1) / 7);
      badge(m.label, x + cell - 7, y + 8, 0.64 + 0.36 * pop);
      badge(m.label, 99, 1570, 0.84);
      text(title, 142, 1570 + 8 * (1 - pop), 40, color);
    }
    if (state) text(state.toUpperCase(), 1006, 1570, 33, accent, 'right');
    if (note) fit(note, 72, 1667 + 10 * (1 - u), 916, 121, 43, white);
  }
  box(72, 1746, 936, 9, '#FFFFFF29', 5);
  box(72, 1746, (936 * (f + 1)) / cues.at(-1).end, 9, pausing ? pauseColor : accent, 5);
}
