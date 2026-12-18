"""Render RacingBars under a frame-stepped Playwright clock, with Su Studio's BGM."""

import asyncio
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from playwright.async_api import async_playwright
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import ASSETS_DIR, BASE_DIR, FFMPEG_BIN, JOBS_DIR, OUTPUTS_DIR
from .models import RenderConfig
from .renderer import _extract_standard_wav, _pick_bgm_track

FPS = 30
SCORES = {"impact_prelude": "Impact Prelude", "interloper": "Interloper", "five_armies": "Five Armies"}
Hex = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class Theme(BaseModel):
    model_config = ConfigDict(extra="forbid")
    background: Hex = "#F8F8F5"
    text: Hex = "#121E35"
    accent: Hex = "#214BD3"
    muted: Hex = "#586986"
    grid: Hex = "#D7DDEB"
    label_size: int = Field(default=38, ge=22, le=55)
    bar_ratio: float = Field(default=0.76, ge=0.35, le=1)
    radius: int = Field(default=12, ge=0, le=32)


class Series(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, allow_inf_nan=False, extra="forbid")
    name: str = Field(min_length=1, max_length=20, pattern=r"^[\w .+-]+$")
    color: Hex
    values: list[float] = Field(min_length=2, max_length=200)
    icon: str | None = Field(default=None, pattern=r"^[\w-]+$")


class DataStory(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=60)
    scope: str = Field(min_length=1, max_length=45)
    source_label: str = Field(min_length=1, max_length=52)
    source_url: str = ""
    data_mode: Literal["percent", "absolute"] = "percent"
    unit: str = Field(default="", max_length=24)
    top_n: int = Field(default=20, ge=1, le=24)
    scale_mode: Literal["auto", "fixed"] = "auto"
    decimals: int = Field(default=1, ge=0, le=4)
    compact: bool = True
    show_grid: bool = True
    show_rank: bool = False
    show_icons: bool = True
    show_values: bool = True
    highlight: list[str] = Field(default_factory=list)
    theme: Theme = Field(default_factory=Theme)
    date_labels: dict[str, str] = Field(default_factory=dict)
    period_seconds: list[float] | None = None
    transition_fraction: float = Field(default=0.56, ge=0.15, le=1)
    hold_end: float = Field(default=0.75, ge=0, le=15)
    periods: list[str] = Field(min_length=2, max_length=200)
    series: list[Series] = Field(min_length=2, max_length=100)
    duration: float = Field(default=18, ge=4, le=180)
    notes: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_story(self):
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
        if len({s.name for s in self.series}) != len(self.series):
            raise ValueError("Tên các chuỗi dữ liệu phải khác nhau.")
        if not set(self.highlight) <= {s.name for s in self.series}:
            raise ValueError("highlight phải khớp tên trong series.")
        for s in self.series:
            if len(s.values) != len(dates) or any(x < 0 or x > 1e15 for x in s.values):
                raise ValueError(f"{s.name} cần một số không âm cho mỗi mốc.")
            if self.unit == "%" and max(s.values) > 100:
                raise ValueError(f"{s.name} vượt 100%.")
            if s.icon and not (ASSETS_DIR / "browser-logos" / f"{s.icon}.png").is_file():
                raise ValueError(f"Không tìm thấy icon {s.icon}.")
        return self


def story_encoder(cfg: RenderConfig, job_id: str, frames: int, effects: Path | None = None):
    """JPEG stream to vertical MP4 with the shared score and optional timed cues."""
    work = JOBS_DIR / job_id
    work.mkdir(parents=True, exist_ok=True)
    video = OUTPUTS_DIR / f"su_studio_{job_id}.mp4"
    track, credit = None, ""
    if cfg.bgm_enabled and cfg.bgm_volume:
        key = cfg.bgm_file or "cinematic"
        if key == "cinematic":
            key = random.choice(list(SCORES))
        if key in SCORES:
            track = ASSETS_DIR / "bgm" / "cinematic" / f"{key}.mp3"
            credit = (
                f"{SCORES[key]} — Kevin MacLeod (incompetech.com) · CC BY 4.0 "
                "https://creativecommons.org/licenses/by/4.0/ · Trích đoạn, chỉnh âm lượng"
            )
        else:
            track = _pick_bgm_track(cfg)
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
    frames = round(story.duration * FPS)
    work, video, track, credit, cmd = story_encoder(cfg, job_id, frames)
    timeline = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page(viewport={"width": 1080, "height": 1920})
        now = datetime(2025, 1, 1, tzinfo=UTC)
        await page.clock.install(time=now)
        await page.clock.pause_at(now + timedelta(seconds=2))
        await page.goto(Path(__file__).with_name("race.html").as_uri())
        # Drive the library's own D3 clock. Each virtual second is one race interval.
        lengths = story.period_seconds or [(story.duration - story.hold_end) / len(story.periods)] * len(
            story.periods
        )
        await page.evaluate(
            "args=>mount(...args)", [story.model_dump(), 1000, SCORES.get(track.stem, "") if credit else ""]
        )
        proc = await asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.PIPE)
        try:
            await page.clock.run_for(32)
            elapsed = idx = 0
            start = 0.0
            for f in range(frames):
                while idx < len(lengths) - 1 and f / FPS >= start + lengths[idx]:
                    start += lengths[idx]
                    idx += 1
                fraction = min(1, (f / FPS - start) / (lengths[idx] * story.transition_fraction))
                # Leave the last frame of this tick on screen until the next period.
                ms = 1000 * idx + round(966 * fraction)
                if ms > elapsed:
                    await page.clock.run_for(ms - elapsed)
                elapsed = ms
                period = await page.evaluate("args=>frame(...args)", [f, frames - 1])
                if len(timeline) <= period:
                    timeline.append({"period": story.periods[period], "start": f / FPS})
                proc.stdin.write(await page.screenshot(type="jpeg", quality=94))
                await proc.stdin.drain()
                if f % FPS == 0:
                    progress_cb(5 + int(f / frames * 90), "RacingBars · " + story.periods[period])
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
        "engine": "racing-bars",
        "timeline": timeline,
        "bgm_track": track.stem if track else None,
        "bgm_volume": cfg.bgm_volume,
        "bgm_start_sec": cfg.bgm_start_sec,
        "bgm_fade_out_sec": cfg.bgm_fade_out_sec,
        "music_credit": credit,
        "caption": (payload.get("custom_caption") or story.title) + ("\n" + credit if credit else ""),
    }
