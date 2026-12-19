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
let names, gameSite;
const playerPhotos = {};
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
  gameSite = headers.Site || input.source_url || "";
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
function getStyle() {
  if (story.style) return story.style;
  const accent = story.accent || '#D6B46C';
  return {
    preset: 'classic',
    piece_set: 'classic',
    bg: '#141413',
    bg_texture: 'none',
    light_square: story.light_square || '#EFECE6',
    dark_square: story.dark_square || '#5A5651',
    board_texture: 'none',
    board_frame: 'none',
    frame_color: '#2C2A27',
    accent,
    highlight_from: accent + '68',
    highlight_to: accent + 'AA',
    prev_from: accent + '44',
    prev_to: accent + '70',
    text: white,
    muted: '#A6A198',
    coord: '#A6A198',
    card_bg: '#201F1D',
    card_border: accent + '88',
    card_shadow: '',
    card_radius: 20,
    ring_bg: '#141413',
    track_bg: '#FFFFFF22',
    badge_ring: '#141413',
    check_square: '#B83B3B',
    urgent: '#D9534F',
    brilliant_glow: '#53F1DC',
    font_body: 'Viet',
    font_display: 'Heavy',
    font_coord: 'Viet',
    display_scale: 1.0,
    pixelated: false,
    piece_shadow: false,
    player_dot_dark: '#1C1917',
  };
}

let cachedStyleKey = '';
let cachedBackdrop = null;
let cachedBoard = null;

