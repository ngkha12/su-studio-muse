"""Máy chủ FastAPI điều phối toàn bộ Su Studio."""

from __future__ import annotations

import asyncio
import datetime
import json
import shutil
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .analyzer import (
    analyze_thread_emotions,
    check_gemini_connection,
    generate_viral_caption,
    pick_memes_for_cards,
)
from .asset_manager import (
    BACKGROUND_TASKS,
    assign_untagged_meme,
    delete_asset_by_rel_path,
    download_bgm_from_youtube,
    download_starter_meme_sfx,
    ensure_starter_assets,
    import_myinstants_sound,
    list_assets_inventory,
    sanitize_filename,
    search_and_download_short_meme_ytdlp,
    search_myinstants,
    start_background_download_task,
    start_split_meme_pack_task,
    to_media_url,
    to_rel_path,
)
from . import config as app_config
from .config import (
    BACKGROUND_CATEGORIES,
    BACKGROUNDS_DIR,
    BASE_DIR,
    BGM_DIR,
    EMOTIONS,
    FRONTEND_DIST_DIR,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    JOBS_DIR,
    MEMES_DIR,
    OUTPUTS_DIR,
    SFX_MEMES_DIR,
    SFX_TRANSITIONS_DIR,
    THREADS_STATE_FILE,
    UNTAGGED_MEMES_DIR,
    ensure_directories,
)
from .models import (
    AssignUntaggedMemeRequest,
    AttachedImage,
    BackgroundDownloadRequest,
    MyinstantsImportRequest,
    PreviewVoiceRequest,
    RedrawCardRequest,
    ScrapeRequest,
    SendOutputTelegramRequest,
    SplitMemePackRequest,
    StoryCard,
    StoryboardProject,
    TelegramConfigRequest,
    YoutubeBgmRequest,
    YoutubeShortMemeRequest,
)
from .renderer import render_storyboard_video
from .scraper import (
    comment_identity_key,
    create_demo_thread_cards,
    launch_threads_login_browser,
    parse_comment_usernames,
    polish_attachment_image,
    render_synthetic_threads_card,
    scrape_threads_post,
    select_comments_by_usernames,
)
from .telegram_notifier import (
    check_telegram_bot,
    detect_telegram_chat_id,
    send_telegram_video_report,
    update_env_file,
)
from .tts_engine import (
    assign_voices_with_rules,
    get_voice_catalog,
    normalize_voice_token,
    synthesize_voice_wav,
)

