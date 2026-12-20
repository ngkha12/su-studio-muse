"""Máy chủ FastAPI điều phối Su Studio (Máy render thuần túy cho Muse AI)."""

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
    build_default_caption,
    clean_vietnamese_tts,
    prepare_cards_local,
)
from .asset_manager import (
    BACKGROUND_TASKS,
    delete_asset_by_rel_path,
    download_bgm_from_youtube,
    download_starter_meme_sfx,
    ensure_starter_assets,
    import_myinstants_sound,
    list_assets_inventory,
    sanitize_filename,
    search_myinstants,
    start_background_download_task,
    to_media_url,
    to_rel_path,
)
from . import config as app_config
from .dashboard.routes import login, router as dashboard_router
from .config import (
    BACKGROUND_CATEGORIES,
    BACKGROUNDS_DIR,
    BASE_DIR,
    BGM_DIR,
    FRONTEND_DIST_DIR,
    JOBS_DIR,
    OUTPUTS_DIR,
    SFX_MEMES_DIR,
    SFX_TRANSITIONS_DIR,
    THREADS_STATE_FILE,
    ensure_directories,
)
from .models import (
    AttachedImage,
    BackgroundDownloadRequest,
    MyinstantsImportRequest,
    PreviewVoiceRequest,
    ScrapeRequest,
    SendOutputTelegramRequest,
    StoryCard,
    StoryboardProject,
    TelegramConfigRequest,
    YoutubeBgmRequest,
)
from .reddit import REDDIT_STATE_FILE, launch_reddit_login
from .cli_pipeline import _run_produce, _unwrap_payload_dict, build_parser
from .renderer import render_storyboard_video
from .scraper import (
    comment_identity_key,
    launch_threads_login_browser,
    parse_comment_usernames,
    polish_attachment_image,
    scrape_threads_post,
    select_comments_by_usernames,
)
from .telegram_notifier import (
    check_telegram_bot,
    detect_telegram_chat_id,
    send_telegram_video_report,
    video_caption,
    update_env_file,
)
from .tts_engine import (
    assign_voices_with_rules,
    get_voice_catalog,
    normalize_voice_token,
    synthesize_voice_wav,
)

app = FastAPI(title="Su Studio API", version="3.0.0")
app.include_router(dashboard_router)
app.include_router(login)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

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
    ensure_directories()
    await asyncio.to_thread(ensure_starter_assets)


@app.get("/api/health")
async def health_check() -> dict[str, Any]:
    """Kiểm tra trạng thái máy chủ Su Studio v3 (Muse AI Chief Editor)."""
    return {
        "status": "ok",
        "app": "Su Studio",
        "version": "3.0.0",
        "editor_mode": "muse_ai",
        "threads_logged_in": THREADS_STATE_FILE.exists(),
        "reddit_logged_in": REDDIT_STATE_FILE.exists(),
        "telegram_configured": bool(app_config.TELEGRAM_BOT_TOKEN and app_config.TELEGRAM_CHAT_ID),
        "telegram_chat_id": app_config.TELEGRAM_CHAT_ID,
    }


@app.get("/api/voices")
async def api_voices() -> dict[str, Any]:
    return {"voices": get_voice_catalog()}


