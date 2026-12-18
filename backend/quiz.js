const DEFAULT_QUIZ_PALETTES = {
  dark: {
    background: '#141923',
    surface: '#1E2634',
    border: '#2E3A4E',
    text: '#F4F6FA',
    muted: '#94A3B8',
    accent: '#3B82F6',
    urgent: '#E11D48',
    correct_bg: '#15803D',
    correct_text: '#FFFFFF',
    badge_bg: '#283347',
  },
  light: {
    background: '#F5F7FA',
    surface: '#FFFFFF',
    border: '#D8E0EB',
    text: '#101828',
    muted: '#526071',
    accent: '#1D4ED8',
    urgent: '#C81E1E',
    correct_bg: '#15803D',
    correct_text: '#FFFFFF',
    badge_bg: '#E8EEF6',
  },
};

function strokeRoundRect(x, y, w, h, r, color, lw = 2) {
  g.strokeStyle = color;
  g.lineWidth = lw;
  g.beginPath();
  g.roundRect(x, y, w, h, r);
  g.stroke();
}

function drawCycleClock(cx, cy, r, progress, secLeft, beat, pal, urgent) {
  const color = urgent ? pal.urgent : pal.accent;
  const startAngle = -Math.PI / 2;
  const sweepAngle = startAngle + progress * Math.PI * 2;

  g.save();
  // Mặt đồng hồ sạch kiểu studio
  disk(cx, cy, r + 14, pal.surface);
  g.strokeStyle = pal.border;
  g.lineWidth = 3;
  g.beginPath();
  g.arc(cx, cy, r + 14, 0, Math.PI * 2);
  g.stroke();

  // Miền quét 1 chu kỳ 360 độ (từ 12h quay trọn 1 vòng về 12h)
  if (progress > 0.002) {
    g.fillStyle = color + '26';
    g.beginPath();
    g.moveTo(cx, cy);
    g.arc(cx, cy, r - 4, startAngle, sweepAngle);
    g.closePath();
    g.fill();
  }

  // 12 vạch chia mặt đồng hồ
  for (let i = 0; i < 12; i++) {
    const a = startAngle + (i * Math.PI * 2) / 12;
    const major = i % 3 === 0;
    const r1 = r - (major ? 18 : 11);
    const r2 = r - 3;
    g.strokeStyle = major ? pal.muted : pal.border;
    g.lineWidth = major ? 4 : 2.5;
    g.lineCap = 'round';
    g.beginPath();
    g.moveTo(cx + Math.cos(a) * r1, cy + Math.sin(a) * r1);
    g.lineTo(cx + Math.cos(a) * r2, cy + Math.sin(a) * r2);
    g.stroke();
  }

  // Vòng ngoài nền + cung tròn tiến trình chạy hết 1 chu kỳ
  g.strokeStyle = pal.border;
  g.lineWidth = 10;
  g.beginPath();
  g.arc(cx, cy, r + 4, 0, Math.PI * 2);
  g.stroke();

  if (progress > 0.002) {
    g.strokeStyle = color;
    g.lineWidth = 10;
    g.lineCap = 'round';
    g.beginPath();
    g.arc(cx, cy, r + 4, startAngle, sweepAngle);
    g.stroke();
  }

  // Kim đồng hồ quét mượt theo chu kỳ 360 độ
  const handLen = r - 18;
  g.strokeStyle = color;
  g.lineWidth = 6;
  g.lineCap = 'round';
  g.beginPath();
  g.moveTo(cx, cy);
  g.lineTo(cx + Math.cos(sweepAngle) * handLen, cy + Math.sin(sweepAngle) * handLen);
  g.stroke();

  // Đầu chấm trên vòng ngoài tại vị trí kim quét
  disk(cx + Math.cos(sweepAngle) * (r + 4), cy + Math.sin(sweepAngle) * (r + 4), 8, color);

  // Vòng tâm hiển thị số giây còn lại rõ nét không bị kim đè
  disk(cx, cy, 42, pal.surface);
  g.strokeStyle = color + '66';
  g.lineWidth = 3;
  g.beginPath();
  g.arc(cx, cy, 42, 0, Math.PI * 2);
  g.stroke();
  text(String(secLeft), cx, cy + 2, 46 + (urgent ? 5 * Math.sin(beat * Math.PI) : 0), color, 'center', 'Heavy');
  g.restore();
}

