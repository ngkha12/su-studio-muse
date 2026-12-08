"""Các schema dữ liệu Pydantic cho Su Studio."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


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
    "gemini_tts",        # Toàn bộ dùng Gemini 2.5 Flash TTS theo cảm xúc
    "gemini_cam_xuc",    # Alias đồng nhất với catalog voice_id
    "no_tts",            # Tắt giọng đọc, chỉ dùng SFX + thời gian tự đọc
]


class MemeChoice(BaseModel):
    """Thông tin meme và SFX được gán theo biểu cảm từng câu."""

    enabled: bool = True
    emotion: EmotionType = "laugh"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    intensity: int = Field(default=3, ge=1, le=5)
    reason_vi: str = ""
    meme_path: Optional[str] = None      # Đường dẫn tương đối từ thư mục gốc dự án
    meme_url: Optional[str] = None       # URL hiển thị trên giao diện (/media/...)
    meme_kind: Optional[str] = None      # video | image | audio
    meme_name: Optional[str] = None
    fallback_sfx_path: Optional[str] = None  # SFX meme đi kèm nếu meme là ảnh tĩnh hoặc video không tiếng
    selected_sfx_path: Optional[str] = None  # SFX chính thức sau câu (Vine Boom hoặc biểu cảm tin cậy cao)
    selected_sfx_name: Optional[str] = None
    rendered: bool = False
    skip_reason: Optional[str] = None
    start_sec: Optional[float] = None
    end_sec: Optional[float] = None
    rendered_audio_source: Optional[str] = None


class AttachedImage(BaseModel):
    """Một hình ảnh đính kèm bên trong bài viết hoặc bình luận Threads."""

    image_id: str
    image_path: str
    image_url: str
    width: int = 900
    height: int = 900
    enabled: bool = True
    duration: Optional[float] = None


class StoryCard(BaseModel):
    """Một thẻ bài viết hoặc comment trong timeline dựng video."""

    card_id: str
    role: Literal["main_post", "author_chain", "comment"]
    username: str
    display_name: str = ""
    raw_text: str
    clean_tts_text: str = ""
    likes_str: str = ""
    permalink: str = ""
    image_path: str = ""                 # Đường dẫn ảnh PNG trên ổ đĩa
    image_url: str = ""                  # URL ảnh (/media/...)
    image_width: int = 940
    image_height: int = 360
    attached_images: list[AttachedImage] = Field(default_factory=list)
    enabled: bool = True
    voice_id: str = "nam_hong_bien"
    voice_label: str = "Thanh Niên Hóng Biến"
    audio_path: Optional[str] = None
    audio_url: Optional[str] = None
    audio_duration: float = 0.0
    transition_sfx: str = "auto_boom"
    start_sec: Optional[float] = None
    end_sec: Optional[float] = None
    rendered_sfx_name: Optional[str] = None
    gemini_emotion_guess: Optional[str] = None
    overrides_applied: list[str] = Field(default_factory=list)
    meme: MemeChoice = Field(default_factory=MemeChoice)


class RenderConfig(BaseModel):
    """Cấu hình dựng video 9:16."""

    bg_category: str = "random"          # random | subway | minecraft | slime | carpet
    bg_file: Optional[str] = None        # Đường dẫn tương đối nếu chọn file cụ thể
    bg_fit_mode: Literal["cover_9_16", "fit_16_9"] = "cover_9_16"
    bg_zoom: float = Field(default=1.0, ge=1.0, le=1.6)
    bg_speed: float = Field(default=1.25, ge=1.0, le=2.0)
    bg_dim: float = Field(default=0.38, ge=0.0, le=0.85)
    voice_mode: VoiceModeType = "mix_rule"
    allowed_voices: list[str] = Field(default_factory=list)
    op_voice: Optional[str] = None
    speech_sps: float = Field(default=4.5, ge=0.0, le=11.0)
    meme_duration_limit: float = Field(default=1.4, ge=0.6, le=5.0)
    show_post_images: bool = True
    post_image_duration: float = Field(default=1.6, ge=0.8, le=4.0)
    post_image_sfx: str = "auto_boom"
    card_y_offset: int = Field(default=340, ge=140, le=750)
    use_bg_audio: bool = False           # Nền gameplay tắt tiếng gốc để khỏi dính bản quyền
    sfx_confidence_threshold: float = Field(default=0.80, ge=0.50, le=0.98)
    sfx_volume: float = Field(default=0.60, ge=0.0, le=1.0)
    meme_volume: float = Field(default=0.95, ge=0.0, le=1.0)
    tts_volume: float = Field(default=1.0, ge=0.0, le=1.5)
    bgm_enabled: bool = True
    bgm_file: Optional[str] = None
    bgm_volume: float = Field(default=0.09, ge=0.0, le=0.45)


class StoryboardProject(BaseModel):
    """Toàn bộ dự án dựng video cho 1 bài viết Threads."""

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
    created_at: str = ""


class ScrapeRequest(BaseModel):
    """Yêu cầu quét link Meta Threads."""

    url: str
    max_comments: int = Field(default=6, ge=1, le=15)
    voice_mode: VoiceModeType = "mix_rule"
    comment_usernames: Optional[str | list[str]] = None


class RedrawCardRequest(BaseModel):
    """Yêu cầu cập nhật nội dung và vẽ lại ảnh thẻ Dark Mode."""

    text: str
    username: Optional[str] = None
    likes_str: Optional[str] = None


class PreviewVoiceRequest(BaseModel):
    """Yêu cầu tạo âm thanh nghe thử cho 1 thẻ."""

    text: str
    voice_id: str
    voice_mode: VoiceModeType = "mix_rule"
    emotion: EmotionType = "laugh"
    speech_sps: float = Field(default=4.5, ge=0.0, le=11.0)


class YoutubeShortMemeRequest(BaseModel):
    """Yêu cầu tìm & tải nhanh 1 clip meme viral ngắn từ YouTube về kho cảm xúc."""

    query: str
    emotion: EmotionType = "laugh"
    max_clip_dur: float = Field(default=2.0, ge=0.8, le=5.0)


class YoutubeBgmRequest(BaseModel):
    """Yêu cầu tìm & tải 1 bản nhạc nền từ YouTube về kho BGM."""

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
    """Yêu cầu tải video nền qua yt-dlp."""

    url: str
    category: Literal["subway", "minecraft", "slime", "carpet"] = "subway"
    start_time: Optional[str] = None
    end_time: Optional[str] = None


class SplitMemePackRequest(BaseModel):
    """Yêu cầu tách video tổng hợp meme thành nhiều clip lẻ."""

    url: str
    min_dur: float = Field(default=1.0, ge=0.5, le=4.0)
    max_dur: float = Field(default=5.0, ge=2.0, le=10.0)
    scene_threshold: float = Field(default=0.32, ge=0.15, le=0.7)


class AssignUntaggedMemeRequest(BaseModel):
    """Yêu cầu phân loại 1 clip vừa tách vào thư mục cảm xúc."""

    filename: str
    emotion: EmotionType


class MyinstantsImportRequest(BaseModel):
    """Yêu cầu tải âm thanh từ Myinstants về kho."""

    mp3_url: str
    title: str
    target_type: Literal["sfx_transition", "sfx_meme", "meme_emotion"] = "sfx_meme"
    emotion: Optional[EmotionType] = None
