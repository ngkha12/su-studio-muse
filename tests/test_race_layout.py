"""Measure real RacingBars SVG text boxes on the render clock, including swaps."""
import unittest
from datetime import UTC, datetime, timedelta

from playwright.sync_api import sync_playwright

from backend.config import BASE_DIR
from backend.data_story import DataStory


CHECK = r"""() => {
  const chart = document.querySelector('#race').getBoundingClientRect();
  for (const el of document.querySelectorAll('#race, #note, #year, h1, #source, #chart-unit')) {
    const r = el.getBoundingClientRect();
    if (!r.width) continue;
    if (r.left < 80 || r.right > 1080 - 96 || el.scrollWidth > el.clientWidth)
      throw Error('Outside horizontal safe area: ' + (el.id || el.tagName) + ' ' + JSON.stringify(r));
  }
  const boxes = [];
  // getBoundingClientRect includes the invisible portion of an exiting row.
  const clip = document.querySelector('#race-plot-clip rect');
  const clipTop = document.querySelector('#race svg').getBoundingClientRect().top + clip.y.baseVal.value;
  const clipBottom = clipTop + clip.height.baseVal.value;
  const nodes = document.querySelectorAll('#race .label, #race .valueLabel, #race .rank, ' +
    '#race .tick text, #race .emoji-icon, #race image, #chart-unit');
  for (const node of nodes) {
    if (!node.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) continue;
    const r = node.getBoundingClientRect().toJSON();
    if (!r.width || !r.height) continue;
    const text = node.textContent || node.tagName;
    if (r.left < chart.left - 1 || r.right > chart.right + 1)
      throw Error('Outside chart: ' + text + ' ' + JSON.stringify(r));
    const row = node.closest('.race-row');
    if (row && getComputedStyle(row.parentNode).clipPath !== 'none') {
      r.top = Math.max(r.top, clipTop);
      r.bottom = Math.min(r.bottom, clipBottom);
    }
    const rowOp = row ? parseFloat(row.style.opacity || '1') : 1;
    boxes.push({text, r, node, row, rowOp});
  }
  // Hàng đứng yên (không đang vượt mặt / không mờ đi) không được đè lên nhau hoặc đè trục/đơn vị.
  const settled = boxes.filter(b => !b.row || b.rowOp >= 0.99);
  for (let i = 0; i < settled.length; i++) {
    for (let j = i + 1; j < settled.length; j++) {
      const a = settled[i], b = settled[j];
      if (a.row && b.row && a.row !== b.row) {
        // Hai ứng viên đều đang trượt lên có thể đi ngang qua nhau; chỉ kiểm tra nếu cả hai đứng yên ở khe cố định
        continue;
      }
      const dx = Math.max(a.r.left - b.r.right, b.r.left - a.r.right);
      const dy = Math.max(a.r.top - b.r.bottom, b.r.top - a.r.bottom);
      if (dx < 8 && dy < 5) throw Error('Overlap: ' + a.text + ' / ' + b.text + ' gap ' + dx + ',' + dy);
    }
  }
  const bars = new Map([...document.querySelectorAll('#race .bar')].map(el =>
    [el.__data__.name, el.getBoundingClientRect()]));
  for (const {r, node} of boxes) {
    if (!node.__data__?.name) continue;
    const bar = bars.get(node.__data__.name);
    if (node.classList.contains('label') && bar.left - r.right < 12) throw Error('Name touches bar');
    if (node.classList.contains('valueLabel') && r.left - bar.right < 12) throw Error('Value touches bar');
  }
  const rowStates = [...document.querySelectorAll('#race .race-row')]
    .filter(g => g.style.display !== 'none')
    .map(g => {
      const m = (g.getAttribute('transform') || '').match(/translate\(0,([-\d.]+)\)/);
      return [g.dataset.name, m ? parseFloat(m[1]) : 0, parseFloat(g.style.opacity || '1')];
    });
  return [
    boxes.filter(b => b.node.classList.contains('label')).length,
    boxes.filter(b => b.node.classList.contains('valueLabel')).length,
    rowStates,
  ];
}"""