function ensureStaticLayers(S) {
  const key = [S.preset, S.bg, S.light_square, S.dark_square, S.accent, S.frame_color].join('|');
  if (cachedStyleKey === key && cachedBackdrop && cachedBoard) return;
  cachedStyleKey = key;

  // 1. Render nền & họa tiết môi trường 1 lần duy nhất ra offscreen canvas
  const bgCan = document.createElement('canvas');
  bgCan.width = 1080;
  bgCan.height = 1920;
  const b = bgCan.getContext('2d');
  b.fillStyle = S.bg;
  b.fillRect(0, 0, 1080, 1920);

  if (S.bg_texture === 'halftone') {
    // Họa tiết chấm bi risograph nhẹ nhàng cho phong cách Modern Pop
    b.fillStyle = 'rgba(22, 27, 51, 0.06)';
    for (let y = 18; y < 1920; y += 26) {
      const shift = (Math.floor(y / 26) % 2) * 13;
      for (let x = 14 + shift; x < 1080; x += 26) {
        b.beginPath();
        b.arc(x, y, 2.2, 0, Math.PI * 2);
        b.fill();
      }
    }
    // Thanh viền trang trí trên & dưới phong cách poster pop-art
    b.fillStyle = S.accent;
    b.fillRect(0, 0, 1080, 12);
    b.fillStyle = '#161B33';
    b.fillRect(0, 12, 1080, 4);
    b.fillStyle = '#161B33';
    b.fillRect(0, 1904, 1080, 4);
    b.fillStyle = '#FFB703';
    b.fillRect(0, 1908, 1080, 12);
  } else if (S.bg_texture === 'scanlines') {
    // Màn hình CRT 8-bit: đường quét ngang mảnh + khung góc arcade
    b.fillStyle = 'rgba(255, 255, 255, 0.032)';
    for (let y = 0; y < 1920; y += 4) b.fillRect(0, y, 1080, 1);
    b.strokeStyle = 'rgba(245, 183, 0, 0.06)';
    b.lineWidth = 1;
    for (let x = 0; x < 1080; x += 36) {
      b.beginPath();
      b.moveTo(x, 0);
      b.lineTo(x, 1920);
      b.stroke();
    }
    // 4 góc đánh dấu kiểu máy game thùng cổ điển
    b.fillStyle = S.accent + 'AA';
    const corners = [
      [30, 30, 1, 1],
      [1050, 30, -1, 1],
      [30, 1890, 1, -1],
      [1050, 1890, -1, -1],
    ];
    for (const [cx, cy, sx, sy] of corners) {
      b.fillRect(cx, cy, sx * 34, sy * 6);
      b.fillRect(cx, cy, sx * 6, sy * 34);
    }
  } else if (S.bg_texture === 'swiss_grid') {
    // Lưới hairline kiến trúc Thụy Sĩ & họa tiết giấy mỹ thuật cho phong cách Avant
    b.strokeStyle = 'rgba(24, 23, 21, 0.055)';
    b.lineWidth = 1;
    for (const x of [72, 306, 540, 774, 1008]) {
      b.beginPath();
      b.moveTo(x + 0.5, 48);
      b.lineTo(x + 0.5, 1872);
      b.stroke();
    }
    for (const y of [72, 344, 1484, 1848]) {
      b.beginPath();
      b.moveTo(48, y + 0.5);
      b.lineTo(1032, y + 0.5);
      b.stroke();
    }
    // Hạt giấy mỹ thuật siêu mịn (xác định theo công thức để mọi lần render giống nhau 100%)
    let seed = 1337;
    const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    for (let k = 0; k < 2800; k++) {
      const gx = rand() * 1080;
      const gy = rand() * 1920;
      b.fillStyle = rand() > 0.5 ? 'rgba(24,23,21,0.032)' : 'rgba(255,255,255,0.045)';
      b.fillRect(gx, gy, 2, 2);
    }
    // Dấu thập đăng ký bản in (registration marks) 4 góc
    b.strokeStyle = 'rgba(24, 23, 21, 0.35)';
    b.lineWidth = 1.5;
    for (const [rx, ry] of [
      [56, 56],
      [1024, 56],
      [56, 1864],
      [1024, 1864],
    ]) {
      b.beginPath();
      b.moveTo(rx - 10, ry);
      b.lineTo(rx + 10, ry);
      b.moveTo(rx, ry - 10);
      b.lineTo(rx, ry + 10);
      b.stroke();
    }
  }
  cachedBackdrop = bgCan;

  // 2. Render bàn cờ 8×8 kèm texture từng ô 1 lần duy nhất ra offscreen canvas
  const boardPx = cell * 8;
  const bdCan = document.createElement('canvas');
  bdCan.width = boardPx;
  bdCan.height = boardPx;
  const c = bdCan.getContext('2d');

  for (let i = 0; i < 8; i++) {
    for (let j = 0; j < 8; j++) {
      const x = i * cell,
        y = j * cell;
      const isDark = (i + j) % 2 === 1;
      c.fillStyle = isDark ? S.dark_square : S.light_square;
      c.fillRect(x, y, cell, cell);

      if (S.board_texture === 'risograph') {
        if (isDark) {
          c.fillStyle = 'rgba(22, 27, 51, 0.12)';
          for (let dy = 8; dy < cell; dy += 14) {
            const off = (Math.floor(dy / 14) % 2) * 7;
            for (let dx = 6 + off; dx < cell; dx += 14) {
              c.beginPath();
              c.arc(x + dx, y + dy, 1.8, 0, Math.PI * 2);
              c.fill();
            }
          }
        }
        c.strokeStyle = 'rgba(22, 27, 51, 0.14)';
        c.lineWidth = 1;
        c.strokeRect(x + 0.5, y + 0.5, cell - 1, cell - 1);
      } else if (S.board_texture === 'pixel_dither') {
        // Viền vát pixel 8-bit + chấm dither cổ điển trên từng ô
        const px = 4;
        c.fillStyle = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(255,255,255,0.34)';
        c.fillRect(x, y, cell - px, px);
        c.fillRect(x, y, px, cell - px);
        c.fillStyle = isDark ? 'rgba(0,0,0,0.24)' : 'rgba(0,0,0,0.12)';
        c.fillRect(x + px, y + cell - px, cell - px, px);
        c.fillRect(x + cell - px, y + px, px, cell - px);
        if (isDark) {
          c.fillStyle = 'rgba(0,0,0,0.09)';
          for (let dy = 12; dy < cell - 8; dy += 16) {
            for (let dx = 12; dx < cell - 8; dx += 16) {
              c.fillRect(x + dx, y + dy, 4, 4);
              c.fillRect(x + dx + 8, y + dy + 8, 4, 4);
            }
          }
        }
      } else if (S.board_texture === 'gallery_grain') {
        // Vân đá travertine / vải canvas mịn cho phong cách bảo tàng Avant
        let seed = (i + 1) * 97 + (j + 1) * 389;
        const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
        for (let k = 0; k < 140; k++) {
          const rx = x + rand() * cell;
          const ry = y + rand() * cell;
          c.fillStyle =
            rand() > 0.5
              ? isDark
                ? 'rgba(255,255,255,0.04)'
                : 'rgba(255,255,255,0.12)'
              : 'rgba(20,18,16,0.045)';
          c.fillRect(rx, ry, 2, 2);
        }
        c.strokeStyle = isDark ? 'rgba(255,255,255,0.04)' : 'rgba(24,23,21,0.05)';
        c.lineWidth = 1;
        c.strokeRect(x + 0.5, y + 0.5, cell - 1, cell - 1);
      }
    }
  }
  cachedBoard = bdCan;
}

