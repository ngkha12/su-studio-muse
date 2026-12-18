function quiz(f, idx) {
  const { accent, background, questions } = story;
  const q = questions[idx],
    cue = cues[idx],
    elapsed = f - cue.start;
  const shown = f >= cue.reveal,
    pop = ease((f - cue.reveal) / 9);
  const remaining = clamp((cue.reveal - f) / (cue.reveal - cue.start));
  const urgent = remaining < 0.34,
    mint = '#6DF3BC',
    ink = '#17152D';
  const timer = shown ? mint : urgent ? '#FF9377' : accent;
  box(0, 0, 1080, 1920, background);

  // The header is fixed while each new question rises into place.
  box(72, 124, 72, 72, accent, 20);
  g.save();
  g.translate(86, 135);
  g.fillStyle = ink;
  g.fill(new Path2D('M25 0H43L28 19H43L12 53L18 30H2Z'));
  g.restore();
  fit(story.title, 168, 161, 615, 95, 43, white);
  text(String(idx + 1).padStart(2, '0') + ' / ' + questions.length, 996, 161, 38, white, 'right');
  const span = 936 / questions.length;
  questions.forEach((_, i) =>
    box(
      72 + i * span,
      236,
      span - 7,
      12,
      i < idx || (i === idx && shown) ? mint : i === idx ? accent : '#FFFFFF33',
      6,
    ),
  );
  fit(q.question, 72, 454 + 20 * (1 - ease(elapsed / 8)), 936, 328, 77, white, 'left', 'Heavy');
  const row = 750 / q.options.length,
    h = Math.min(186, row - 22);
  const top = 664 + (5 - q.options.length) * 12;
  q.options.forEach((value, i) => {
    const letter = String.fromCharCode(65 + i);
    const correct = shown && letter === q.answer;
    const enter = ease((elapsed - 1.5 * i) / 7);
    const y = top + i * Math.min(row, 218) + (1 - enter) * 28;
    const pulse = correct ? Math.sin(pop * Math.PI) * 12 : 0;
    g.save();
    g.globalAlpha = (0.3 + 0.7 * enter) * (shown && !correct ? 0.58 : 1);
    box(72 - pulse, y, 936 + 2 * pulse, h, correct ? mint : '#FFFFFF14', 32);
    disk(150, y + h / 2, 41, correct ? ink : '#FFFFFF1D');
    text(letter, 150, y + h / 2, 41, correct ? mint : white, 'center', 'Heavy');
    fit(value, 222, y + h / 2, correct ? 650 : 738, h - 20, 54, correct ? ink : white);
    if (correct) {
      g.strokeStyle = ink;
      g.lineWidth = 10;
      g.lineCap = 'round';
      g.lineJoin = 'round';
      g.beginPath();
      g.moveTo(902, y + h / 2);
      g.lineTo(921, y + h / 2 + 18);
      g.lineTo(957, y + h / 2 - 22);
      g.stroke();
    }
    g.restore();
  });
  if (!shown) {
    const n = Math.ceil((cue.reveal - f) / fps);
    const beat = 1 - ((cue.reveal - f) % fps) / fps;
    text('CHỐT ĐÁP ÁN', 74, 1500, 35, timer);
    text(n + 's', 996, 1496, 62 + (urgent ? 6 * beat : 0), timer, 'right', 'Heavy');
    box(74, 1566, 922, 24, '#FFFFFF22', 12);
    box(74, 1566, 922 * remaining, 24, timer, 12);
  } else {
    text('ĐÁP ÁN  ' + q.answer, 74, 1464, 34, mint);
    fit(
      q.explanation || q.options[q.answer.charCodeAt(0) - 65],
      74,
      1580 + 20 * (1 - pop),
      917,
      170,
      45,
      white,
    );
  }
}