function quiz(f, idx) {
  const basePal = DEFAULT_QUIZ_PALETTES[story.theme_mode === 'light' ? 'light' : 'dark'];
  const pal = {
    ...basePal,
    ...(story.palette || {}),
    ...(story.background ? { background: story.background } : {}),
    ...(story.accent ? { accent: story.accent } : {}),
  };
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

  // Nền phẳng theo theme_mode & color_preset
  box(0, 0, 1080, 1920, pal.background);

  // Header tối giản, bỏ icon tia sét kiểu AI-template
  fit(story.title, 72, 148, 760, 88, 42, pal.text, 'left', 'Heavy');
  text(idx + 1 + ' / ' + questions.length, 1008, 148, 34, pal.muted, 'right');
  const span = 936 / questions.length;
  questions.forEach((_, i) => {
    const active = i === idx;
    const fill = i < idx || (active && shown) ? pal.correct_bg : active ? pal.accent : pal.border;
    box(72 + i * span, 214, span - 8, 8, fill, 4);
  });

  // Câu hỏi lớn, thoáng, căn trái chuẩn editorial
  fit(q.question, 72, 420 + 18 * (1 - ease(elapsed / 8)), 936, 300, 72, pal.text, 'left', 'Heavy');

  // Danh sách 2–5 phương án
  const row = 720 / q.options.length,
    h = Math.min(170, row - 20);
  const top = 626 + (5 - q.options.length) * 14;
  q.options.forEach((value, i) => {
    const letter = String.fromCharCode(65 + i);
    const correct = shown && letter === q.answer;
    const enter = ease((elapsed - 1.4 * i) / 7);
    const y = top + i * Math.min(row, 202) + (1 - enter) * 24;
    const pulse = correct ? Math.sin(pop * Math.PI) * 8 : 0;
    g.save();
    g.globalAlpha = (0.3 + 0.7 * enter) * (shown && !correct ? 0.5 : 1);
    box(72 - pulse, y, 936 + 2 * pulse, h, correct ? pal.correct_bg : pal.surface, 20);
    if (!correct) strokeRoundRect(72, y, 936, h, 20, pal.border, 2.5);
    disk(148, y + h / 2, 37, correct ? '#FFFFFF28' : pal.badge_bg);
    text(letter, 148, y + h / 2 + 1, 37, correct ? pal.correct_text : pal.text, 'center', 'Heavy');
    fit(value, 214, y + h / 2, correct ? 658 : 746, h - 22, 48, correct ? pal.correct_text : pal.text);
    if (correct) {
      g.strokeStyle = pal.correct_text;
      g.lineWidth = 9;
      g.lineCap = 'round';
      g.lineJoin = 'round';
      g.beginPath();
      g.moveTo(906, y + h / 2);
      g.lineTo(924, y + h / 2 + 17);
      g.lineTo(958, y + h / 2 - 20);
      g.stroke();
    }
    g.restore();
  });

  // Vùng dưới: Đồng hồ 1 chu kỳ 360° khi suy nghĩ (bỏ chữ "CHỐT ĐÁP ÁN"), hoặc thẻ lời giải khi lộ đáp án
  if (!shown) {
    const secLeft = Math.max(1, Math.ceil((cue.reveal - f) / fps));
    const beat = 1 - ((cue.reveal - f) % fps) / fps;
    drawCycleClock(540, 1592, 102, progress, secLeft, beat, pal, urgent);
  } else {
    const dy = 18 * (1 - pop);
    const cardY = 1468 + dy;
    g.save();
    g.globalAlpha = 0.25 + 0.75 * pop;
    box(72, cardY, 936, 232, pal.surface, 22);
    strokeRoundRect(72, cardY, 936, 232, 22, pal.correct_bg, 3);
    box(104, cardY + 34, 68, 68, pal.correct_bg, 14);
    text(q.answer, 138, cardY + 70, 40, pal.correct_text, 'center', 'Heavy');
    fit(
      q.explanation || q.options[q.answer.charCodeAt(0) - 65],
      198,
      cardY + 116,
      776,
      180,
      40,
      pal.text,
    );
    g.restore();
  }
}