function drawBoardFrame(S) {
  const boardPx = cell * 8;
  if (S.board_frame === 'pop') {
    // Khung comic / neo-brutalist: bóng cứng lệch + viền mực đậm
    box(left + 12, topBoard + 12, boardPx, boardPx, S.frame_color, 0);
    g.save();
    g.strokeStyle = S.frame_color;
    g.lineWidth = 6;
    g.strokeRect(left - 3, topBoard - 3, boardPx + 6, boardPx + 6);
    g.restore();
  } else if (S.board_frame === 'pixel') {
    // Khung 8-bit hai lớp bậc thang
    box(left - 12, topBoard - 12, boardPx + 24, boardPx + 24, S.frame_color, 0);
    box(left - 6, topBoard - 6, boardPx + 12, boardPx + 12, '#0E1113', 0);
    // 4 chấm góc arcade
    for (const [cx, cy] of [
      [left - 12, topBoard - 12],
      [left + boardPx + 6, topBoard - 12],
      [left - 12, topBoard + boardPx + 6],
      [left + boardPx + 6, topBoard + boardPx + 6],
    ]) {
      box(cx, cy, 6, 6, '#0E1113', 0);
    }
  } else if (S.board_frame === 'gallery') {
    // Khung tranh bảo tàng (mat board sáng + đường kẻ mảnh Thụy Sĩ)
    g.save();
    g.shadowColor = 'rgba(24, 23, 21, 0.14)';
    g.shadowBlur = 24;
    g.shadowOffsetY = 10;
    box(left - 12, topBoard - 12, boardPx + 24, boardPx + 24, '#FAF8F3', 2);
    g.restore();
    g.save();
    g.strokeStyle = S.frame_color;
    g.lineWidth = 2;
    g.strokeRect(left - 12, topBoard - 12, boardPx + 24, boardPx + 24);
    g.strokeStyle = 'rgba(24, 23, 21, 0.25)';
    g.lineWidth = 1;
    g.strokeRect(left - 1, topBoard - 1, boardPx + 2, boardPx + 2);
    g.restore();
  }
}