app = FastAPI(title="Su Studio API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Lưu trạng thái các tác vụ render video theo job_id
RENDER_TASKS: dict[str, dict[str, Any]] = {}


def _job_json_path(job_id: str) -> Path:
    return JOBS_DIR / job_id / "project.json"


def _save_project(project: StoryboardProject) -> None:
    p = _job_json_path(project.job_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(project.model_dump_json(indent=2), encoding="utf-8")


def _load_project(job_id: str) -> StoryboardProject:
    p = _job_json_path(job_id)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án này.")
    return StoryboardProject.model_validate_json(p.read_text(encoding="utf-8"))


@app.on_event("startup")
async def on_startup() -> None:
    """Khởi tạo thư mục và tài nguyên mẫu tối thiểu khi bật server."""
    ensure_directories()
    await asyncio.to_thread(ensure_starter_assets)


@app.get("/api/health")
async def health_check() -> dict[str, Any]:
    """Kiểm tra trạng thái server Su Studio."""
    return {
        "status": "ok",
        "app": "Su Studio",
        "version": "2.0.0",
        "gemini_configured": bool(GEMINI_API_KEY),
        "gemini_model": GEMINI_MODEL,
        "threads_logged_in": THREADS_STATE_FILE.exists(),
        "telegram_configured": bool(app_config.TELEGRAM_BOT_TOKEN and app_config.TELEGRAM_CHAT_ID),
        "telegram_chat_id": app_config.TELEGRAM_CHAT_ID,
    }


@app.get("/api/voices")
async def api_voices() -> dict[str, Any]:
    """Trả về danh sách giọng đọc Tiếng Việt hỗ trợ."""
    return {"voices": get_voice_catalog()}


def _raw_to_story_card(raw: Any) -> StoryCard:
    """Chuyển 1 ScrapedCardRaw thành StoryCard."""
    att_models = [
        AttachedImage(
            image_id=a["image_id"],
            image_path=to_rel_path(a["image_path"]),
            image_url=to_media_url(a["image_path"]),
            width=a.get("width", 900),
            height=a.get("height", 900),
            enabled=True,
        )
        for a in getattr(raw, "attached_images", [])
    ]
    return StoryCard(
        card_id=raw.card_id,
        role=raw.role,
        username=raw.username,
        display_name=raw.display_name,
        raw_text=raw.text,
        clean_tts_text=raw.text,
        likes_str=raw.likes_str,
        permalink=raw.permalink,
        image_path=to_rel_path(raw.image_path),
        image_url=to_media_url(raw.image_path),
        image_width=raw.image_width,
        image_height=raw.image_height,
        attached_images=att_models,
        transition_sfx="auto_boom",
    )


def _build_project_from_scraped(
    job_id: str,
    source_url: str,
    op_username: str,
    raw_cards: list,
    voice_mode: str,
    max_comments: int = 6,
    comment_usernames: Any = None,
) -> tuple[StoryboardProject, str]:
    """Chuyển dữ liệu thẻ vừa cào thành StoryboardProject (tách phần chính và kho comment dự phòng)."""
    all_models = [_raw_to_story_card(raw) for raw in raw_cards]
    op_cards = [c for c in all_models if c.role in {"main_post", "author_chain"}]
    comment_cards = [c for c in all_models if c.role == "comment"]

    if parse_comment_usernames(comment_usernames):
        selected_comments, _ = select_comments_by_usernames(comment_cards, comment_usernames)
        if selected_comments:
            selected_ids = {c.card_id for c in selected_comments}
            active_cards = op_cards + selected_comments
            reserve_cards = [c for c in comment_cards if c.card_id not in selected_ids]
        else:
            active_cards = op_cards + comment_cards[:max_comments]
            reserve_cards = comment_cards[max_comments:]
    else:
        active_cards = op_cards + comment_cards[:max_comments]
        reserve_cards = comment_cards[max_comments:]

    op_gender, active_cards, used_gemini, gemini_msg = analyze_thread_emotions(active_cards)
    active_cards = assign_voices_with_rules(active_cards, op_gender_guess=op_gender, voice_mode=voice_mode)

    project = StoryboardProject(
        job_id=job_id,
        source_url=source_url,
        op_username=op_username,
        op_gender_guess=op_gender,
        cards=active_cards,
        reserve_cards=reserve_cards,
        created_at=datetime.datetime.now().isoformat(timespec="seconds"),
    )
    project.render_config.voice_mode = voice_mode  # type: ignore
    _save_project(project)
    return project, gemini_msg


def _collect_excluded_keys(project: StoryboardProject) -> set[str]:
    """Gom toàn bộ chữ ký thẻ đang dùng, dự phòng và đã xóa để không cào trùng."""
    keys = set(project.deleted_comment_keys or [])
    for c in list(project.cards) + list(project.reserve_cards):
        keys.add(comment_identity_key(c.username, c.permalink, c.raw_text))
    return keys


async def _ensure_reserve_comments(project: StoryboardProject, min_needed: int = 1) -> None:
    """Nạp thêm bình luận cấp 1 mới từ bài Threads gốc nếu kho dự phòng đang cạn."""
    deleted = set(project.deleted_comment_keys or [])
    project.reserve_cards = [
        c for c in project.reserve_cards
        if comment_identity_key(c.username, c.permalink, c.raw_text) not in deleted
    ]
    if len(project.reserve_cards) >= min_needed:
        return
    if not project.source_url or not project.source_url.startswith("http"):
        return

    job_dir = JOBS_DIR / project.job_id
    exclude = _collect_excluded_keys(project)
    try:
        _, raw_cards = await scrape_threads_post(
            project.source_url,
            job_dir=job_dir,
            max_comments=max(6, min_needed + 4),
            reserve_extra=8,
            exclude_keys=exclude,
            scroll_rounds=8,
        )
    except Exception:
        return

    for raw in raw_cards:
        if raw.role != "comment":
            continue
        k = comment_identity_key(raw.username, raw.permalink, raw.text)
        if k in exclude:
            continue
        exclude.add(k)
        project.reserve_cards.append(_raw_to_story_card(raw))


def _activate_comment_cards(project: StoryboardProject, new_cards: list[StoryCard], insert_at: Optional[int] = None) -> None:
    """Phân tích Gemini từng câu + chọn meme không trùng với thẻ hiện có + gán giọng hợp quy luật cho thẻ mới."""
    if not new_cards:
        return
    conf_thresh = getattr(project.render_config, "sfx_confidence_threshold", 0.80)
    _, analyzed, _, _ = analyze_thread_emotions(new_cards, confidence_threshold=conf_thresh)

    # Tránh trùng meme với các thẻ đang bật sẵn trong storyboard
    existing_memes = {c.meme.meme_path for c in project.cards if c.meme and c.meme.meme_path}
    for nc in analyzed:
        if nc.meme and nc.meme.meme_path in existing_memes:
            # Gọi lại pick_memes_for_cards trên danh sách [các thẻ cũ] + [nc] chỉ cho nc đổi meme khác
            pick_memes_for_cards(project.cards + [nc], confidence_threshold=conf_thresh)
        if nc.meme and nc.meme.meme_path:
            existing_memes.add(nc.meme.meme_path)

    if insert_at is not None and 0 <= insert_at <= len(project.cards):
        for offset, nc in enumerate(analyzed):
            project.cards.insert(insert_at + offset, nc)
    else:
        project.cards.extend(analyzed)

    # Chỉnh lại giọng riêng các thẻ mới vừa thêm theo đúng quy luật không trùng thẻ liền trước
    prev_voices = {c.card_id: (c.voice_id, c.voice_label) for c in project.cards}
    allowed_pool = list(project.render_config.allowed_voices or [])
    re_assigned = assign_voices_with_rules(
        list(project.cards),
        op_gender_guess=project.op_gender_guess,
        voice_mode=project.render_config.voice_mode,
        allowed_voices=allowed_pool,
        op_voice=project.render_config.op_voice,
    )
    new_ids = {c.card_id for c in analyzed}
    for idx, c in enumerate(re_assigned):
        if c.card_id not in new_ids and c.card_id in prev_voices:
            c.voice_id, c.voice_label = prev_voices[c.card_id]
        elif (
            project.render_config.voice_mode == "mix_rule"
            and c.card_id in new_ids
            and idx > 0
            and c.voice_id == re_assigned[idx - 1].voice_id
        ):
            # Đảm bảo không trùng giọng liền trước trong tập giọng đang dùng
            alt_candidates = [
                ("chi_google_speed", "Chị Google Vô Tri"),
                ("nam_hong_bien", "Thanh Niên Hóng Biến"),
                ("nu_ke_chuyen", "Chị Đẹp Kể Phốt"),
                ("khua_tau_hai", "Khứa Tấu Hài Nhây"),
                ("ba_hang_xom", "Bà Hàng Xóm Xéo Xắt"),
                ("ong_chu_tram_cam", "Ông Chú Bất Lực"),
            ]
            if allowed_pool:
                alt_candidates = [item for item in alt_candidates if item[0] in allowed_pool]
            for alt_id, alt_label in alt_candidates:
                if alt_id != re_assigned[idx - 1].voice_id:
                    c.voice_id, c.voice_label = alt_id, alt_label
                    break
    project.cards = re_assigned


@app.post("/api/scrape")
async def api_scrape(req: ScrapeRequest) -> dict[str, Any]:
    """Cào bài viết Meta Threads, chụp thẻ Dark Mode và phân tích cảm xúc Gemini."""
    job_id = uuid.uuid4().hex[:10]
    job_dir = JOBS_DIR / job_id
    try:
        op_username, raw_cards = await scrape_threads_post(
            req.url,
            job_dir=job_dir,
            max_comments=req.max_comments,
            reserve_extra=8,
            target_usernames=req.comment_usernames,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    project, gemini_msg = await asyncio.to_thread(
        _build_project_from_scraped,
        job_id,
        req.url,
        op_username,
        raw_cards,
        req.voice_mode,
        req.max_comments,
        req.comment_usernames,
    )
    return {"project": project.model_dump(), "analysis_note": gemini_msg}


@app.post("/api/demo-project")
async def api_demo_project(voice_mode: str = "mix_rule") -> dict[str, Any]:
    """Tạo nhanh kịch bản mẫu (Bài chính + Bài nối + 3 Top Comments) để test ngay."""
    job_id = f"demo_{uuid.uuid4().hex[:6]}"
    job_dir = JOBS_DIR / job_id
    op_username, raw_cards = await create_demo_thread_cards(job_dir)
    project, gemini_msg = await asyncio.to_thread(
        _build_project_from_scraped,
        job_id,
        "demo://su-studio-sample",
        op_username,
        raw_cards,
        voice_mode,
        6,
    )
    return {"project": project.model_dump(), "analysis_note": gemini_msg}


@app.post("/api/projects/{job_id}/save")
async def api_save_project(job_id: str, project: StoryboardProject) -> dict[str, Any]:
    """Lưu mọi chỉnh sửa storyboard từ người dùng."""
    if project.job_id != job_id:
        raise HTTPException(status_code=400, detail="Sai job_id.")
    _save_project(project)
    return {"status": "saved", "project": project.model_dump()}


@app.delete("/api/projects/{job_id}/cards/{card_id}")
async def api_delete_card(job_id: str, card_id: str) -> dict[str, Any]:
    """Xoá hẳn 1 bình luận/thẻ khỏi storyboard và ghi nhớ để không cào trùng lại."""
    project = _load_project(job_id)
    target = next((c for c in project.cards if c.card_id == card_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Không tìm thấy thẻ.")
    if target.role == "main_post":
        raise HTTPException(status_code=400, detail="Không thể xoá thẻ bài viết chính.")
    key = comment_identity_key(target.username, target.permalink, target.raw_text)
    if key not in project.deleted_comment_keys:
        project.deleted_comment_keys.append(key)
    project.cards = [c for c in project.cards if c.card_id != card_id]
    _save_project(project)
    return {"status": "deleted", "project": project.model_dump()}


@app.post("/api/projects/{job_id}/cards/{card_id}/replace")
async def api_replace_comment_card(job_id: str, card_id: str) -> dict[str, Any]:
    """Xoá bình luận hiện tại và thay thế bằng 1 bình luận cấp 1 khác hay hơn từ bài viết."""
    project = _load_project(job_id)
    idx = next((i for i, c in enumerate(project.cards) if c.card_id == card_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy thẻ.")
    old_card = project.cards[idx]
    if old_card.role != "comment":
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ đổi thẻ bình luận cấp 1.")

    old_key = comment_identity_key(old_card.username, old_card.permalink, old_card.raw_text)
    if old_key not in project.deleted_comment_keys:
        project.deleted_comment_keys.append(old_key)

    await _ensure_reserve_comments(project, min_needed=1)
    if not project.reserve_cards:
        _save_project(project)
        raise HTTPException(
            status_code=400,
            detail="Bài viết gốc trên Threads đã hết bình luận cấp 1 khác để đổi.",
        )

    new_card = project.reserve_cards.pop(0)
    project.cards.pop(idx)
    await asyncio.to_thread(_activate_comment_cards, project, [new_card], idx)
    _save_project(project)
    return {"status": "replaced", "replaced_with": new_card.card_id, "project": project.model_dump()}


@app.post("/api/projects/{job_id}/fetch-more-comments")
async def api_fetch_more_comments(job_id: str, count: int = 2) -> dict[str, Any]:
    """Lấy thêm bình luận cấp 1 khác từ kho dự phòng hoặc quét sâu thêm trên Threads."""
    project = _load_project(job_id)
    req_count = max(1, min(6, count))
    await _ensure_reserve_comments(project, min_needed=req_count)
    if not project.reserve_cards:
        raise HTTPException(
            status_code=400,
            detail="Không còn bình luận cấp 1 mới nào khác trên bài viết này.",
        )

    picked = project.reserve_cards[:req_count]
    project.reserve_cards = project.reserve_cards[req_count:]
    await asyncio.to_thread(_activate_comment_cards, project, picked, None)
    _save_project(project)
    return {"status": "added", "added": len(picked), "project": project.model_dump()}


@app.post("/api/projects/{job_id}/remix-voices")
async def api_remix_voices(job_id: str, voice_mode: str = "mix_rule") -> dict[str, Any]:
    """Đảo lại bộ giọng đọc theo đúng quy luật (chủ tus giữ nguyên, không trùng liền kề)."""
    project = _load_project(job_id)
    project.render_config.voice_mode = voice_mode  # type: ignore
    project.cards = assign_voices_with_rules(
        project.cards,
        op_gender_guess=project.op_gender_guess,
        voice_mode=voice_mode,  # type: ignore
        allowed_voices=project.render_config.allowed_voices,
        op_voice=project.render_config.op_voice,
    )
    _save_project(project)
    return {"project": project.model_dump()}


@app.post("/api/projects/{job_id}/reanalyze")
async def api_reanalyze_project(job_id: str) -> dict[str, Any]:
    """Phân tích lại biểu cảm từng câu bằng Gemini & shuffle lại Meme/SFX không trùng."""
    project = _load_project(job_id)
    conf_thresh = getattr(project.render_config, "sfx_confidence_threshold", 0.80)
    op_gender, cards, _, note = await asyncio.to_thread(
        analyze_thread_emotions,
        project.cards,
        None,
        None,
        conf_thresh,
    )
    project.op_gender_guess = op_gender  # type: ignore
    project.cards = assign_voices_with_rules(
        cards,
        op_gender_guess=op_gender,
        voice_mode=project.render_config.voice_mode,
        allowed_voices=project.render_config.allowed_voices,
        op_voice=project.render_config.op_voice,
    )
    _save_project(project)
    return {"project": project.model_dump(), "analysis_note": note}


@app.post("/api/projects/{job_id}/cards/{card_id}/redraw")
async def api_redraw_card(job_id: str, card_id: str, req: RedrawCardRequest) -> dict[str, Any]:
    """Vẽ lại ảnh thẻ Threads Dark Mode khi người dùng chỉnh sửa nội dung chữ."""
    project = _load_project(job_id)
    target = next((c for c in project.cards if c.card_id == card_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Không tìm thấy thẻ.")

    out_png = JOBS_DIR / job_id / f"{card_id}_edited_{uuid.uuid4().hex[:4]}.png"
    badge = "Bài chính" if target.role == "main_post" else ("Bài nối" if target.role == "author_chain" else "Bình luận")
    w, h = await render_synthetic_threads_card(
        username=req.username or target.username,
        display_name=target.display_name or target.username,
        text=req.text,
        likes_str=req.likes_str or target.likes_str or "999",
        is_op=target.role in {"main_post", "author_chain"},
        badge_label=badge,
        out_png_path=out_png,
        role=target.role,
    )
    target.raw_text = req.text
    target.image_path = to_rel_path(out_png)
    target.image_url = to_media_url(out_png)
    target.image_width = w
    target.image_height = h
    _save_project(project)
    return {"card": target.model_dump(), "project": project.model_dump()}


@app.post("/api/projects/{job_id}/cards/{card_id}/images")
async def api_upload_card_attachment(
    job_id: str,
    card_id: str,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """Thêm 1 ảnh đính kèm cho thẻ bài viết/bình luận và chuẩn hóa bo góc."""
    project = _load_project(job_id)
    target = next((c for c in project.cards if c.card_id == card_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Không tìm thấy thẻ.")

    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    img_id = f"att_{uuid.uuid4().hex[:6]}"
    raw_tmp = job_dir / f"raw_{img_id}.bin"
    out_png = job_dir / f"{card_id}_manual_{img_id}.png"
    with raw_tmp.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        aw, ah = await asyncio.to_thread(polish_attachment_image, raw_tmp, out_png)
    finally:
        raw_tmp.unlink(missing_ok=True)

    att = AttachedImage(
        image_id=img_id,
        image_path=to_rel_path(out_png),
        image_url=to_media_url(out_png),
        width=aw,
        height=ah,
        enabled=True,
    )
    target.attached_images.append(att)
    _save_project(project)
    return {"attachment": att.model_dump(), "project": project.model_dump()}


@app.post("/api/preview-voice")
async def api_preview_voice(req: PreviewVoiceRequest) -> dict[str, Any]:
    """Tạo nhanh file WAV nghe thử cho 1 thẻ trên trình duyệt."""
    preview_dir = JOBS_DIR / "_voice_previews"
    preview_dir.mkdir(parents=True, exist_ok=True)
    out_wav = preview_dir / f"preview_{uuid.uuid4().hex[:8]}.wav"
    vid = (
        normalize_voice_token(req.voice_id)
        or normalize_voice_token(req.voice_mode)
        or "nam_hong_bien"
    )
    dur = await synthesize_voice_wav(
        req.text, vid, out_wav, emotion=req.emotion, target_sps=req.speech_sps
    )
    return {"audio_url": to_media_url(out_wav), "duration": round(dur, 2)}


def _run_render_job_async_wrapper(job_id: str, project: StoryboardProject) -> None:
    """Chạy coroutine render trong background task và cập nhật phần trăm tiến độ."""
    def update_progress(pct: int, msg: str) -> None:
        RENDER_TASKS[job_id] = {
            "job_id": job_id,
            "status": "running",
            "progress": pct,
            "message": msg,
            "video_url": None,
        }

    async def runner() -> None:
        try:
            out_mp4 = await render_storyboard_video(project, progress_cb=update_progress)
            _save_project(project)
            RENDER_TASKS[job_id] = {
                "job_id": job_id,
                "status": "done",
                "progress": 100,
                "message": "Đã xuất video MP4 9:16 thành công!",
                "video_url": to_media_url(out_mp4),
                "filename": out_mp4.name,
            }
        except Exception as exc:
            RENDER_TASKS[job_id] = {
                "job_id": job_id,
                "status": "failed",
                "progress": 0,
                "message": str(exc),
                "video_url": None,
            }

    asyncio.create_task(runner())


@app.post("/api/projects/{job_id}/render")
async def api_render_project(job_id: str, project: Optional[StoryboardProject] = None) -> dict[str, Any]:
    """Bắt đầu xuất video MP4 1080x1920 cho dự án."""
    if project is not None:
        if project.job_id != job_id:
            raise HTTPException(status_code=400, detail="Sai job_id.")
        _save_project(project)
    else:
        project = _load_project(job_id)

    RENDER_TASKS[job_id] = {
        "job_id": job_id,
        "status": "pending",
        "progress": 5,
        "message": "Đang khởi tạo tiến trình dựng video...",
        "video_url": None,
    }
    _run_render_job_async_wrapper(job_id, project)
    return RENDER_TASKS[job_id]


@app.get("/api/render-status/{job_id}")
async def api_render_status(job_id: str) -> dict[str, Any]:
    """Kiểm tra tiến độ xuất video."""
    if job_id not in RENDER_TASKS:
        raise HTTPException(status_code=404, detail="Không có tiến trình render này.")
    return RENDER_TASKS[job_id]


@app.get("/api/outputs")
async def api_list_outputs() -> dict[str, Any]:
    """Liệt kê các video MP4 đã xuất gần đây."""
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(
        [p for p in OUTPUTS_DIR.iterdir() if p.is_file() and p.suffix.lower() == ".mp4"],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return {
        "outputs": [
            {
                "name": p.name,
                "url": to_media_url(p),
                "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
                "created_at": datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%H:%M %d/%m"),
            }
            for p in files[:20]
        ]
    }


@app.get("/api/outputs/download/{filename}")
async def api_download_output(filename: str) -> FileResponse:
    """Tải trực tiếp file MP4 về máy."""
    target = (OUTPUTS_DIR / filename).resolve()
    if not target.exists() or target.parent != OUTPUTS_DIR.resolve():
        raise HTTPException(status_code=404, detail="Không tìm thấy file.")
    return FileResponse(path=str(target), filename=target.name, media_type="video/mp4")


# -------------------- KHO TÀI NGUYÊN (ASSET HUB) --------------------

@app.get("/api/assets")
async def api_assets_inventory() -> dict[str, Any]:
    """Lấy danh sách toàn bộ Video nền, Meme, SFX và clip chưa phân loại."""
    return await asyncio.to_thread(list_assets_inventory)


@app.post("/api/assets/backgrounds/download")
async def api_download_background(req: BackgroundDownloadRequest) -> dict[str, Any]:
    """Tải video nền từ YouTube/TikTok bằng yt-dlp."""
    task_id = await start_background_download_task(
        url=req.url,
        category=req.category,
        start_time=req.start_time,
        end_time=req.end_time,
    )
    return {"task_id": task_id, "status": "pending"}


@app.post("/api/assets/backgrounds/upload")
async def api_upload_background(
    category: str = Form("subway"),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """Upload file video nền trực tiếp từ máy."""
    if category not in BACKGROUND_CATEGORIES:
        raise HTTPException(status_code=400, detail="Danh mục video nền không hợp lệ.")
    dest_dir = BACKGROUNDS_DIR / category
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe = sanitize_filename(Path(file.filename or "bg.mp4").stem) + Path(file.filename or "bg.mp4").suffix.lower()
    out_path = dest_dir / safe
    with out_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    return {"status": "uploaded", "url": to_media_url(out_path), "name": out_path.name}


@app.post("/api/assets/memes/upload")
async def api_upload_meme(
    emotion: str = Form("laugh"),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """Upload trực tiếp 1 clip/ảnh meme vào thư mục cảm xúc."""
    if emotion not in EMOTIONS:
        raise HTTPException(status_code=400, detail="Nhãn cảm xúc không hợp lệ.")
    dest_dir = MEMES_DIR / emotion
    dest_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "meme.mp4").suffix.lower() or ".mp4"
    safe = sanitize_filename(Path(file.filename or "meme").stem) + suffix
    out_path = dest_dir / safe
    with out_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    return {"status": "uploaded", "url": to_media_url(out_path), "name": out_path.name}


@app.post("/api/assets/sfx/upload")
async def api_upload_sfx(
    kind: str = Form("memes"),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """Upload file âm thanh SFX vào kho."""
    dest_dir = SFX_TRANSITIONS_DIR if kind == "transitions" else SFX_MEMES_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "sfx.mp3").suffix.lower() or ".mp3"
    safe = sanitize_filename(Path(file.filename or "sfx").stem) + suffix
    out_path = dest_dir / safe
    with out_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    return {"status": "uploaded", "url": to_media_url(out_path), "name": out_path.name}


@app.post("/api/assets/bgm/upload")
async def api_upload_bgm(file: UploadFile = File(...)) -> dict[str, Any]:
    """Upload file nhạc nền MP3/WAV từ máy vào kho assets/bgm/."""
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "bgm.mp3").suffix.lower() or ".mp3"
    safe = sanitize_filename(Path(file.filename or "bgm").stem) + suffix
    out_path = BGM_DIR / safe
    with out_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    return {"status": "uploaded", "url": to_media_url(out_path), "name": out_path.name}


@app.post("/api/assets/bgm/youtube")
async def api_download_youtube_bgm(req: YoutubeBgmRequest) -> dict[str, Any]:
    """Tìm và tải bản nhạc nền từ YouTube về kho assets/bgm/."""
    try:
        out_path = await asyncio.to_thread(
            download_bgm_from_youtube,
            req.query,
            req.title_hint,
        )
        return {"status": "downloaded", "name": out_path.name, "url": to_media_url(out_path)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/assets/memes/split-pack")
async def api_split_meme_pack(req: SplitMemePackRequest) -> dict[str, Any]:
    """Tải và tự động cắt video tổng hợp meme thành từng clip lẻ."""
    task_id = await start_split_meme_pack_task(
        url=req.url,
        min_dur=req.min_dur,
        max_dur=req.max_dur,
        scene_threshold=req.scene_threshold,
    )
    return {"task_id": task_id, "status": "pending"}


@app.post("/api/assets/memes/split-pack-upload")
async def api_split_meme_pack_upload(
    min_dur: float = Form(1.0),
    max_dur: float = Form(5.0),
    scene_threshold: float = Form(0.32),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """Upload video tổng hợp meme từ máy và tự tách thành clip lẻ."""
    tmp_dir = UNTAGGED_MEMES_DIR / "_tmp_pack"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    local_file = tmp_dir / (sanitize_filename(Path(file.filename or "pack.mp4").stem) + ".mp4")
    with local_file.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    task_id = await start_split_meme_pack_task(
        local_path=local_file,
        min_dur=min_dur,
        max_dur=max_dur,
        scene_threshold=scene_threshold,
    )
    return {"task_id": task_id, "status": "pending"}


@app.post("/api/assets/memes/assign-untagged")
async def api_assign_untagged_meme(req: AssignUntaggedMemeRequest) -> dict[str, Any]:
    """Phân loại 1 clip vừa tách vào 1 trong 8 thư mục cảm xúc."""
    try:
        dst = assign_untagged_meme(req.filename, req.emotion)
        return {"status": "assigned", "url": to_media_url(dst)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/assets/memes/youtube-short")
async def api_download_youtube_short_meme(req: YoutubeShortMemeRequest) -> dict[str, Any]:
    """Tìm và tải nhanh 1 video meme ngắn từ YouTube về đúng thư mục cảm xúc."""
    try:
        out_path = await asyncio.to_thread(
            search_and_download_short_meme_ytdlp,
            req.query,
            req.emotion,
            req.max_clip_dur,
        )
        return {"status": "downloaded", "name": out_path.name, "url": to_media_url(out_path)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/assets/tasks/{task_id}")
async def api_background_task_status(task_id: str) -> dict[str, Any]:
    """Kiểm tra trạng thái tải video nền hoặc tách gói meme."""
    if task_id not in BACKGROUND_TASKS:
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ.")
    return BACKGROUND_TASKS[task_id]


@app.get("/api/assets/myinstants/search")
async def api_search_myinstants(q: str = "vine boom") -> dict[str, Any]:
    """Tìm kiếm trực tiếp SFX meme trên Myinstants."""
    try:
        items = await search_myinstants(q)
        return {"results": items}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi tìm Myinstants: {exc}")


@app.post("/api/assets/myinstants/import")
async def api_import_myinstants(req: MyinstantsImportRequest) -> dict[str, Any]:
    """Tải 1 âm thanh từ Myinstants về kho Su Studio."""
    try:
        out_path = await import_myinstants_sound(
            req.mp3_url, req.title, target_type=req.target_type, emotion=req.emotion
        )
        return {"status": "imported", "name": out_path.name, "url": to_media_url(out_path)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/assets/myinstants/starter-pack")
async def api_download_starter_sfx_pack() -> dict[str, Any]:
    """Tải gói 12 SFX meme kinh điển từ Myinstants chỉ với 1 click."""
    results = await download_starter_meme_sfx()
    return {"results": results}


@app.delete("/api/assets/item")
async def api_delete_asset(rel_path: str) -> dict[str, str]:
    """Xoá 1 tập tin trong kho tài nguyên."""
    try:
        delete_asset_by_rel_path(rel_path)
        return {"status": "deleted"}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# -------------------- CÀI ĐẶT & KẾT NỐI --------------------

@app.get("/api/settings/test-gemini")
async def api_test_gemini() -> dict[str, str]:
    """Kiểm tra kết nối Gemini Free API."""
    return await asyncio.to_thread(check_gemini_connection)


@app.post("/api/settings/threads-login")
async def api_threads_login() -> dict[str, str]:
    """Mở cửa sổ trình duyệt để người dùng đăng nhập Meta Threads và lưu cookie local."""
    try:
        return await launch_threads_login_browser()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.delete("/api/settings/threads-login")
async def api_threads_logout() -> dict[str, str]:
    """Xoá phiên đăng nhập Threads đang lưu."""
    if THREADS_STATE_FILE.exists():
        THREADS_STATE_FILE.unlink()
    return {"status": "cleared", "message": "Đã xoá phiên đăng nhập Threads."}


@app.post("/api/settings/telegram/save")
async def api_save_telegram_config(req: TelegramConfigRequest) -> dict[str, Any]:
    """Lưu TELEGRAM_BOT_TOKEN và TELEGRAM_CHAT_ID vào .env."""
    updates: dict[str, str] = {}
    if req.bot_token.strip():
        updates["TELEGRAM_BOT_TOKEN"] = req.bot_token.strip()
    if req.chat_id.strip():
        updates["TELEGRAM_CHAT_ID"] = req.chat_id.strip()
    if not updates:
        raise HTTPException(status_code=400, detail="Vui lòng nhập Token hoặc Chat ID.")
    update_env_file(updates)
    return {
        "status": "saved",
        "telegram_configured": bool(app_config.TELEGRAM_BOT_TOKEN and app_config.TELEGRAM_CHAT_ID),
        "chat_id": app_config.TELEGRAM_CHAT_ID,
    }


@app.post("/api/settings/telegram/detect-chat")
async def api_detect_telegram_chat(req: TelegramConfigRequest) -> dict[str, str]:
    """Tự động dò Chat ID từ tin nhắn /start gần nhất tới Bot Telegram."""
    try:
        res = await asyncio.to_thread(detect_telegram_chat_id, req.bot_token.strip() or None)
        updates = {"TELEGRAM_CHAT_ID": res["chat_id"]}
        if req.bot_token.strip():
            updates["TELEGRAM_BOT_TOKEN"] = req.bot_token.strip()
        update_env_file(updates)
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/settings/telegram/test")
async def api_test_telegram(req: TelegramConfigRequest) -> dict[str, str]:
    """Gửi tin nhắn thử để xác nhận kết nối Bot Telegram."""
    try:
        return await asyncio.to_thread(
            check_telegram_bot,
            req.bot_token.strip() or None,
            req.chat_id.strip() or None,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/outputs/send-telegram")
async def api_send_output_telegram(req: SendOutputTelegramRequest) -> dict[str, str]:
    """Gửi 1 video MP4 vừa xuất lên Telegram kèm caption gợi ý đăng bài."""
    target = (OUTPUTS_DIR / req.filename).resolve()
    if not target.exists() or target.parent != OUTPUTS_DIR.resolve():
        raise HTTPException(status_code=404, detail="Không tìm thấy file video để gửi.")

    cap_text = (req.caption or "").strip()
    source_url = ""
    if not cap_text and req.job_id and _job_json_path(req.job_id).exists():
        try:
            proj = _load_project(req.job_id)
            source_url = proj.source_url
            cap_text = await asyncio.to_thread(generate_viral_caption, proj)
        except Exception:
            cap_text = ""

    caption_html = f"🎬 <b>Su Studio</b> vừa xuất video: <code>{req.filename}</code>"
    if cap_text:
        caption_html += f"\n\n📝 <b>Caption đăng bài:</b>\n<code>{cap_text[:600]}</code>"
    if source_url and source_url.startswith("http"):
        caption_html += f"\n\n🔗 Nguồn Threads: {source_url}"

    try:
        await asyncio.to_thread(send_telegram_video_report, target, caption_html)
        return {"status": "sent", "message": "Đã gửi video MP4 & caption lên Telegram thành công!"}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# -------------------- PHỤC VỤ MEDIA & FRONTEND --------------------

@app.get("/media/{file_path:path}")
async def serve_media(file_path: str) -> FileResponse:
    """Phục vụ tập tin media (ảnh thẻ, âm thanh, meme, video nền, video xuất ra)."""
    target = (BASE_DIR / file_path).resolve()
    allowed = [
        (BASE_DIR / "assets").resolve(),
        (BASE_DIR / "storage").resolve(),
    ]
    if not any(root in target.parents for root in allowed) or not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy tài nguyên.")
    return FileResponse(path=str(target))


if FRONTEND_DIST_DIR.exists():
    assets_sub = FRONTEND_DIST_DIR / "assets"
    if assets_sub.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_sub)), name="frontend-assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str) -> FileResponse:
        """Phục vụ giao diện React Su Studio."""
        if full_path.startswith("api/") or full_path.startswith("media/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = FRONTEND_DIST_DIR / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(path=str(candidate))
        return FileResponse(path=str(FRONTEND_DIST_DIR / "index.html"))