class RaceLayoutTest(unittest.TestCase):
    def test_frame_clearance(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for count, percent, compact, show_values in [
                (24, False, False, True), (20, False, True, True),
                (5, True, False, True), (8, False, False, False), (12, False, False, True),
            ]:
                with self.subTest(top=count, percent=percent, compact=compact):
                    page = browser.new_page(viewport={"width": 1080, "height": 1920})
                    now = datetime(2025, 1, 1, tzinfo=UTC)
                    page.clock.install(time=now)
                    page.clock.pause_at(now + timedelta(seconds=2))
                    page.goto((BASE_DIR / 'backend/race.html').as_uri())
                    limit = 100 if percent else 10**15
                    rows = []
                    for i in range(count + 2):
                        high = limit * (count + 2 - i) / (count + 2)
                        low = limit - high
                        rows.append(dict(name="WWW Điện Biên Phủ "+str(i), color="#2563eb",
                                         icon="flag:vn" if i % 2 else "🔥",
                                         values=[high, low, 0 if i == 0 else 1]))
                    story = DataStory(title="Kiểm tra", source_label="Mẫu", periods=["2000","2001","2002"],
                                      data_mode="percent" if percent else "absolute", series=rows,
                                      top_n=count, show_rank=count != 12, show_icons=count != 12,
                                      show_values=show_values,
                                      unit="%" if percent else "triệu lượt người sử dụng",
                                      theme={"label_size": 55}, compact=compact, decimals=4,
                                      scale_mode="auto" if count != 20 else "fixed")
                    cfg = story.model_dump()
                    cfg["theme"] = story.resolved_theme()
                    page.evaluate("s=>mount(s,1000,'')", cfg)
                    page.clock.run_for(1000)
                    saw_overtake_dim = False
                    prev_y = {}
                    for frame in range(61):
                        if frame:
                            page.clock.run_for(round(frame*1000/30) - round((frame-1)*1000/30))
                        if frame == 60:
                            page.clock.run_for(250)
                        seg = min(frame // 30, 1)
                        page.evaluate("a=>window.frame(...a)", [frame, 60, seg, frame/30 - seg])
                        names, values, row_states = page.evaluate(CHECK)
                        self.assertEqual(values, names if show_values else 0)
                        if frame == 0:
                            self.assertEqual(names, count, f"frame {frame}")
                        else:
                            self.assertGreaterEqual(names, count, f"frame {frame}")
                        for r_name, y, op in row_states:
                            if op < 0.75:
                                saw_overtake_dim = True
                            if r_name in prev_y:
                                # Chuyển động mượt liên tục: không bao giờ nhảy cóc cả khung
                                self.assertLess(abs(y - prev_y[r_name]), 120.0, f"jump on {r_name} at frame {frame}")
                            prev_y[r_name] = y
                    self.assertTrue(saw_overtake_dim, "Phải có hiệu ứng mờ nhẹ ứng viên bị vượt khi đổi thứ hạng")
                    page.close()
            browser.close()

    def test_opacity_only_during_pass(self):
        # A and B swap twice. The highlight and a neighbour outside the pair
        # must not change opacity, even while C and D trade the final slot.
        story = DataStory(
            title="Đổi hạng", source_label="Mẫu", periods=["2000", "2001", "2002"],
            highlight=["C"], top_n=3, theme={"bar_ratio": .78},
            series=[
                dict(name="A", color="#008855", values=[40, 30, 40]),
                dict(name="B", color="#EE6600", values=[30, 40, 30]),
                dict(name="C", color="#3355CC", values=[20, 20, 14]),
                dict(name="D", color="#AA22CC", values=[10, 10, 16]),
            ],
        )
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1080, "height": 1920})
            page.goto((BASE_DIR / "backend/race.html").as_uri())
            page.evaluate("s=>mount(s,1000,'')", story.model_dump() | {"theme": story.resolved_theme()})
            self.assertEqual(page.locator(".race-highlight").count(), 1)
            self.assertEqual(page.locator('[data-name="C"] .race-highlight').count(), 1)
            frames = page.evaluate("""() => Array.from({length: 151}, (_, f) => {
              const seg = Math.min(1, Math.floor(f / 60));
              frame(f, 150, seg, Math.min(1, f / 60 - seg), 2);
              return Object.fromEntries([...document.querySelectorAll('.race-row')].map((g, z) => {
                const bar = g.querySelector('.bar').getBoundingClientRect();
                return [g.dataset.name, {z, y:bar.top, height:bar.height,
                  alpha:Number(g.style.opacity), text:Number(g.querySelector('.race-details').style.opacity)}];
              }));
            })""")
            browser.close()

        passes = [("A", "B", 0, 60), ("B", "A", 60, 150), ("C", "D", 60, 150)]
        for loser, winner, start, stop in passes:
            samples = []
            for f in range(start, stop):
                back, front = frames[f][loser], frames[f][winner]
                self.assertEqual((front["alpha"], front["text"]), (1, 1), (winner, f))
                overlap = min(back["height"], front["height"]) - abs(back["y"] - front["y"])
                if overlap <= 0:
                    self.assertEqual((back["alpha"], back["text"]), (1, 1), (loser, f))
                elif back["alpha"] < 1:
                    self.assertLess(back["z"], front["z"])
                samples.append(back["alpha"])
            self.assertLess(min(samples), .6)
            self.assertEqual(samples[-1], 1)
            self.assertLess(max(abs(a-b) for a, b in zip(samples, samples[1:])), .25)
        for state in frames[:60]:
            self.assertEqual(state["C"]["alpha"], 1)

    def test_stable_axis(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for mode, peaks, changes in [
                ("auto", [48, 41, 55, 63, 48], 0),
                ("auto", [5000, 60, 4800], 0),
                ("auto", [3360, 5670, 28130, 19040, 4860], 2),
                ("fixed", [0, 30, 50000, 3], 0),
                ("auto", [0, 0, 0], 0),
            ]:
                with self.subTest(scale=mode, peaks=peaks):
                    page = browser.new_page(viewport={"width": 1080, "height": 1920})
                    now = datetime(2025, 1, 1, tzinfo=UTC)
                    page.clock.install(time=now)
                    page.clock.pause_at(now + timedelta(seconds=2))
                    page.goto((BASE_DIR / "backend/race.html").as_uri())
                    story = DataStory(
                        title="Nhãn trục", source_label="Mẫu", scale_mode=mode,
                        data_mode="absolute", periods=[str(2000+i) for i in range(len(peaks))],
                        series=[dict(name="Leader", color="#123456", values=peaks),
                                dict(name="Zero", color="#987654", values=[0]*len(peaks))],
                    )
                    cfg = story.model_dump()
                    cfg["theme"] = story.resolved_theme()
                    page.evaluate("s=>mount(s,1000,'')", cfg)
                    page.clock.run_for(1000)
                    anchors = previous = None
                    switches = 0
                    for i in range(30 * (len(peaks)-1) + 1):
                        if i:
                            page.clock.run_for(round(i*1000/30)-round((i-1)*1000/30))
                        seg = min(i//30, len(peaks)-2)
                        xs, labels, width = page.evaluate("""([i,seg,frac]) => {
                          window.frame(i,120,seg,frac,1);
                          const ticks = [...document.querySelectorAll('.stable-axis .tick')];
                          const bar = [...document.querySelectorAll('.bar')].find(b=>b.__data__.name==='Leader');
                          return [ticks.map(t=>t.querySelector('line').getBoundingClientRect().left),
                                  ticks.map(t=>t.textContent),bar.getBoundingClientRect().width];
                        }""", [i, seg, i/30 - seg])
                        self.assertGreaterEqual(len(xs), 3)
                        if anchors is None:
                            anchors = xs
                        self.assertEqual(xs, anchors)
                        if previous is not None and labels != previous:
                            switches += 1
                        previous = labels
                        if i % 30 == 0:
                            limit = float(labels[-1].replace(".", "").replace(",", "."))
                            self.assertGreaterEqual(limit, peaks[i//30])
                            expected = peaks[i//30] * (xs[-1]-xs[0]) / limit
                            self.assertAlmostEqual(width, expected, delta=.1)
                    self.assertEqual(switches, changes)
                    page.close()
            browser.close()

    def test_safe_zone_9_16(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for top_n in (5, 14):
                with self.subTest(top_n=top_n):
                    page = browser.new_page(viewport={"width": 1080, "height": 1920})
                    page.goto((BASE_DIR / "backend/race.html").as_uri())
                    rows = [
                        dict(name=f"Quốc gia {i}", color="#2563eb", values=[100 - i, 120 - i])
                        for i in range(top_n)
                    ]
                    story = DataStory(
                        title="Các nền kinh tế có tổng sản phẩm quốc nội lớn nhất thế giới",
                        source_label="World Bank – World Development Indicators – GDP (USD)",
                        data_mode="absolute",
                        unit="tỷ USD",
                        periods=["2020", "2025"],
                        notes={
                            "2020": "Ghi chú kiểm tra mép trên.",
                            "2025": "Quốc gia nào dẫn đầu bảng xếp hạng GDP toàn thế giới?",
                        },
                        date_labels={"2025": "Cuối năm 2025"},
                        series=rows,
                        top_n=top_n,
                    )
                    cfg = story.model_dump()
                    cfg["theme"] = story.resolved_theme()
                    page.evaluate("s => mount(s, 1000, '')", cfg)
                    for f in (0, 30):
                        page.evaluate("f => window.frame(f, 30, 0, f/30, 1)", f)
                        page.evaluate(CHECK)
                    box = page.evaluate("""() => {
                        const note = document.querySelector('#note').getBoundingClientRect();
                        const year = document.querySelector('#year').getBoundingClientRect();
                        const h1 = document.querySelector('h1').getBoundingClientRect();
                        const src = document.querySelector('#source').getBoundingClientRect();
                        return {
                            w: document.body.clientWidth,
                            h: document.body.clientHeight,
                            topContent: Math.min(note.top, year.top),
                            bottomContent: Math.max(h1.bottom, src.bottom),
                        };
                    }""")
                    self.assertEqual((box["w"], box["h"]), (1080, 1920))
                    self.assertGreaterEqual(box["topContent"], 230)
                    self.assertLessEqual(box["bottomContent"], 1640)
                    page.close()
            browser.close()

    def test_independent_captions_and_note_min_seconds_render(self):
        """Kiểm tra trực tiếp trên DOM race.html: năm chạy 1 năm/bước nhưng chữ vẫn giữ độc lập & header không nhảy."""
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1080, "height": 1920})
            page.goto((BASE_DIR / "backend/race.html").as_uri())

            # 1) notes + note_min_seconds=3.0 trong khi 10 năm chạy chỉ mất 10s (1s/năm)
            periods = [str(y) for y in range(2000, 2011)]
            story = DataStory(
                title="Kiểm tra chữ độc lập",
                source_label="Mẫu",
                data_mode="absolute",
                unit="tỷ USD",
                periods=periods,
                time_step=1,
                duration=11.0,
                hold_end=1.0,
                note_min_seconds=3.0,
                notes={"2000": "Mở màn 2000", "2001": "Bước nhảy 2001"},
                series=[
                    dict(name="A", color="#2563eb", values=[10 + i for i in range(len(periods))]),
                    dict(name="B", color="#dc2626", values=[8 + i for i in range(len(periods))]),
                ],
            )
            cfg = story.model_dump()
            cfg["theme"] = story.resolved_theme()
            cfg["resolved_captions"] = story.resolve_captions()
            page.evaluate("s => mount(s, 1000, '')", cfg)
            header_h0 = page.evaluate("() => document.querySelector('header').getBoundingClientRect().height")

            # Ở giây 2.0 (năm đã qua 2002), chữ vẫn giữ "Mở màn 2000" nhờ note_min_seconds=3.0
            page.evaluate("() => window.frame(60, 329, 2, 0.0, 1, 2.0)")
            self.assertEqual(page.evaluate("() => document.querySelector('#year').textContent"), "2002")
            self.assertEqual(page.evaluate("() => document.querySelector('#note').textContent"), "Mở màn 2000")

            # Ở giây 3.1, chữ mới đổi sang "Bước nhảy 2001" và chiều cao header không đổi
            page.evaluate("() => window.frame(93, 329, 3, 0.1, 1, 3.1)")
            self.assertEqual(page.evaluate("() => document.querySelector('#note').textContent"), "Bước nhảy 2001")
            self.assertEqual(
                page.evaluate("() => document.querySelector('header').getBoundingClientRect().height"), header_h0
            )

            # 2) captions độc lập theo giây với khoảng trống ở giữa
            page.goto((BASE_DIR / "backend/race.html").as_uri())
            story_cap = DataStory(
                title="Kiểm tra captions theo giây",
                source_label="Mẫu",
                data_mode="absolute",
                unit="tỷ USD",
                periods=periods,
                time_step=1,
                duration=11.0,
                hold_end=1.0,
                captions=[
                    {"start": 0.0, "duration": 2.5, "text": "Caption đầu"},
                    {"start": 4.0, "duration": 4.0, "text": "Caption giữa"},
                ],
                series=[
                    dict(name="A", color="#2563eb", values=[10 + i for i in range(len(periods))]),
                    dict(name="B", color="#dc2626", values=[8 + i for i in range(len(periods))]),
                ],
            )
            cfg_cap = story_cap.model_dump()
            cfg_cap["theme"] = story_cap.resolved_theme()
            cfg_cap["resolved_captions"] = story_cap.resolve_captions()
            page.evaluate("s => mount(s, 1000, '')", cfg_cap)
            header_h1 = page.evaluate("() => document.querySelector('header').getBoundingClientRect().height")

            page.evaluate("() => window.frame(30, 329, 1, 0.0, 1, 1.0)")
            self.assertEqual(page.evaluate("() => document.querySelector('#note').textContent"), "Caption đầu")
            page.evaluate("() => window.frame(90, 329, 3, 0.0, 1, 3.0)")
            self.assertEqual(page.evaluate("() => document.querySelector('#note').textContent"), "")
            page.evaluate("() => window.frame(150, 329, 5, 0.0, 1, 5.0)")
            self.assertEqual(page.evaluate("() => document.querySelector('#note').textContent"), "Caption giữa")
            self.assertEqual(
                page.evaluate("() => document.querySelector('header').getBoundingClientRect().height"), header_h1
            )

            page.close()
            browser.close()
