"""Render RacingBars under a frame-stepped Playwright clock, with Su Studio's BGM & multi-source icons."""

import asyncio
import base64
import json
import random
import re
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

import httpx
from playwright.async_api import async_playwright
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import ASSETS_DIR, BASE_DIR, FFMPEG_BIN, JOBS_DIR, OUTPUTS_DIR
from .models import RenderConfig
from .renderer import _extract_standard_wav, _pick_bgm_track

FPS = 30
# Toàn bộ 15 bản nhạc Kevin MacLeod CC BY 4.0 chia theo 6 nhóm mood/theme.
BGM_GROUPS: dict[str, dict[str, str]] = {
    "cinematic": {
        "impact_prelude": "Impact Prelude",
        "interloper": "Interloper",
        "five_armies": "Five Armies",
    },
    "chess": {
        "measured_paces": "Measured Paces",
        "the_escalation": "The Escalation",
        "constance": "Constance",
    },
    "chess_pop": {
        "funk_game_loop": "Funk Game Loop",
        "pamgaea": "Pamgaea",
    },
    "chess_8bit": {
        "bit_quest": "Bit Quest",
        "8bit_dungeon_boss": "8bit Dungeon Boss",
    },
    "chess_avant": {
        "cool_vibes": "Cool Vibes",
        "bass_walker": "Bass Walker",
    },
    "trivia": {
        "lobby_time": "Lobby Time",
        "cipher": "Cipher",
        "funkorama": "Funkorama",
    },
}
SCORES: dict[str, str] = {k: v for group in BGM_GROUPS.values() for k, v in group.items()}
SCORE_DIR: dict[str, str] = {k: folder for folder, group in BGM_GROUPS.items() for k in group}

Hex = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
DOMAIN_RE = re.compile(r"^[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$")
FLAG_CODES = frozenset({
    "ru", "vn", "cn", "us", "jp", "kr", "gb", "fr", "de", "it", "es", "in", "br", "ca", "au", "nz",
    "ua", "pl", "id", "nl", "be", "at", "ie", "th", "sg", "my", "ph", "se", "fi", "dk", "no", "ch",
    "tr", "sa", "ae", "il", "ir", "pk", "mx", "ar", "cl", "co", "za", "eg", "ng", "pt", "gr", "cz",
    "tw", "hk", "kp", "eu",
})

# 3 preset phong cách Data Race (human editorial: không tím, không navy, không xanh lá alien).
RACE_STYLE_PRESETS: dict[str, dict[str, str]] = {
    "modern": {
        "header_bg": "#181818",
        "header_text": "#FFFFFF",
        "header_muted": "#B8B8B8",
        "background": "#FFFFFF",
        "text": "#141414",
        "muted": "#6E6E6E",
        "grid": "#EAEAEA",
        "footer_bg": "#141414",
        "footer_text": "#FFFFFF",
        "footer_muted": "#A3A3A3",
        "accent": "#DC2626",
    },
    "classy": {
        "header_bg": "#161615",
        "header_text": "#F5F1E8",
        "header_muted": "#B8B2A6",
        "background": "#FFFFFF",
        "text": "#161615",
        "muted": "#6E6A63",
        "grid": "#EAE7E0",
        "footer_bg": "#161615",
        "footer_text": "#F5F1E8",
        "footer_muted": "#ABA498",
        "accent": "#D6B46C",
    },
    "playful": {
        "header_bg": "#E5532D",
        "header_text": "#FFFFFF",
        "header_muted": "#FFE8DF",
        "background": "#FFFFFF",
        "text": "#1C1917",
        "muted": "#6B6661",
        "grid": "#EDEAE4",
        "footer_bg": "#F4B41A",
        "footer_text": "#1C1917",
        "footer_muted": "#4A3F23",
        "accent": "#FFD166",
    },
}


@lru_cache(maxsize=1)
def _simple_icons_meta() -> dict[str, str]:
    path = BASE_DIR / "frontend/node_modules/simple-icons/data/simple-icons.json"
    if not path.is_file():
        return {}
    items = json.loads(path.read_text(encoding="utf-8"))
    return {item["slug"]: item.get("hex", "181818") for item in items if "slug" in item}