def _raw_to_story_card(raw: Any) -> StoryCard:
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
    img_path = getattr(raw, "image_path", None)
    return StoryCard(
        card_id=raw.card_id,
        role=raw.role,
        username=raw.username,
        display_name=getattr(raw, "display_name", "") or raw.username,
        raw_text=raw.text,
        clean_tts_text=clean_vietnamese_tts(raw.text),
        likes_str=getattr(raw, "likes_str", ""),
        likes_count=int(getattr(raw, "likes_count", 0) or 0),
        permalink=getattr(raw, "permalink", ""),
        image_path=to_rel_path(img_path) if img_path else "",
        image_url=to_media_url(img_path) if img_path else "",
        image_width=getattr(raw, "image_width", 940),
        image_height=getattr(raw, "image_height", 360),
        attached_images=att_models,
        transition_sfx="boom_slap_bonk",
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

    prepare_cards_local(active_cards, default_sfx="boom_slap_bonk")
    active_cards = assign_voices_with_rules(active_cards, voice_mode=voice_mode)

    project = StoryboardProject(
        job_id=job_id,
        source_url=source_url,
        op_username=op_username,
        cards=active_cards,
        reserve_cards=reserve_cards,
        created_at=datetime.datetime.now().isoformat(timespec="seconds"),
    )
    project.render_config.voice_mode = voice_mode  # type: ignore
    _save_project(project)
    return project, f"Đã cào {len(comment_cards)} bình luận raw cấp 1 và chuẩn bị thẻ sẵn sàng để dựng!"


def _collect_excluded_keys(project: StoryboardProject) -> set[str]:
    keys = set(project.deleted_comment_keys or [])
    for c in list(project.cards) + list(project.reserve_cards):
        keys.add(comment_identity_key(c.username, c.permalink, c.raw_text))
    return keys


async def _ensure_reserve_comments(project: StoryboardProject, min_needed: int = 1) -> None:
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
            max_comments=max(12, min_needed + 8),
            reserve_extra=10,
            exclude_keys=exclude,
            scroll_rounds=16,
            skip_author_chain=project.render_config.skip_author_chain,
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
    if not new_cards:
        return
    prepare_cards_local(new_cards, default_sfx="boom_slap_bonk")
    if insert_at is not None and 0 <= insert_at <= len(project.cards):
        for offset, nc in enumerate(new_cards):
            project.cards.insert(insert_at + offset, nc)
    else:
        project.cards.extend(new_cards)

    prev_voices = {c.card_id: (c.voice_id, c.voice_label) for c in project.cards}
    re_assigned = assign_voices_with_rules(
        list(project.cards),
        op_gender_guess=project.op_gender_guess,
        voice_mode=project.render_config.voice_mode,
        allowed_voices=list(project.render_config.allowed_voices or []),
        op_voice=project.render_config.op_voice,
    )
    new_ids = {c.card_id for c in new_cards}
    for c in re_assigned:
        if c.card_id not in new_ids and c.card_id in prev_voices:
            c.voice_id, c.voice_label = prev_voices[c.card_id]
    project.cards = re_assigned


@app.post("/api/scrape")
async def api_scrape(req: ScrapeRequest) -> dict[str, Any]:
    """Cào bài viết Meta Threads raw và dựng ảnh thẻ Dark Mode."""
    job_id = uuid.uuid4().hex[:10]
    job_dir = JOBS_DIR / job_id
    try:
        op_username, raw_cards = await scrape_threads_post(
            req.url,
            job_dir=job_dir,
            max_comments=req.max_comments,
            reserve_extra=8,
            target_usernames=req.comment_usernames,
            skip_author_chain=req.skip_author_chain,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    project, note = await asyncio.to_thread(
        _build_project_from_scraped,
        job_id,
        req.url,
        op_username,
        raw_cards,
        req.voice_mode,
        req.max_comments,
        req.comment_usernames,
    )
    return {"project": project.model_dump(), "analysis_note": note}


@app.post("/api/projects/{job_id}/save")
async def api_save_project(job_id: str, project: StoryboardProject) -> dict[str, Any]:
    if project.job_id != job_id:
        raise HTTPException(status_code=400, detail="Sai job_id.")
    _save_project(project)
    return {"status": "saved", "project": project.model_dump()}


@app.delete("/api/projects/{job_id}/cards/{card_id}")
async def api_delete_card(job_id: str, card_id: str) -> dict[str, Any]:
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
        raise HTTPException(status_code=400, detail="Bài viết gốc trên Threads đã hết bình luận cấp 1 khác để đổi.")

    new_card = project.reserve_cards.pop(0)
    project.cards.pop(idx)
    await asyncio.to_thread(_activate_comment_cards, project, [new_card], idx)
    _save_project(project)
    return {"status": "replaced", "replaced_with": new_card.card_id, "project": project.model_dump()}


@app.post("/api/projects/{job_id}/fetch-more-comments")
async def api_fetch_more_comments(job_id: str, count: int = 2) -> dict[str, Any]:
    project = _load_project(job_id)
    req_count = max(1, min(10, count))
    await _ensure_reserve_comments(project, min_needed=req_count)
    if not project.reserve_cards:
        raise HTTPException(status_code=400, detail="Không còn bình luận cấp 1 mới nào khác trên bài viết này.")

    picked = project.reserve_cards[:req_count]
    project.reserve_cards = project.reserve_cards[req_count:]
    await asyncio.to_thread(_activate_comment_cards, project, picked, None)
    _save_project(project)
    return {"status": "added", "added": len(picked), "project": project.model_dump()}


@app.post("/api/projects/{job_id}/remix-voices")
async def api_remix_voices(job_id: str, voice_mode: str = "mix_rule") -> dict[str, Any]:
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
    """Đảo lại bộ SFX biểu cảm & chuẩn hóa lại văn bản TTS cục bộ (0 AI)."""
    project = _load_project(job_id)
    await asyncio.to_thread(prepare_cards_local, project.cards, "random_meme_sfx")
    project.cards = assign_voices_with_rules(
        project.cards,
        op_gender_guess=project.op_gender_guess,
        voice_mode=project.render_config.voice_mode,
        allowed_voices=project.render_config.allowed_voices,
        op_voice=project.render_config.op_voice,
    )
    _save_project(project)
    return {"project": project.model_dump(), "analysis_note": "Đã đảo lại SFX biểu cảm và giọng đọc cục bộ!"}


@app.post("/api/projects/{job_id}/cards/{card_id}/images")
async def api_upload_card_attachment(
    job_id: str,
    card_id: str,
    file: UploadFile = File(...),
) -> dict[str, Any]:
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


@app.get("/api/muse/examples")
def api_muse_examples():
    names = ("browser_story", "race_countries", "race_absolute", "data_fetch_ssi", "data_fetch_fred", "chess_analyze", "chess_replay", "chess_brilliant", "quiz", "threads_scrape", "threads_video", "reddit_live", "reddit", "reddit_scrape", "reddit_login")
    return {name: (BASE_DIR / "examples" / f"{name}.json").read_text(encoding="utf-8") for name in names}


@app.post("/api/muse/render")
async def api_muse_render(payload: dict[str, Any]):
    # Local previews only run the production pipeline. Never dispatch notifications.
    cfg = _unwrap_payload_dict(payload.get("client_payload", payload))
    if cfg.get("mode") not in ("data_story", "data_fetch", "macro_fetch", "market_fetch", "chess_replay", "chess_analyze", "chess_review", "quiz", "trivia") and not (
        (cfg.get("mode") in ("scrape", "storyboard") and cfg.get("source", "threads") in ("reddit", "threads"))
        or (cfg.get("mode") == "login" and cfg.get("source") == "reddit")
    ):
        raise HTTPException(400, "Chọn data_story, data_fetch, chess_analyze, chess_replay, quiz, Threads hoặc Reddit (scrape, storyboard, login cho Reddit).")
    job_id = "muse_" + uuid.uuid4().hex[:12]
    output = JOBS_DIR / job_id
    args = build_parser().parse_args(["--send-telegram", "false", "--out-dir", str(output)])
    args.payload_cfg = cfg

    def update(pct, msg):
        RENDER_TASKS[job_id] = dict(job_id=job_id, status="running", progress=pct, message=msg)

    def run():
        try:
            asyncio.run(_run_produce(args, progress_cb=update))
            manifest_file = output / "manifest.json"
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            filename = manifest.get("output_name")
            result = dict(job_id=job_id, status="done", progress=100, manifest_url=to_media_url(manifest_file))
            if filename:
                result.update(video_url=to_media_url(OUTPUTS_DIR / filename), filename=filename,
                              message=f"Đã xuất video {manifest['duration']} giây")
            elif manifest.get("mode") == "data_fetch":
                sm = manifest.get("summary") or {}
                if sm:
                    result.update(message=f"Đã kéo {sm.get('series_count', 0)} chuỗi × {sm.get('periods_count', 0)} mốc ({manifest.get('actual_provider')})")
                else:
                    result.update(message=f"Đã tìm {len(manifest.get('results') or [])} mã trên {manifest.get('provider')}")
            elif manifest.get("mode") == "chess_analyze":
                sug = len(manifest.get("suggested_pauses") or [])
                result.update(message=f"Đã phân tích {manifest['total_plies']} lượt ({sug} gợi ý dừng)")
            elif manifest.get("logged_in"):
                result.update(message="Reddit đã xác nhận đăng nhập")
            else:
                cards = [manifest.get("op_post"), *manifest.get("author_chain", []), *manifest.get("comments_pool", [])]
                videos = [
                    dict(v, username=c["username"], permalink=c["permalink"], card_type=c["type"])
                    for c in cards if c for v in c.get("videos", [])
                ]
                result.update(message=f"Đã quét {manifest['total_comments_scraped']} bình luận · {len(videos)} video",
                              videos=videos)
            RENDER_TASKS[job_id] = result
        except Exception as exc:
            RENDER_TASKS[job_id] = dict(job_id=job_id, status="failed", progress=0, message=str(exc))

    update(1, "Đang chuẩn bị dữ liệu…")
    asyncio.create_task(asyncio.to_thread(run))
    return RENDER_TASKS[job_id]


@app.get("/api/render-status/{job_id}")
async def api_render_status(job_id: str) -> dict[str, Any]:
    if job_id not in RENDER_TASKS:
        raise HTTPException(status_code=404, detail="Không có tiến trình render này.")
    return RENDER_TASKS[job_id]


@app.get("/api/outputs")
async def api_list_outputs() -> dict[str, Any]:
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
    target = (OUTPUTS_DIR / filename).resolve()
    if not target.exists() or target.parent != OUTPUTS_DIR.resolve():
        raise HTTPException(status_code=404, detail="Không tìm thấy file.")
    return FileResponse(path=str(target), filename=target.name, media_type="video/mp4")


# -------------------- KHO TÀI NGUYÊN (ASSET HUB) --------------------

@app.get("/api/assets")
async def api_assets_inventory() -> dict[str, Any]:
    return await asyncio.to_thread(list_assets_inventory)


@app.post("/api/assets/backgrounds/download")
async def api_download_background(req: BackgroundDownloadRequest) -> dict[str, Any]:
    task_id = await start_background_download_task(
        url=req.url,
        category=req.category,
        start_time=req.start_time,
        end_time=req.end_time,
    )
    return {"task_id": task_id, "status": "pending"}


@app.post("/api/assets/backgrounds/upload")
async def api_upload_background(
    category: str = Form("saigon_street"),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    if category not in BACKGROUND_CATEGORIES:
        raise HTTPException(status_code=400, detail="Danh mục video nền không hợp lệ.")
    dest_dir = BACKGROUNDS_DIR / category
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe = sanitize_filename(Path(file.filename or "bg.mp4").stem) + Path(file.filename or "bg.mp4").suffix.lower()
    out_path = dest_dir / safe
    with out_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    return {"status": "uploaded", "url": to_media_url(out_path), "name": out_path.name}


@app.post("/api/assets/sfx/upload")
async def api_upload_sfx(
    kind: str = Form("memes"),
    file: UploadFile = File(...),
) -> dict[str, Any]:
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
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "bgm.mp3").suffix.lower() or ".mp3"
    safe = sanitize_filename(Path(file.filename or "bgm").stem) + suffix
    out_path = BGM_DIR / safe
    with out_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    return {"status": "uploaded", "url": to_media_url(out_path), "name": out_path.name}


@app.post("/api/assets/bgm/youtube")
async def api_download_youtube_bgm(req: YoutubeBgmRequest) -> dict[str, Any]:
    try:
        out_path = await asyncio.to_thread(download_bgm_from_youtube, req.query, req.title_hint)
        return {"status": "downloaded", "name": out_path.name, "url": to_media_url(out_path)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/assets/tasks/{task_id}")
async def api_background_task_status(task_id: str) -> dict[str, Any]:
    if task_id not in BACKGROUND_TASKS:
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ.")
    return BACKGROUND_TASKS[task_id]


@app.get("/api/assets/myinstants/search")
async def api_search_myinstants(q: str = "vine boom") -> dict[str, Any]:
    try:
        items = await search_myinstants(q)
        return {"results": items}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi tìm Myinstants: {exc}")


@app.post("/api/assets/myinstants/import")
async def api_import_myinstants(req: MyinstantsImportRequest) -> dict[str, Any]:
    try:
        out_path = await import_myinstants_sound(
            req.mp3_url, req.title, target_type=req.target_type, emotion=req.emotion
        )
        return {"status": "imported", "name": out_path.name, "url": to_media_url(out_path)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/assets/myinstants/starter-pack")
async def api_download_starter_sfx_pack() -> dict[str, Any]:
    results = await download_starter_meme_sfx()
    return {"results": results}


@app.delete("/api/assets/item")
async def api_delete_asset(rel_path: str) -> dict[str, str]:
    try:
        delete_asset_by_rel_path(rel_path)
        return {"status": "deleted"}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# -------------------- CÀI ĐẶT & KẾT NỐI --------------------

@app.post("/api/settings/reddit-login")
async def api_reddit_login() -> dict[str, str]:
    try:
        return await launch_reddit_login()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/settings/reddit-login")
async def api_reddit_logout() -> dict[str, str]:
    REDDIT_STATE_FILE.unlink(missing_ok=True)
    return {"status": "cleared", "message": "Đã xoá phiên Reddit trên máy."}


@app.post("/api/settings/threads-login")
async def api_threads_login() -> dict[str, str]:
    try:
        return await launch_threads_login_browser()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.delete("/api/settings/threads-login")
async def api_threads_logout() -> dict[str, str]:
    if THREADS_STATE_FILE.exists():
        THREADS_STATE_FILE.unlink()
    return {"status": "cleared", "message": "Đã xoá phiên đăng nhập Threads."}


@app.post("/api/settings/telegram/save")
async def api_save_telegram_config(req: TelegramConfigRequest) -> dict[str, Any]:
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
    target = (OUTPUTS_DIR / req.filename).resolve()
    if not target.is_file() or target.suffix.lower() != ".mp4" or target.parent != OUTPUTS_DIR.resolve():
        raise HTTPException(status_code=404, detail="Không tìm thấy file video để gửi.")

    cap_text = (req.caption or "").strip()
    source_url = ""
    if not cap_text and req.job_id and _job_json_path(req.job_id).exists():
        try:
            proj = _load_project(req.job_id)
            source_url = proj.source_url
            cap_text = build_default_caption(proj)
        except Exception:
            cap_text = ""

    caption_html = video_caption({"caption": cap_text, "source_url": source_url})
    try:
        await asyncio.to_thread(send_telegram_video_report, target, caption_html)
        return {"status": "sent", "message": "Đã gửi Telegram."}
    except ValueError as exc:
        raise HTTPException(400, "Kiểm tra cấu hình Telegram và tệp video.") from exc
    except Exception as exc:
        raise HTTPException(502, "Gửi Telegram thất bại. Kiểm tra bot và kết nối mạng.") from exc


# -------------------- PHỤC VỤ MEDIA & FRONTEND --------------------

@app.get("/media/{file_path:path}")
async def serve_media(file_path: str) -> FileResponse:
    target = (BASE_DIR / file_path).resolve()
    allowed = [
        (BASE_DIR / "assets").resolve(),
        JOBS_DIR.resolve(),
        OUTPUTS_DIR.resolve(),
        (BASE_DIR / "storage/temp_crops").resolve(),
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
        if full_path.startswith("api/") or full_path.startswith("media/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = FRONTEND_DIST_DIR / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(path=str(candidate))
        return FileResponse(path=str(FRONTEND_DIST_DIR / "index.html"))
