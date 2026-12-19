const QUIZ_FALLBACK_PALETTES = {
  dark: {
    background: '#171614',
    surface: '#23211E',
    border: '#3A3631',
    title: '#FFFFFF',
    question: '#FFFFFF',
    text: '#F5F2EC',
    muted: '#ABA398',
    accent: '#E0A443',
    urgent: '#D94E3B',
    correct_bg: '#E0A443',
    correct_text: '#171614',
    correct_check: '#171614',
    badge_bg: '#322E29',
  },
  light: {
    background: '#F6F5F2',
    surface: '#FFFFFF',
    border: '#DDD9D0',
    title: '#121110',
    question: '#121110',
    text: '#1E1D1B',
    muted: '#6E6A63',
    accent: '#B5781E',
    urgent: '#C1392B',
    correct_bg: '#181715',
    correct_text: '#FFFFFF',
    correct_check: '#E5B352',
    badge_bg: '#ECEAE4',
  },
};

function strokeRoundRect(x, y, w, h, r, color, lw = 2) {
  g.strokeStyle = color;
  g.lineWidth = lw;
  g.beginPath();
  g.roundRect(x, y, w, h, r);
  g.stroke();
}

// Đồng hồ kim tối giản kiểu Braun/Dieter Rams: quét trọn 1 chu kỳ 360°, không số đếm.
function drawCycleClock(cx, cy, r, progress, pal, urgent) {
  const color = urgent ? pal.urgent : pal.accent;
  const startAngle = -Math.PI / 2;
  const sweepAngle = startAngle + progress * Math.PI * 2;

  g.save();
  // Mặt đồng hồ lì + viền kép tinh tế
  disk(cx, cy, r + 14, pal.surface);
  g.strokeStyle = pal.border;
  g.lineWidth = 3;
  g.beginPath();
  g.arc(cx, cy, r + 14, 0, Math.PI * 2);
  g.stroke();

  // Miền quét mềm chạy tròn 1 chu kỳ từ 12h quay về 12h
  if (progress > 0.002) {
    g.fillStyle = color + '28';
    g.beginPath();
    g.moveTo(cx, cy);
    g.arc(cx, cy, r - 6, startAngle, sweepAngle);
    g.closePath();
    g.fill();
  }

  // 12 vạch chia chính xác (4 vạch chính 12-3-6-9 đậm hơn)
  for (let i = 0; i < 12; i++) {
    const a = startAngle + (i * Math.PI * 2) / 12;
    const major = i % 3 === 0;
    const r1 = r - (major ? 22 : 12);
    const r2 = r - 4;
    g.strokeStyle = major ? pal.text : pal.muted;
    g.globalAlpha = major ? 0.72 : 0.35;
    g.lineWidth = major ? 4.5 : 2.5;
    g.lineCap = 'round';
    g.beginPath();
    g.moveTo(cx + Math.cos(a) * r1, cy + Math.sin(a) * r1);
    g.lineTo(cx + Math.cos(a) * r2, cy + Math.sin(a) * r2);
    g.stroke();
  }
  g.globalAlpha = 1;

  // Vòng ngoài nền + cung tròn tiến trình
  g.strokeStyle = pal.border;
  g.lineWidth = 8;
  g.beginPath();
  g.arc(cx, cy, r + 4, 0, Math.PI * 2);
  g.stroke();

  if (progress > 0.002) {
    g.strokeStyle = color;
    g.lineWidth = 8;
    g.lineCap = 'round';
    g.beginPath();
    g.arc(cx, cy, r + 4, startAngle, sweepAngle);
    g.stroke();
  }

  // Kim quét mảnh sắc nét có đuôi đối trọng (không vẽ số đếm)
  const handLen = r - 18;
  const tailLen = 18;
  g.strokeStyle = color;
  g.lineWidth = 6;
  g.lineCap = 'round';
  g.beginPath();
  g.moveTo(cx - Math.cos(sweepAngle) * tailLen, cy - Math.sin(sweepAngle) * tailLen);
  g.lineTo(cx + Math.cos(sweepAngle) * handLen, cy + Math.sin(sweepAngle) * handLen);
  g.stroke();

  // Trục tâm kim gọn gàng
  disk(cx, cy, 11, color);
  disk(cx, cy, 4.5, pal.surface);
  g.restore();
}