function piece(type, side, x, y, lift = 0, S = null) {
  const style = S || getStyle();
  const code = side + type.toUpperCase();
  const sprite = style.piece_set !== 'classic' && pieceSprites[code];
  if (sprite) {
    g.save();
    g.imageSmoothingEnabled = !style.pixelated;
    if (style.piece_shadow) {
      g.shadowColor = 'rgba(16, 15, 13, 0.30)';
      g.shadowBlur = 5;
      g.shadowOffsetX = 0;
      g.shadowOffsetY = 3;
    }
    const size = style.pixelated ? 102 : 104;
    g.drawImage(sprite, x, y - lift, size, size);
    g.restore();
    return;
  }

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
  topBoard = 422;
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

function badge(label, x, y, scale, aura = 0, S = null) {
  const style = S || getStyle();
  const [, fill, glow, symbol] = grades[label];
  g.save();
  g.translate(x, y);
  g.scale(scale, scale);
  if (aura > 0) {
    g.save();
    g.globalAlpha = aura * 0.55;
    if (style.pixelated) box(-42, -42, 84, 84, glow, 0);
    else disk(0, 0, 44, glow);
    g.restore();
  }
  if (style.pixelated) {
    box(-33, -33, 66, 66, style.badge_ring, 0);
    box(-28, -28, 56, 56, fill, 0);
  } else {
    disk(0, 0, 34, style.badge_ring);
    disk(0, 0, 31, fill);
  }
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
function outcomeBadge(kind, x, y, scale, S = null) {
  const style = S || getStyle();
  const fills = {
    mate: '#B82E3A',
    resign: '#57534E',
    win: '#C89B3C',
    draw: '#6B655E',
  };
  g.save();
  g.translate(x, y);
  g.scale(scale, scale);
  if (style.pixelated) {
    box(-33, -33, 66, 66, style.badge_ring, 0);
    box(-28, -28, 56, 56, fills[kind], 0);
  } else {
    disk(0, 0, 34, style.badge_ring);
    disk(0, 0, 31, fills[kind]);
  }
  if (kind === 'mate') {
    g.strokeStyle = white;
    g.lineWidth = 6.2;
    g.lineCap = 'round';
    g.stroke(new Path2D('M-7 -16 L-12 16 M12 -16 L7 16 M-17 -6 H17 M-17 6 H17'));
  } else if (kind === 'resign') {
    g.strokeStyle = white;
    g.lineWidth = 4.5;
    g.lineCap = 'round';
    g.stroke(new Path2D('M-11 -15 V17'));
    g.fillStyle = white;
    g.fill(new Path2D('M-10 -14 C-2 -18 5 -10 14 -14 V3 C5 7 -2 -1 -10 3 Z'));
  } else if (kind === 'win') {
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

function drawBrilliantFX(f, m, S) {
  const df = f - m.land;
  if (df < 0) return;
  const [sx, sy] = squareXY(m.to);
  const cx = sx + cell / 2,
    cy = sy + cell / 2;
  const glow = S.brilliant_glow || '#53F1DC';

  // 1. Spotlight làm tối nhẹ phần còn lại của bàn cờ để hút mắt ngay vào nước thí quân thiên tài
  const lightTheme = S.preset === 'modern_pop' || S.preset === 'avant';
  const maxDim = lightTheme ? 0.28 : 0.42;
  const dimPeak = df < 5 ? (df / 5) * maxDim : Math.max(0.12, maxDim - (df - 5) * 0.008);
  g.save();
  const grad = g.createRadialGradient(cx, cy, cell * 0.45, cx, cy, cell * 4.4);
  grad.addColorStop(0, 'rgba(2, 20, 22, 0)');
  grad.addColorStop(0.45, `rgba(2, 20, 22, ${(dimPeak * 0.55).toFixed(3)})`);
  grad.addColorStop(1, `rgba(2, 20, 22, ${dimPeak.toFixed(3)})`);
  g.fillStyle = grad;
  g.fillRect(left, topBoard, cell * 8, cell * 8);
  g.restore();

  // 2. Viền phát sáng quanh ô đích
  g.save();
  g.strokeStyle = glow;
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
      g.strokeStyle = glow;
      g.lineWidth = 7 * (1 - p) + 2;
      if (S.pixelated) {
        const half = Math.round((cell * 0.35 + maxR * ease(p)) / 6) * 6;
        g.strokeRect(cx - half, cy - half, half * 2, half * 2);
      } else {
        g.beginPath();
        g.arc(cx, cy, cell * 0.35 + maxR * ease(p), 0, Math.PI * 2);
        g.stroke();
      }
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
    if (S.pixelated) {
      const sz = Math.max(4, Math.round((rad * appear) / 4) * 4);
      g.save();
      g.globalAlpha = appear * twinkle;
      box(cx + ox * cell - sz / 2, cy + oy * cell - sz / 2, sz, sz, '#98FFF2', 0);
      g.restore();
    } else {
      drawStar4(cx + ox * cell, cy + oy * cell, rad * appear, '#98FFF2', appear * twinkle);
    }
  }
}

// Thẻ đồng hồ đếm ngược gọn gàng đặt PHÍA TRÊN BÀN CỜ (mặc định bỏ dòng CTA "DỪNG VIDEO · SUY NGHĨ").
function pauseCard(f, m, S, pauseColor, remaining, urgent) {
  const enter = ease((f - m.pause_start) / 8);
  const dy = -12 * (1 - enter);
  const hasCta = Boolean((m.pause_cta || '').trim());
  const cardH = hasCta ? 186 : 148;
  const y0 = (hasCta ? 124 : 150) + dy;
  const showRing = m.pause_show_countdown !== false;
  const secLeft = Math.max(1, Math.ceil((m.start - f) / fps));
  const beat = Math.sin((1 - ((m.start - f) % fps) / fps) * Math.PI);
  const rad = S.card_radius;

  g.save();
  g.globalAlpha = 0.25 + 0.75 * enter;

  if (S.card_shadow) {
    const off = S.preset === 'modern_pop' ? 9 : 6;
    box(72 + off, y0 + off, 936, cardH, S.card_shadow, rad);
  }
  box(72, y0, 936, cardH, S.card_bg, rad);
  g.strokeStyle = S.preset === 'classic' ? pauseColor + '88' : urgent ? pauseColor : S.card_border;
  g.lineWidth = S.preset === 'modern_pop' || S.preset === '8bit' ? 4 : 2;
  g.beginPath();
  g.roundRect(72, y0, 936, cardH, rad);
  g.stroke();

  if (showRing) {
    const cx = 148,
      cy = y0 + cardH / 2,
      r = hasCta ? 46 : 42;
    if (S.pixelated) {
      // Đồng hồ đếm ngược vuông 8-bit cổ điển
      box(cx - r, cy - r, r * 2, r * 2, S.ring_bg, 0);
      g.strokeStyle = pauseColor;
      g.lineWidth = 4;
      g.strokeRect(cx - r, cy - r, r * 2, r * 2);
      text(String(secLeft), cx, cy + 3, 62 + (urgent ? 6 : 2) * beat, pauseColor, 'center', S.font_display);
    } else {
      disk(cx, cy, r + 4, S.ring_bg);
      g.lineWidth = 7.5;
      g.strokeStyle = S.track_bg;
      g.beginPath();
      g.arc(cx, cy, r, 0, Math.PI * 2);
      g.stroke();
      g.strokeStyle = pauseColor;
      g.lineCap = 'round';
      g.beginPath();
      g.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + remaining * Math.PI * 2);
      g.stroke();
      text(
        String(secLeft),
        cx,
        cy + 2,
        Math.round((44 + (urgent ? 6 : 2.5) * beat) * (S.preset === 'avant' ? 0.96 : 1)),
        pauseColor,
        'center',
        S.font_display,
      );
    }
  }

  const rx = showRing ? 220 : 108,
    rw = showRing ? 756 : 864;
  if (hasCta) {
    box(rx, y0 + 22, 6, 20, pauseColor, S.pixelated ? 0 : 2);
    box(rx + 10, y0 + 22, 6, 20, pauseColor, S.pixelated ? 0 : 2);
    text(m.pause_cta.toUpperCase(), rx + 26, y0 + 32, 24, pauseColor, 'left', S.font_body);
    fit(m.pause_prompt || 'Tìm nước đi tốt nhất!', rx, y0 + 96, rw, 84, 38, S.text, 'left', S.font_body);
  } else {
    fit(m.pause_prompt || 'Tìm nước đi tốt nhất!', rx, y0 + 62, rw, 94, 41, S.text, 'left', S.font_body);
  }

  // Thanh tiến độ đếm ngược khớp phong cách preset
  const barY = y0 + cardH - 26;
  if (S.pixelated) {
    const blocks = 16;
    const gap = 6;
    const bw = (rw - gap * (blocks - 1)) / blocks;
    const active = Math.ceil(blocks * remaining);
    for (let k = 0; k < blocks; k++) {
      box(rx + k * (bw + gap), barY, bw, 10, k < active ? pauseColor : S.track_bg, 0);
    }
  } else {
    const barR = S.preset === 'avant' ? 0 : 5;
    const barH = S.preset === 'avant' ? 5 : 9;
    box(rx, barY, rw, barH, S.track_bg, barR);
    box(rx, barY, rw * remaining, barH, pauseColor, barR);
  }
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
  const S = getStyle();
  ensureStaticLayers(S);

  const m = cues[idx],
    pausing = m.pause_start != null && f >= m.pause_start && f < m.start,
    started = f >= m.start,
    landed = f >= m.land;
  const t = clamp((f - m.start) / (m.land - m.start)),
    u = t * t * (3 - 2 * t);
  const flip = story.orientation === 'black';
  const pauseSpan = pausing ? Math.max(1, m.start - m.pause_start) : 1;
  const pauseRemaining = pausing ? clamp((m.start - f) / pauseSpan) : 0;
  const pauseUrgent = pausing && pauseRemaining < 0.34;
  const pauseColor = pauseUrgent ? S.urgent : m.pause_accent || S.accent;
  const showBadge = story.show_badges && landed && m.label;
  const dramatic = !!(story.dramatic_brilliant !== false && showBadge && m.label === 'brilliant');

  // 1. Nền & họa tiết môi trường đã cache sẵn
  g.drawImage(cachedBackdrop, 0, 0);

  // 2. VÙNG TRÊN BÀN CỜ: Đồng hồ đếm ngược gọn (nếu pausing) hoặc Bình luận (notes[ply])
  const note = started && story.notes[m.ply];
  if (pausing) {
    pauseCard(f, m, S, pauseColor, pauseRemaining, pauseUrgent);
  } else if (note) {
    const enter = ease((f - m.start) / 8);
    g.save();
    g.globalAlpha = 0.2 + 0.8 * enter;
    const ny = 152 + 10 * (1 - enter);
    if (S.preset === 'modern_pop') {
      box(72 + 8, ny + 8, 936, 128, S.frame_color, 12);
      box(72, ny, 936, 128, '#FFFFFF', 12);
      g.strokeStyle = S.frame_color;
      g.lineWidth = 4;
      g.beginPath();
      g.roundRect(72, ny, 936, 128, 12);
      g.stroke();
      box(88, ny + 22, 10, 84, dramatic ? S.brilliant_glow : S.accent, 4);
      fit(note, 118, ny + 64, 868, 106, 40, S.text, 'left', S.font_body);
    } else if (S.preset === '8bit') {
      box(72, ny, 936, 126, S.card_bg, 0);
      g.strokeStyle = dramatic ? S.brilliant_glow : S.accent;
      g.lineWidth = 4;
      g.strokeRect(72, ny, 936, 126);
      box(86, ny + 18, 8, 90, dramatic ? S.brilliant_glow : S.accent, 0);
      fit(note, 114, ny + 63, 872, 104, 38, S.text, 'left', S.font_body);
    } else {
      const barW = S.preset === 'avant' ? 4 : 7;
      box(72, ny, barW, 126, dramatic ? S.brilliant_glow : S.accent, S.preset === 'avant' ? 0 : 3.5);
      fit(note, 100, ny + 63, 906, 168, 45, S.text, 'left', S.font_body);
    }
    g.restore();
  }

  // 3. Tên 2 kỳ thủ (mặc định ẩn ký hiệu nước đi 23. Be7#, chỉ hiện nếu show_move_notation === true)
  function player(color, y) {
    const active = (started || pausing) && color === m.color;
    const isLightBg = S.preset === 'modern_pop' || S.preset === 'avant';
    const photo = playerPhotos[color];
    if (photo) {
      const cx = 105, r = 30;
      const side = color === 'w' ? '#FFFFFF' : '#17191D';
      const crop = Math.min(photo.naturalWidth, photo.naturalHeight);
      g.save();
      g.beginPath();
      g.roundRect(cx - r, y - r, 2 * r, 2 * r, S.pixelated ? 2 : r);
      g.fillStyle = S.ring_bg;
      g.fill();
      g.strokeStyle = active ? S.accent : S.muted;
      g.lineWidth = 5;
      g.stroke();
      g.clip();
      g.drawImage(photo, (photo.naturalWidth - crop) / 2, (photo.naturalHeight - crop) * 0.32,
        crop, crop, cx - r, y - r, r * 2, r * 2);
      g.restore();
      disk(cx + 23, y + 19, 11, color === 'w' ? '#22252A' : '#FAF8F4');
      disk(cx + 23, y + 19, 8, side);
    } else if (S.pixelated) {
      box(78, y - 16, 32, 32, color === 'w' ? S.text : S.muted, 0);
      if (color === 'b') box(83, y - 11, 22, 22, S.player_dot_dark, 0);
    } else {
      disk(94, y, 20, color === 'w' ? (isLightBg ? '#FFFFFF' : white) : S.muted);
      if (color === 'w' && isLightBg) {
        g.save();
        g.strokeStyle = S.text;
        g.lineWidth = 3;
        g.beginPath();
        g.arc(94, y, 19, 0, Math.PI * 2);
        g.stroke();
        g.restore();
      }
      if (color === 'b') disk(94, y, 15, S.player_dot_dark);
    }
    const nameX = photo ? 155 : 136;
    fit(names[color], nameX, y, 688 - nameX, 68, 36, active ? S.text : S.muted, 'left', S.font_body);
    if (story.show_move_notation && started && color === m.color) {
      text(
        m.number + (color === 'w' ? '. ' : '... ') + m.san,
        1006,
        y,
        Math.round(40 * S.display_scale),
        S.accent,
        'right',
        S.font_display,
      );
    } else if (pausing && color === m.color) {
      text(
        color === 'w' ? 'LƯỢT TRẮNG' : 'LƯỢT ĐEN',
        1006,
        y,
        Math.round(31 * (S.preset === '8bit' ? 1.18 : 1)),
        pauseColor,
        'right',
        S.preset === '8bit' ? S.font_display : S.font_body,
      );
    }
  }
  player(flip ? 'w' : 'b', 374);
  player(flip ? 'b' : 'w', 1446);

  // Hiệu ứng rung cực nhẹ (micro impact) trong 5 frame đầu khi nổ Brilliant dramatic
  const df = f - m.land;
  const shakeX = dramatic && df >= 0 && df < 6 ? Math.sin(df * 2.4) * 4 * (1 - df / 6) : 0;
  const shakeY = dramatic && df >= 0 && df < 6 ? Math.cos(df * 2.9) * 3 * (1 - df / 6) : 0;

  g.save();
  g.translate(shakeX, shakeY);

  // 4. Vẽ khung bàn cờ + bề mặt 64 ô có texture đã cache sẵn
  drawBoardFrame(S);
  g.drawImage(cachedBoard, left, topBoard);

  // 5. Highlight ô nước đi & vua bị chiếu + tọa độ bàn cờ
  const after = positions[idx + 1];
  const prev = idx > 0 ? cues[idx - 1] : null;
  const checkedKing =
    landed && m.check
      ? after.find((p) => p.type === 'k' && p.color !== m.color)
      : !started && prev && prev.check
        ? positions[idx].find((p) => p.type === 'k' && p.color !== prev.color)
        : null;

  const coordSize = S.preset === '8bit' ? 28 : 22;
  const coordFileY = S.board_frame === 'none' ? 1382 : 1396;
  const coordRankX = S.board_frame === 'none' ? 47 : 38;
  for (let i = 0; i < 8; i++) {
    const file = String.fromCharCode(97 + i);
    text(file, squareXY(file + '1')[0] + cell / 2, coordFileY, coordSize, S.coord, 'center', S.font_coord);
    text(i + 1, coordRankX, squareXY('a' + (i + 1))[1] + cell / 2, coordSize, S.coord, 'center', S.font_coord);
    for (let j = 0; j < 8; j++) {
      const sq = file + (8 - j),
        [x, y] = squareXY(sq);
      if (started && (sq === m.from || sq === m.to)) {
        const hl = dramatic && sq === m.to ? '#26E6D0CC' : sq === m.from ? S.highlight_from : S.highlight_to;
        box(x, y, cell, cell, hl);
      } else if (!started && prev && (sq === prev.from || sq === prev.to)) {
        box(x, y, cell, cell, sq === prev.from ? S.prev_from : S.prev_to);
      }
      if (checkedKing && sq === checkedKing.square) box(x, y, cell, cell, S.check_square);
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
  if (dramatic) drawBrilliantFX(f, m, S);

  // 6. Vẽ quân cờ (classic Path2D hoặc bộ SVG anarcandy / pixel / pirouetti)
  const moving = { [m.from]: m.to };
  if (m.castle) moving[(m.to[0] === 'g' ? 'h' : 'a') + m.from[1]] = (m.to[0] === 'g' ? 'f' : 'd') + m.from[1];
  const pending = [];
  for (const p of landed ? after : positions[idx]) {
    const [x, y] = squareXY(p.square);
    if (started && !landed && moving[p.square]) {
      const [tx, ty] = squareXY(moving[p.square]);
      pending.push([p.type, p.color, x + 6 + (tx - x) * u, y + 7 + (ty - y) * u, 13 * Math.sin(Math.PI * u), S]);
    } else piece(p.type, p.color, x + 6, y + 7, 0, S);
  }
  pending.forEach((args) => piece(...args));

  // 7. Chỉ hiện icon đánh giá trực tiếp trên bàn cờ
  if (showBadge) {
    const [x, y] = squareXY(m.to);
    const pop = ease((df + 1) / 7);
    const scale = dramatic
      ? df < 7
        ? 0.55 + 0.74 * pop
        : 1.08 + 0.21 * Math.exp(-(df - 6) * 0.25)
      : 0.64 + 0.36 * pop;
    badge(m.label, x + cell - 7, y + 8, scale, dramatic ? Math.max(0.4, 1 - df * 0.025) : 0, S);
  }

  // 8. Icon kết thúc ván cờ trên ô Vua: Chiếu hết (#), Đầu hàng (cờ trắng), Chiến thắng (vương miện), Hòa (½)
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
          outcomeBadge('draw', kx + cell - 7, ky + 8, s, S);
        }
      }
    } else {
      const loserK = findKing(outcome.loser);
      const winnerK = findKing(outcome.winner);
      if (loserK) {
        const [kx, ky] = squareXY(loserK.square);
        outcomeBadge(outcome.type, kx + cell - 7, ky + 8, s, S);
      }
      if (winnerK && winnerK.square !== m.to) {
        const [kx, ky] = squareXY(winnerK.square);
        outcomeBadge('win', kx + cell - 7, ky + 8, s, S);
      }
    }
  }
  g.restore();

  // 9. VÙNG DƯỚI BÀN CỜ (không có thanh tiến độ): Tên ván cờ + Biến thể khai cuộc khớp font từng preset
  const displayOpening = story.show_opening && cues.some((c) => c.opening);
  const opening = landed ? m.opening : cues[idx - 1]?.opening;
  const titleSize = Math.round((displayOpening && opening ? 58 : 62) * S.display_scale);
  if (displayOpening && opening) {
    fit(story.title, 72, 1554, 936, 126, titleSize, S.text, 'left', S.font_display);
    if (S.preset === 'avant') {
      box(72, 1624, 936, 1.5, 'rgba(24,23,21,0.22)', 0);
    }
    text(opening.eco, 74, 1662, Math.round(33 * (S.preset === '8bit' ? 1.2 : 1)), S.accent, 'left', S.preset === '8bit' ? S.font_display : S.font_body);
    fit(opening.name, 174, 1662, 834, 68, 35, S.muted, 'left', S.font_body);
  } else {
    fit(story.title, 72, 1592, 936, 152, titleSize, S.text, 'left', S.font_display);
  }
}
