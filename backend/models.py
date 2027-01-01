"""Các schema dữ liệu Pydantic cho Su Studio (Máy render headless thuần túy cho Muse AI)."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


EmotionType = Literal[
    "laugh",
    "happy",
    "sad",
    "confused",
    "angry",
    "shock",
    "sarcasm",
    "cringe",
    "approve",
    "fear",
]

VoiceModeType = Literal[
    "mix_rule",          # Mix random có quy luật trên đủ 6 giọng (hoặc tập allowed_voices)
    "nam_hong_bien",     # Toàn bộ dùng Thanh Niên Hóng Biến
    "nu_ke_chuyen",      # Toàn bộ dùng Chị Đẹp Kể Phốt
    "chi_google",        # Toàn bộ dùng Chị Google Vô Tri (alias tương thích ngược)
    "chi_google_speed",  # Toàn bộ dùng Chị Google Vô Tri
    "ba_hang_xom",       # Toàn bộ dùng Bà Hàng Xóm Xéo Xắt
    "khua_tau_hai",      # Toàn bộ dùng Khứa Tấu Hài Nhây
    "ong_chu_tram_cam",  # Toàn bộ dùng Ông Chú Bất Lực
    "no_tts",            # Tắt giọng đọc, chỉ dùng SFX + thời gian tự đọc
]

CardCaptureMode = Literal["auto", "full", "crop"]
VideoLoopMode = Literal["off", "clean", "infinite"]
VideoLoopAudioMode = Literal["dip", "crossfade"]


class MemeChoice(BaseModel):
    """Thông tin biểu cảm và SFX được gán cho từng thẻ (chỉ dùng SFX, không chèn ảnh/video meme)."""

    enabled: bool = True
    emotion: EmotionType = "laugh"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    intensity: int = Field(default=3, ge=1, le=5)
    reason_vi: str = ""
    selected_sfx_path: Optional[str] = None
    selected_sfx_name: Optional[str] = None


class AttachedImage(BaseModel):
    """Một hình ảnh đính kèm bên trong bài viết hoặc bình luận Threads."""

    image_id: str
    image_path: str
    image_url: str
    width: int = 900
    height: int = 900
    enabled: bool = True
    duration: Optional[float] = None          # Số giây cụ thể Muse AI chỉ định (ưu tiên cao nhất)
    screentime: Literal["normal", "long"] = "normal"
    sfx: Optional[str] = None                 # SFX riêng khi bật ảnh này (tùy chọn)
    tts_text: Optional[str] = None            # Lời dub TTS tùy chọn đọc khi ảnh preview hiện lên (trống = im lặng)
    voice_id: Optional[str] = None            # Giọng đọc riêng cho ảnh preview (trống = dùng giọng của thẻ cha)
    voice_speed_sps: Optional[float] = None   # Tốc độ đọc riêng cho ảnh preview (tùy chọn)
    subtitle_text: Optional[str] = None       # Câu phụ đề riêng khi dub ảnh (trống = lấy tts_text)
    bgm_volume: Optional[float] = Field(default=None, ge=0.0, le=0.45)  # Ducking BGM riêng cho ảnh preview (trống = giữ nguyên)


class MediaSpec(BaseModel):
    """One photo or one contiguous interval from a video on this card."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)
    type: Literal["image", "video"]
    index: int = Field(default=0, ge=0)
    url: str | None = None
    play_mode: Literal["full", "clip", "skip"] = "full"
    start_time: float | None = Field(None, ge=0)
    end_time: float | None = Field(None, gt=0)
    playback_speed: float = Field(1, ge=0.5, le=2)
    original_volume: float = Field(0.85, ge=0, le=1)
    bgm_volume: float | None = Field(None, ge=0, le=0.45)
    fit: Literal["contain", "cover", "original"] = "contain"
    scale: float = Field(1, ge=0.1, le=2)
    loop: bool = False
    duration: float | None = Field(None, ge=0.1)
    transition: Literal["auto", "cut", "fade"] = "auto"
    tts_text: str | None = None
    subtitle_text: str | None = None
    voice: str | None = None
    voice_speed: str | float | None = None
    sfx: str | None = None

    @model_validator(mode="after")
    def validate_interval(self):
        if self.play_mode == "skip":
            return self
        if self.type == "image" and self.duration is not None and self.duration < 0.4:
            raise ValueError("Ảnh cần thời lượng ít nhất 0.4 giây.")
        if self.type == "image" and self.play_mode == "clip":
            raise ValueError("Chỉ video mới có khoảng cắt.")
        if self.play_mode == "clip":
            if self.start_time is None or self.end_time is None or self.end_time <= self.start_time:
                raise ValueError("clip cần 0 ≤ start_time < end_time.")
        elif self.start_time is not None or self.end_time is not None:
            raise ValueError("Dùng play_mode=clip khi chọn khoảng cắt.")
        if self.type == "video" and self.duration is not None and not self.loop:
            raise ValueError("Video dùng start_time/end_time. duration chỉ dành cho loop.")
        return self