function quiz(f, idx) {
  const pal = story.palette || QUIZ_FALLBACK_PALETTES[story.theme_mode === 'light' ? 'light' : 'dark'];
  const { questions } = story;
  const q = questions[idx],
    cue = cues[idx],
    elapsed = f - cue.start;
  const shown = f >= cue.reveal,
    pop = ease((f - cue.reveal) / 9);
  const thinkFrames = Math.max(1, cue.reveal - cue.start);
  const progress = clamp((f - cue.start) / thinkFrames);
  const remaining = 1 - progress;
  const urgent = !shown && remaining < 0.34;

  box(0, 0, 1080, 1920, pal.background);

  // Vùng an toàn TikTok 9:16 (1080×1920): chừa trống >= 230px phía trên và >= 350px phía dưới.
  // Header editorial tương phản cao (mép trên >= 232px, không bị dính thanh điều hướng TikTok)
  fit(story.title, 72, 276, 770, 88, 46, pal.title, 'left', 'Heavy');
  text(idx + 1 + ' / ' + questions.length, 1008, 276, 34, pal.muted, 'right');
  const span = 936 / questions.length;
  questions.forEach((_, i) => {
    const active = i === idx;
    const fill = i < idx || (active && shown) ? pal.accent : active ? pal.title : pal.border;
    box(72 + i * span, 334, span - 8, 6, fill, 3);
  });

  // Câu hỏi nổi bật, cỡ lớn, tương phản tuyệt đối (y = 362..610)
  fit(q.question, 72, 486 + 16 * (1 - ease(elapsed / 8)), 936, 248, 72, pal.question, 'left', 'Heavy');

  // 2–5 phương án sạch, có độ tương phản rõ khi mở đáp án (y = 634..1282)
  const row = 648 / q.options.length,
    h = Math.min(152, row - 18);
  const top = 634 + (5 - q.options.length) * 10;
  q.options.forEach((value, i) => {
    const letter = String.fromCharCode(65 + i);
    const correct = shown && letter === q.answer;
    const enter = ease((elapsed - 1.4 * i) / 7);
    const y = top + i * Math.min(row, 184) + (1 - enter) * 22;
    const pulse = correct ? Math.sin(pop * Math.PI) * 6 : 0;
    g.save();
    g.globalAlpha = (0.3 + 0.7 * enter) * (shown && !correct ? 0.38 : 1);
    box(72 - pulse, y, 936 + 2 * pulse, h, correct ? pal.correct_bg : pal.surface, 16);
    if (!correct) strokeRoundRect(72, y, 936, h, 16, pal.border, 2);
    disk(146, y + h / 2, 33, correct ? (story.theme_mode === 'light' ? '#FFFFFF22' : '#0000001A') : pal.badge_bg);
    text(letter, 146, y + h / 2 + 1, 33, correct ? pal.correct_text : pal.text, 'center', 'Heavy');
    fit(value, 210, y + h / 2, correct ? 662 : 750, h - 22, 46, correct ? pal.correct_text : pal.text);
    if (correct) {
      g.strokeStyle = pal.correct_check || pal.correct_text;
      g.lineWidth = 9;
      g.lineCap = 'round';
      g.lineJoin = 'round';
      g.beginPath();
      g.moveTo(908, y + h / 2);
      g.lineTo(926, y + h / 2 + 16);
      g.lineTo(960, y + h / 2 - 19);
      g.stroke();
    }
    g.restore();
  });

  // Vùng dưới (y <= 1564, chừa >= 356px vùng an toàn đáy TikTok): Đồng hồ 1 chu kỳ hoặc giải thích editorial
  if (!shown) {
    drawCycleClock(540, 1458, 92, progress, pal, urgent);
  } else {
    const dy = 16 * (1 - pop);
    const explain = q.explanation || q.options[q.answer.charCodeAt(0) - 65];
    g.save();
    g.globalAlpha = 0.2 + 0.8 * pop;
    box(72, 1344 + dy, 92, 5, pal.accent, 2.5);
    fit(explain, 72, 1456 + dy, 936, 188, 44, pal.text);
    g.restore();
  }
}