@lru_cache(maxsize=1)
def _iconify_logos_data() -> dict:
    path = BASE_DIR / "frontend/node_modules/@iconify-json/logos/icons.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _svg_data_uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def _resolve_icon_kind(icon: str) -> str:
    """Kiểm tra & phân loại icon hợp lệ: flag:, si:, logo:, domain:, file cục bộ hoặc emoji."""
    s = icon.strip()
    low = s.lower()
    if low.startswith("flag:"):
        code = low[5:]
        if code in FLAG_CODES:
            return f"flag:{code}"
        raise ValueError(f"Không hỗ trợ mã cờ {icon}. Hỗ trợ: {', '.join(sorted(FLAG_CODES))}.")
    if low.startswith("si:"):
        slug = low[3:]
        if not re.fullmatch(r"[a-z0-9-]+", slug):
            raise ValueError(f"Slug simple-icons không hợp lệ: {icon}.")
        svg_path = BASE_DIR / "frontend/node_modules/simple-icons/icons" / f"{slug}.svg"
        if not svg_path.is_file():
            raise ValueError(f"Không tìm thấy simple-icons '{slug}'.")
        return f"si:{slug}"
    if low.startswith("logo:"):
        name = low[5:]
        data = _iconify_logos_data()
        icons = data.get("icons", {})
        aliases = data.get("aliases", {})
        if name not in icons and name not in aliases:
            raise ValueError(f"Không tìm thấy @iconify-json/logos '{name}'.")
        return f"logo:{name}"
    if low.startswith("domain:"):
        host = low[7:].strip("/")
        if not DOMAIN_RE.fullmatch(host):
            raise ValueError(f"Tên miền favicon không hợp lệ: {icon}.")
        return f"domain:{host}"
    if DOMAIN_RE.fullmatch(low):
        return f"domain:{low}"
    if len(s) == 2 and low in FLAG_CODES:
        return f"flag:{low}"
    if len(s) == 2 and all(0x1F1E6 <= ord(ch) <= 0x1F1FF for ch in s):
        code = "".join(chr(ord(ch) - 0x1F1E6 + 97) for ch in s)
        return f"flag:{code}" if code in FLAG_CODES else f"emoji:{s}"
    if (ASSETS_DIR / "browser-logos" / f"{s}.png").is_file():
        return f"browser:{s}"
    for ext in (".png", ".svg"):
        if (ASSETS_DIR / "icons" / f"{s}{ext}").is_file():
            return f"asset:{s}{ext}"
    if s and len(s) <= 8 and all(ord(ch) > 127 or ch in "\u200d\ufe0f" for ch in s):
        return f"emoji:{s}"
    raise ValueError(f"Không tìm thấy icon {icon}.")


async def _build_icon_sources(series_list: list["Series"]) -> dict[str, str]:
    """Tạo sẵn data-URI hoặc đường dẫn cục bộ cho simple-icons, @iconify-json/logos và Google S2 favicon."""
    sources: dict[str, str] = {}
    domains: dict[str, list[str]] = {}
    for s in series_list:
        if not s.icon:
            continue
        kind = _resolve_icon_kind(s.icon)
        if kind.startswith("si:"):
            slug = kind[3:]
            svg_path = BASE_DIR / "frontend/node_modules/simple-icons/icons" / f"{slug}.svg"
            hex_color = _simple_icons_meta().get(slug, "181818")
            raw_svg = svg_path.read_text(encoding="utf-8")
            colored = raw_svg.replace("<svg ", f'<svg fill="#{hex_color}" ', 1)
            sources[s.name] = _svg_data_uri(colored)
        elif kind.startswith("logo:"):
            name = kind[5:]
            data = _iconify_logos_data()
            icons = data.get("icons", {})
            aliases = data.get("aliases", {})
            if name not in icons and name in aliases:
                name = aliases[name].get("parent", name)
            entry = icons[name]
            w = entry.get("width", data.get("width", 256))
            h = entry.get("height", data.get("height", 256))
            svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">{entry["body"]}</svg>'
            sources[s.name] = _svg_data_uri(svg)
        elif kind.startswith("domain:"):
            domains.setdefault(kind[7:], []).append(s.name)
        elif kind.startswith("browser:"):
            sources[s.name] = f"../assets/browser-logos/{kind[8:]}.png"
        elif kind.startswith("asset:"):
            sources[s.name] = f"../assets/icons/{kind[6:]}"

    if domains:
        async with httpx.AsyncClient(follow_redirects=True, timeout=15) as client:
            for host, names in domains.items():
                url = f"https://www.google.com/s2/favicons?domain={host}&sz=128"
                res = await client.get(url)
                res.raise_for_status()
                mime = res.headers.get("content-type", "image/png").split(";")[0].strip()
                uri = f"data:{mime};base64," + base64.b64encode(res.content).decode("ascii")
                for n in names:
                    sources[n] = uri
    return sources