class AttachedVideo(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    media_id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    path: str
    width: int
    height: int
    has_audio: bool
    source_duration: float
    start_time: float = Field(ge=0)
    end_time: float = Field(gt=0)
    duration: float = Field(gt=0)
    playback_speed: float = Field(ge=0.5, le=2)
    original_volume: float = Field(ge=0, le=1)
    bgm_volume: float | None = Field(None, ge=0, le=0.45)
    fit: Literal["contain", "cover", "original"]
    scale: float = Field(ge=0.1, le=2)
    loop: bool
    transition: Literal["auto", "cut", "fade"]
    tts_text: str | None = None
    subtitle_text: str | None = None
    voice_id: str | None = None
    voice_speed_sps: float | None = None
    sfx: str | None = None
    start_sec: float | None = None
    end_sec: float | None = None


class StoryCard(BaseModel):
    """Một thẻ bài viết hoặc comment trong timeline dựng video."""

    card_id: str
    role: Literal["main_post", "author_chain", "comment"]
    username: str
    display_name: str = ""
    raw_text: str
    clean_tts_text: str = ""
    subtitle_text: Optional[str] = None       # Câu phụ đề động 1 hàng do Muse AI biên tập (trống -> dùng clean_tts_text)
    show_subtitle: bool = True                # Tắt/bật phụ đề động riêng cho thẻ này
    subtitle_active_color: Optional[str] = None  # Ghi đè màu chữ nhảy bounce riêng cho thẻ này (hex)
    likes_str: str = ""
    likes_count: int = 0
    permalink: str = ""
    image_path: str = ""                      # Đường dẫn PNG của thẻ
    image_url: str = ""                       # URL ảnh (/media/...)
    image_width: int = 940
    image_height: int = 360
    card_mode: Optional[CardCaptureMode] = None  # auto (trọn bài, chỉ cắt lửng trước preview) | full | crop
    screenshot_source: Literal["threads_dom", "reddit_dom", "reddit_screenshot"] = "threads_dom"
    display_text: str = ""
    text_mode: str = ""
    subreddit: str = ""
    attached_images: list[AttachedImage] = Field(default_factory=list)
    media: list[AttachedVideo | AttachedImage] | None = None
    show_images: bool = True
    image_screentime: Literal["normal", "long"] = "normal"
    image_duration: Optional[float] = None    # Số giây cụ thể Muse muốn ảnh đính kèm của thẻ hiện
    image_bgm_volume: Optional[float] = Field(default=None, ge=0.0, le=0.45)  # Mức ducking BGM cho cả chuỗi ảnh preview của thẻ (trống = không ducking)
    enabled: bool = True
    voice_id: str = "nam_hong_bien"
    voice_label: str = "Thanh Niên Hóng Biến"
    voice_speed_sps: Optional[float] = None   # Ghi đè tốc độ đọc riêng cho thẻ này (tùy chọn)
    emotion: EmotionType = "laugh"
    sfx: Optional[str] = None                 # SFX Muse AI chọn cho thẻ này (có thể trống)
    sfx_volume: Optional[float] = None        # Ghi đè âm lượng SFX riêng cho thẻ này (tùy chọn)
    pause_after: Optional[float] = None       # Khoảng nghỉ tùy chỉnh sau thẻ (giây)
    min_duration: Optional[float] = None      # Thời lượng hiển thị tối thiểu của thẻ (giây)
    audio_path: Optional[str] = None
    audio_url: Optional[str] = None
    audio_duration: float = 0.0
    transition_sfx: str = ""
    start_sec: Optional[float] = None
    end_sec: Optional[float] = None
    rendered_sfx_name: Optional[str] = None
    overrides_applied: list[str] = Field(default_factory=list)
    meme: MemeChoice = Field(default_factory=MemeChoice)


class RenderConfig(BaseModel):
    """Cấu hình dựng video 9:16 (cho phép Muse AI can thiệp sâu mọi thông số)."""

    bg_category: str = "random"               # random | saigon_street | hanoi_street | vn_nature
    bg_file: Optional[str] = None             # Đường dẫn tương đối hoặc tên file cụ thể
    bg_fit_mode: Literal["cover_9_16"] = "cover_9_16"
    bg_zoom: float = Field(default=1.0, ge=1.0, le=1.6)
    bg_speed: float = Field(default=1.0, ge=0.8, le=2.0)
    bg_dim: float = Field(default=0.24, ge=0.0, le=0.85)
    transition: Literal["card_stack", "cut"] = "card_stack"
    transition_duration: float = Field(default=0.42, ge=0.18, le=0.90)
    card_mode: CardCaptureMode = "auto"       # auto (full trọn bài, chỉ cắt lửng trước preview) | full | crop
    video_loop: VideoLoopMode = "off"         # off | clean (đầu 1 thẻ OP, cuối OP stack lên card cuối & thẻ cũ tan) | infinite (stack 3 lớp vô tận)
    video_loop_audio: VideoLoopAudioMode = "dip"  # dip (tự rút fade 0.65s/0.35s chống đá beat) | crossfade (nối mượt BGM 0.9s không hạ tiếng)
    skip_author_chain: bool = False
    voice_mode: VoiceModeType = "mix_rule"
    allowed_voices: list[str] = Field(default_factory=list)
    op_voice: Optional[str] = None
    speech_sps: float = Field(default=5.4, ge=0.0, le=11.0)  # Mặc định 1.2x (5.4 âm tiết/s)
    show_post_images: bool = True
    post_image_duration: float = Field(default=2.0, ge=0.5, le=15.0)
    post_image_long_duration: float = Field(default=4.0, ge=1.0, le=20.0)
    post_image_sfx: str = "none"
    card_y_offset: int = Field(default=460, ge=160, le=780)
    use_bg_audio: bool = False
    sfx_volume: float = Field(default=1.0, ge=0.0, le=1.5)
    tts_volume: float = Field(default=1.0, ge=0.0, le=1.5)
    bgm_enabled: bool = True
    bgm_file: Optional[str] = None
    bgm_volume: float = Field(default=0.11, ge=0.0, le=0.45)
    bgm_start_sec: float = Field(default=0.0, ge=0.0, le=300.0)
    bgm_fade_in_sec: float = Field(default=0.8, ge=0.0, le=10.0)
    bgm_fade_out_sec: float = Field(default=2.0, ge=0.0, le=10.0)
    subtitle_enabled: bool = True
    subtitle_palette: str = "auto"            # auto (nhận diện màu nền WCAG+Hue) hoặc tên preset bảng màu
    subtitle_base_color: Optional[str] = None
    subtitle_active_color: Optional[str] = None
    subtitle_stroke_color: Optional[str] = None
    subtitle_font_size: int = Field(default=74, ge=46, le=104)
    subtitle_y: int = Field(default=1520, ge=1220, le=1720)
    subtitle_max_words: int = Field(default=4, ge=2, le=6)
    subtitle_bounce_scale: float = Field(default=1.22, ge=1.05, le=1.35)

    @field_validator("video_loop", mode="before")
    @classmethod
    def _coerce_video_loop(cls, v: Any) -> str:
        if v is None or v is False:
            return "off"
        if v is True:
            return "clean"
        s = str(v).strip().lower()
        if s in {"", "0", "false", "no", "off", "none", "tat"}:
            return "off"
        if s in {"infinite", "stack", "carousel", "full_stack", "3_layers"}:
            return "infinite"
        if s in {"1", "true", "yes", "on", "bat", "clean", "bg", "card_stack"}:
            return "clean"
        return "off"

    @field_validator("video_loop_audio", mode="before")
    @classmethod
    def _coerce_video_loop_audio(cls, v: Any) -> str:
        if v is None:
            return "dip"
        s = str(v).strip().lower()
        if s in {"crossfade", "seamless", "xfade", "blend", "continuous"}:
            return "crossfade"
        return "dip"


class StoryboardProject(BaseModel):
    """Dự án dựng video từ bài đăng."""

    job_id: str
    source_url: str
    op_username: str
    op_gender_guess: Literal["male", "female", "neutral"] = "neutral"
    cards: list[StoryCard] = Field(default_factory=list)
    reserve_cards: list[StoryCard] = Field(default_factory=list)
    deleted_comment_keys: list[str] = Field(default_factory=list)
    render_config: RenderConfig = Field(default_factory=RenderConfig)
    output_video_path: Optional[str] = None
    output_video_url: Optional[str] = None
    subtitle_palette_report: Optional[dict[str, Any]] = None
    skipped_short_bgm_ducks: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str = ""


class ScrapeRequest(BaseModel):
    """Yêu cầu quét link Meta Threads."""

    url: str
    max_comments: int = Field(default=30, ge=1, le=100)
    voice_mode: VoiceModeType = "mix_rule"
    comment_usernames: Optional[str | list[str]] = None
    skip_author_chain: bool = False


class PreviewVoiceRequest(BaseModel):
    """Yêu cầu tạo âm thanh nghe thử cho 1 thẻ."""

    text: str
    voice_id: str
    voice_mode: VoiceModeType = "mix_rule"
    emotion: EmotionType = "laugh"
    speech_sps: float = Field(default=5.4, ge=0.0, le=11.0)


class YoutubeBgmRequest(BaseModel):
    """Yêu cầu tìm & tải 1 bản nhạc nền về kho BGM."""

    query: str
    title_hint: Optional[str] = None


class TelegramConfigRequest(BaseModel):
    """Cấu hình Telegram Bot Token & Chat ID."""

    bot_token: str = ""
    chat_id: str = ""


class SendOutputTelegramRequest(BaseModel):
    """Yêu cầu gửi 1 video đã xuất kèm caption lên Telegram."""

    filename: str
    job_id: Optional[str] = None
    caption: Optional[str] = None


class BackgroundDownloadRequest(BaseModel):
    """Yêu cầu tải video nền khung cảnh Việt Nam qua yt-dlp."""

    url: str
    category: Literal["saigon_street", "hanoi_street", "vn_nature"] = "saigon_street"
    start_time: Optional[str] = None
    end_time: Optional[str] = None


class MyinstantsImportRequest(BaseModel):
    """Yêu cầu tải âm thanh SFX từ Myinstants về kho."""

    mp3_url: str
    title: str
    target_type: Literal["sfx_transition", "sfx_meme"] = "sfx_meme"
    emotion: Optional[EmotionType] = None
