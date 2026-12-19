"""Measure real RacingBars SVG text boxes on the render clock, including swaps."""
import unittest
from datetime import UTC, datetime, timedelta

from playwright.sync_api import sync_playwright

from backend.config import BASE_DIR
from backend.data_story import DataStory


CHECK = """() => {
  const chart = document.querySelector('#race').getBoundingClientRect();
  const boxes = [];
  const nodes = document.querySelectorAll('#race .label, #race .valueLabel, #race .rank, ' +
    '#race .tick text, #race .emoji-icon, #race image, #chart-unit');
  for (const node of nodes) {
    if (!node.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) continue;
    const r = node.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const text = node.textContent || node.tagName;
    if (r.left < chart.left - 1 || r.right > chart.right + 1)
      throw Error('Outside chart: ' + text + ' ' + JSON.stringify(r));
    for (const other of boxes) {
      const dx = Math.max(other.r.left - r.right, r.left - other.r.right);
      const dy = Math.max(other.r.top - r.bottom, r.top - other.r.bottom);
      if (dx < 8 && dy < 5) throw Error('Overlap: ' + text + ' / ' + other.text + ' gap ' + dx + ',' + dy);
    }
    boxes.push({text, r, node});
  }
  const bars = new Map([...document.querySelectorAll('#race .bar')].map(el =>
    [el.__data__.name, el.getBoundingClientRect()]));
  for (const {r, node} of boxes) {
    if (!node.__data__?.name) continue;
    const bar = bars.get(node.__data__.name);
    if (node.classList.contains('label') && bar.left - r.right < 12) throw Error('Name touches bar');
    if (node.classList.contains('valueLabel') && r.left - bar.right < 12) throw Error('Value touches bar');
  }
  return ['label', 'valueLabel'].map(cls => boxes.filter(b => b.node.classList.contains(cls)).length);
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
                    for frame in range(61):
                        if frame:
                            page.clock.run_for(round(frame*1000/30) - round((frame-1)*1000/30))
                        if frame == 60:
                            page.clock.run_for(250)
                        seg = min(frame // 30, 1)
                        page.evaluate("a=>window.frame(...a)", [frame, 60, seg, frame/30 - seg])
                        names, values = page.evaluate(CHECK)
                        self.assertEqual(values, names if show_values else 0)
                        self.assertEqual(names, count, f"frame {frame}")
                    page.close()
            browser.close()