class Theme(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Để None để tự lấy theo style_preset; truyền hex nếu Muse muốn ghi đè riêng từng section.
    header_bg: Hex | None = None
    header_text: Hex | None = None
    header_muted: Hex | None = None
    background: Hex | None = None
    text: Hex | None = None
    accent: Hex | None = None
    muted: Hex | None = None
    grid: Hex | None = None
    footer_bg: Hex | None = None
    footer_text: Hex | None = None
    footer_muted: Hex | None = None
    label_size: int = Field(default=38, ge=22, le=55)
    bar_ratio: float = Field(default=0.78, ge=0.35, le=1)
    radius: int = Field(default=0, ge=0, le=32)


class Series(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, allow_inf_nan=False, extra="forbid")
    name: str = Field(min_length=1, max_length=24, pattern=r"^[\w .+-]+$")
    color: Hex
    values: list[float] = Field(min_length=2, max_length=200)
    icon: str | None = Field(default=None, max_length=64)


class RaceCaption(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str = Field(default="", max_length=140)
    start: float | None = Field(default=None, ge=0.0, le=180.0)
    duration: float | None = Field(default=None, gt=0.0, le=180.0)
    end: float | None = Field(default=None, gt=0.0, le=180.0)


class DataStory(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=70)
    scope: str = Field(default="", max_length=65)
    subtitle: str = Field(default="", max_length=65)
    source_label: str = Field(default="", max_length=60)
    source_url: str = ""
    show_source: bool = True
    show_music: bool = False
    style_preset: Literal["modern", "classy", "playful"] = "modern"
    time_step: int | None = Field(default=None, ge=1, le=1000)
    data_mode: Literal["percent", "absolute"] = "percent"
    unit: str = Field(default="", max_length=24)
    top_n: int = Field(default=20, ge=1, le=24)
    scale_mode: Literal["auto", "fixed"] = "auto"
    decimals: int | None = Field(default=None, ge=0, le=4)
    compact: bool = False
    show_grid: bool = True
    show_rank: bool = False
    show_icons: bool = True
    show_values: bool = True
    highlight: list[str] = Field(default_factory=list)
    theme: Theme = Field(default_factory=Theme)
    date_labels: dict[str, str] = Field(default_factory=dict)
    period_seconds: list[float] | None = None
    transition_fraction: float = Field(default=1.0, ge=0.15, le=1)
    hold_end: float = Field(default=1.0, ge=0, le=15)
    periods: list[str] = Field(min_length=2, max_length=200)
    series: list[Series] = Field(min_length=2, max_length=100)
    duration: float = Field(default=18, ge=4, le=180)
    notes: dict[str, str] = Field(default_factory=dict)
    note_min_seconds: float = Field(default=2.5, ge=0.0, le=30.0)
    captions: list[RaceCaption] = Field(default_factory=list, max_length=200)

    def resolved_theme(self) -> dict:
        base = dict(RACE_STYLE_PRESETS[self.style_preset])
        raw = self.theme.model_dump()
        for k, v in raw.items():
            if v is not None:
                base[k] = v
        return base

    def segment_schedule(self) -> tuple[list[float], list[float]]:
        """Tính mốc bắt đầu và thời lượng (giây) của từng đoạn giữa các periods."""
        n_segs = len(self.periods) - 1
        active_dur = max(0.2, self.duration - self.hold_end)
        if self.period_seconds:
            weights = self.period_seconds[1:]
            scale = active_dur / sum(weights)
            seg_lengths = [w * scale for w in weights]
        else:
            seg_lengths = [active_dur / n_segs] * n_segs
        seg_starts = [0.0]
        for length in seg_lengths:
            seg_starts.append(seg_starts[-1] + length)
        return seg_starts, seg_lengths

    def resolve_captions(
        self,
        seg_starts: list[float] | None = None,
        seg_lengths: list[float] | None = None,
    ) -> list[dict]:
        """Chuẩn hóa lịch hiển thị bình luận độc lập theo giây (ưu tiên captions, sau đó notes + note_min_seconds)."""
        if self.captions:
            out: list[dict] = []
            cursor = 0.0
            for idx, cap in enumerate(self.captions):
                start = cursor if cap.start is None else cap.start
                if cap.duration is not None:
                    end = min(self.duration, start + cap.duration)
                elif cap.end is not None:
                    end = min(self.duration, cap.end)
                elif idx + 1 < len(self.captions) and self.captions[idx + 1].start is not None:
                    end = min(self.duration, self.captions[idx + 1].start)
                else:
                    end = self.duration
                cursor = end
                if cap.text and end > start + 1e-6:
                    out.append({"start": round(start, 4), "end": round(end, 4), "text": cap.text})
            return out

        if not self.notes:
            return []

        if seg_starts is None or seg_lengths is None:
            seg_starts, seg_lengths = self.segment_schedule()

        events: list[tuple[float, str]] = []
        for idx, period in enumerate(self.periods):
            if period not in self.notes:
                continue
            text = self.notes[period].strip()
            trigger = 0.0 if idx == 0 else seg_starts[idx - 1] + 0.5 * seg_lengths[idx - 1] * self.transition_fraction
            if events and events[-1][1] and self.note_min_seconds > 0:
                start = max(trigger, events[-1][0] + self.note_min_seconds)
            else:
                start = trigger
            if start >= self.duration - 1e-6:
                break
            events.append((start, text))

        out = []
        for idx, (start, text) in enumerate(events):
            end = events[idx + 1][0] if idx + 1 < len(events) else self.duration
            if text and end > start + 1e-6:
                out.append({"start": round(start, 4), "end": round(end, 4), "text": text})
        return out

    @model_validator(mode="after")
    def validate_story(self):
        # Giữ subtitle/scope tương thích ngược nhưng không bắt buộc và không hiển thị lên video.
        header_sub = (self.subtitle or self.scope).strip()
        self.subtitle = header_sub
        self.scope = header_sub
        # Tắt vĩnh viễn dòng credit nhạc trên khung hình video (vẫn giữ music_credit trong manifest/caption).
        self.show_music = False
        if self.show_source and not self.source_label:
            raise ValueError("Cần source_label khi show_source=true (hoặc đặt show_source=false).")
        if self.decimals is None:
            self.decimals = 1 if self.data_mode == "percent" else 0
        dates = []
        for period in self.periods:
            fmt = {4: "%Y", 7: "%Y-%m", 10: "%Y-%m-%d"}.get(len(period))
            if not fmt:
                raise ValueError("periods cần YYYY, YYYY-MM hoặc YYYY-MM-DD.")
            dates.append(datetime.strptime(period, fmt))
        if self.data_mode == "percent":
            if self.unit not in {"", "%"}:
                raise ValueError("Chọn absolute để dùng đơn vị khác %.")
            self.unit = "%"
        elif self.unit == "%":
            raise ValueError("Chọn percent để dùng %.")
        if self.period_seconds is not None:
            if len(self.period_seconds) != len(dates) or any(not 0.2 <= n <= 60 for n in self.period_seconds):
                raise ValueError("period_seconds cần 0,2–60 giây cho mỗi mốc.")
            self.duration = sum(self.period_seconds) + self.hold_end
        if (
            not 4 <= self.duration <= 180
            or dates != sorted(set(dates))
            or self.duration - self.hold_end < len(dates) * 0.2
        ):
            raise ValueError("Các mốc phải tăng dần và có đủ thời gian hiển thị.")
        if not (self.notes.keys() | self.date_labels.keys()) <= set(self.periods):
            raise ValueError("Mốc của notes phải nằm trong periods.")
        if self.captions:
            cursor = 0.0
            for idx, cap in enumerate(self.captions):
                if cap.duration is not None and cap.end is not None:
                    raise ValueError("Mỗi mục captions chỉ chọn một trong hai: duration hoặc end.")
                start = cursor if cap.start is None else cap.start
                if start < cursor - 1e-6:
                    raise ValueError("captions phải tăng dần theo thời gian và không chồng lấn nhau.")
                if start >= self.duration - 1e-6:
                    raise ValueError("captions[].start phải nhỏ hơn tổng thời lượng duration.")
                if cap.duration is not None:
                    end = min(self.duration, start + cap.duration)
                elif cap.end is not None:
                    end = min(self.duration, cap.end)
                elif idx + 1 < len(self.captions) and self.captions[idx + 1].start is not None:
                    end = min(self.duration, self.captions[idx + 1].start)
                elif idx + 1 == len(self.captions):
                    end = self.duration
                else:
                    raise ValueError("captions nối tiếp cần truyền duration hoặc end (hoặc đặt start cho mục kế tiếp).")
                if end <= start + 1e-6:
                    raise ValueError("Mỗi mục captions cần có end > start.")
                cursor = end
        if len({s.name for s in self.series}) != len(self.series):
            raise ValueError("Tên các chuỗi dữ liệu phải khác nhau.")
        if not set(self.highlight) <= {s.name for s in self.series}:
            raise ValueError("highlight phải khớp tên trong series.")
        for s in self.series:
            if len(s.values) != len(dates) or any(x < 0 or x > 1e15 for x in s.values):
                raise ValueError(f"{s.name} cần một số không âm cho mỗi mốc.")
            if self.unit == "%" and max(s.values) > 100:
                raise ValueError(f"{s.name} vượt 100%.")
            if s.icon:
                _resolve_icon_kind(s.icon)
        return self


def story_encoder(
    cfg: RenderConfig,
    job_id: str,
    frames: int,
    effects: Path | None = None,
    default_group: str = "cinematic",
):
    """JPEG stream to vertical MP4 with mood-grouped CC BY 4.0 score and optional timed cues."""
    work = JOBS_DIR / job_id
    work.mkdir(parents=True, exist_ok=True)
    video = OUTPUTS_DIR / f"su_studio_{job_id}.mp4"
    track, credit = None, ""
    if cfg.bgm_enabled and cfg.bgm_volume:
        key = cfg.bgm_file or default_group
        if key in BGM_GROUPS:
            key = random.choice(list(BGM_GROUPS[key]))
        if key in SCORES:
            folder = SCORE_DIR[key]
            track = ASSETS_DIR / "bgm" / folder / f"{key}.mp3"
            credit = (
                f"{SCORES[key]} — Kevin MacLeod (incompetech.com) · CC BY 4.0 "
                "https://creativecommons.org/licenses/by/4.0/ · Trích đoạn, chỉnh âm lượng"
            )
        else:
            track = _pick_bgm_track(cfg, include_social=False)
            if not track or key not in (track.stem, track.name):
                raise ValueError(f"Không có bgm_track {key} trong kho.")
    cmd = [
        FFMPEG_BIN,
        "-v",
        "error",
        "-y",
        "-f",
        "image2pipe",
        "-framerate",
        str(FPS),
        "-vcodec",
        "mjpeg",
        "-i",
        "pipe:0",
    ]
    if cfg.bgm_enabled and cfg.bgm_volume:
        wav = work / "music.wav"
        if not track or not _extract_standard_wav(
            track,
            wav,
            bgm_total_dur=frames / FPS,
            bgm_start_sec=cfg.bgm_start_sec,
            bgm_fade_in_sec=cfg.bgm_fade_in_sec,
            bgm_fade_out_sec=cfg.bgm_fade_out_sec,
        ):
            raise ValueError("Không đọc được nhạc nền cho video.")
        cmd += ["-i", str(wav)]
    if effects:
        cmd += ["-i", str(effects)]
    if track and effects:
        cmd += ["-filter_complex", f"[1:a]volume={cfg.bgm_volume}[bg];[bg][2:a]amix=inputs=2:normalize=0"]
    elif track:
        cmd += ["-af", f"volume={cfg.bgm_volume}"]
    if track or effects:
        cmd += ["-c:a", "aac", "-b:a", "192k"]
    cmd += [
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(work / "story.mp4"),
    ]
    return work, video, track, credit, cmd


async def render_data_story(payload: dict, cfg: RenderConfig, job_id: str, progress_cb) -> tuple[Path, dict]:
    story = DataStory.model_validate(payload)
    if not (BASE_DIR / "frontend/node_modules/racing-bars/racing-bars.umd.js").exists():
        raise ValueError("Cài RacingBars bằng npm ci --prefix frontend.")
    icon_sources = await _build_icon_sources(story.series) if story.show_icons else {}
    frames = round(story.duration * FPS)
    work, video, track, credit, cmd = story_encoder(cfg, job_id, frames, default_group="cinematic")
    story_data = story.model_dump()
    story_data["theme"] = story.resolved_theme()
    story_data["icon_sources"] = icon_sources

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page(viewport={"width": 1080, "height": 1920})
        now = datetime(2025, 1, 1, tzinfo=UTC)
        await page.clock.install(time=now)
        await page.clock.pause_at(now + timedelta(seconds=2))
        await page.goto(Path(__file__).with_name("race.html").as_uri())

        n_periods = len(story.periods)
        n_segs = n_periods - 1
        active_dur = max(0.2, story.duration - story.hold_end)
        seg_starts, seg_lengths = story.segment_schedule()
        timeline = [{"period": story.periods[i], "start": round(seg_starts[i], 3)} for i in range(n_periods)]
        resolved_captions = story.resolve_captions(seg_starts, seg_lengths)
        story_data["resolved_captions"] = resolved_captions

        music_label = SCORES.get(track.stem, "") if (credit and story.show_music) else ""
        await page.evaluate("args=>mount(...args)", [story_data, 1000, music_label])
        proc = await asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.PIPE)
        try:
            await page.clock.run_for(1000)
            elapsed_ms = 1000
            seg = 0
            for f in range(frames):
                sec = f / FPS
                if sec >= active_dur or f == frames - 1:
                    seg = n_segs - 1
                    frac = 1.0
                    # Let the last D3 transition retire outgoing rows before freezing the chart.
                    target_ms = (n_segs + 1) * 1000 + 250
                else:
                    while seg < n_segs - 1 and sec >= seg_starts[seg + 1]:
                        seg += 1
                    frac = min(1.0, (sec - seg_starts[seg]) / (seg_lengths[seg] * story.transition_fraction))
                    target_ms = 1000 + seg * 1000 + round(frac * 999)
                if target_ms > elapsed_ms:
                    await page.clock.run_for(target_ms - elapsed_ms)
                    elapsed_ms = target_ms
                period_idx = await page.evaluate(
                    "args=>frame(...args)", [f, frames - 1, seg, frac, seg_lengths[seg] * story.transition_fraction, sec]
                )
                proc.stdin.write(await page.screenshot(type="jpeg", quality=94))
                await proc.stdin.drain()
                if f % FPS == 0:
                    progress_cb(5 + int(f / frames * 90), "RacingBars · " + story.periods[period_idx])
        finally:
            proc.stdin.close()
            await proc.wait()
            await browser.close()
    if proc.returncode or len(timeline) != len(story.periods):
        raise RuntimeError("Không xuất đủ mốc của bar chart race.")
    (work / "story.mp4").replace(video)
    return video, {
        "job_id": job_id,
        "mode": "data_story",
        "source": "data_story",
        "action": "auto_produce",
        **story.model_dump(),
        "theme": story.resolved_theme(),
        "engine": "racing-bars",
        "timeline": timeline,
        "caption_timeline": resolved_captions,
        "bgm_track": track.stem if track else None,
        "bgm_volume": cfg.bgm_volume,
        "bgm_start_sec": cfg.bgm_start_sec,
        "bgm_fade_in_sec": cfg.bgm_fade_in_sec,
        "bgm_fade_out_sec": cfg.bgm_fade_out_sec,
        "music_credit": credit,
        "caption": (payload.get("custom_caption") or story.title) + ("\n" + credit if credit else ""),
    }
