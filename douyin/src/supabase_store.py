"""Tầng 2: Lưu trữ chuỗi thời gian & hàng đợi Douyin trên Supabase (có fallback SQLite local)."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, Optional
from uuid import UUID, uuid4

import httpx

from .config import DouyinSettings


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_short_code(aweme_id: str) -> str:
    """Tạo mã duyệt ngắn dễ gõ trên Telegram, ví dụ DY-7K2M9A (cố định theo aweme_id)."""
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    digest = hashlib.sha256(str(aweme_id).encode("utf-8")).digest()
    chars = "".join(alphabet[b % len(alphabet)] for b in digest[:6])
    return f"DY-{chars}"


class BaseDouyinStore:
    """Giao diện lưu trữ chung cho cả Supabase REST và SQLite cục bộ."""

    backend_name: str = "base"

    def upsert_video(self, video: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def insert_snapshot(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def insert_hot_terms(self, terms: list[dict[str, Any]]) -> int:
        raise NotImplementedError

    def get_video(self, aweme_id: str) -> Optional[dict[str, Any]]:
        raise NotImplementedError

    def get_video_by_short_code(self, short_code: str) -> Optional[dict[str, Any]]:
        raise NotImplementedError

    def list_videos(
        self,
        *,
        statuses: Optional[list[str]] = None,
        niche: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        raise NotImplementedError

    def get_snapshots_since(self, aweme_id: str, since_iso: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    def update_video_fields(self, aweme_id: str, fields: dict[str, Any]) -> Optional[dict[str, Any]]:
        raise NotImplementedError

    def list_hot_terms_since(self, since_iso: str, board: Optional[str] = None) -> list[dict[str, Any]]:
        raise NotImplementedError

    def log_crawl_run(
        self,
        *,
        run_kind: str,
        status: str,
        videos_seen: int = 0,
        shortlisted_count: int = 0,
        notes: str = "",
    ) -> dict[str, Any]:
        raise NotImplementedError


class SupabaseDouyinStore(BaseDouyinStore):
    """Lưu dữ liệu trực tiếp lên Supabase qua REST API bằng quyền Muse (không dùng service_role)."""

    backend_name = "supabase"

    def __init__(self, settings: DouyinSettings) -> None:
        self.settings = settings
        url = httpx.URL(settings.supabase_url)
        if url.scheme != "https" or not url.host or url.userinfo or url.query or url.fragment:
            raise ValueError("SUPABASE_URL phải là URL gốc HTTPS hợp lệ của dự án.")
        if not settings.supabase_publishable_key.startswith("sb_publishable_"):
            raise ValueError("Chỉ dùng SUPABASE_PUBLISHABLE_KEY dạng sb_publishable_… (không dùng service_role).")

        self._client = httpx.Client(
            base_url=settings.supabase_url,
            headers={"apikey": settings.supabase_publishable_key},
            timeout=25.0,
        )
        self.agent_uid = self._authenticate()

    def _authenticate(self) -> str:
        """Hỗ trợ cả 2 chuẩn đăng nhập Su Studio: MUSE_CONNECTOR_KEY hoặc MUSE_EMAIL/PASSWORD."""
        if self.settings.muse_connector_key:
            resp = self._client.post(
                "/functions/v1/muse-auth",
                headers={"Authorization": f"Bearer {self.settings.muse_connector_key}"},
            )
            resp.raise_for_status()
            data = resp.json()
            access_token = data["access_token"]
            uid = str(UUID(data["user_id"]))
        else:
            resp = self._client.post(
                "/auth/v1/token?grant_type=password",
                json={
                    "email": self.settings.muse_email,
                    "password": self.settings.muse_password,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            access_token = data["access_token"]
            uid = str(UUID(data["user"]["id"]))

        self._client.headers.update(
            {
                "Authorization": f"Bearer {access_token}",
                "Prefer": "return=representation",
            }
        )
        # Kiểm tra tài khoản đã được cấp quyền trong public.agents và cập nhật last_seen
        check = self._client.patch(
            "/rest/v1/agents",
            params={"id": f"eq.{uid}"},
            json={"last_seen": "now"},
        )
        check.raise_for_status()
        if not check.json():
            raise ValueError("Tài khoản Muse chưa có trong bảng public.agents.")
        return uid

    def close(self) -> None:
        self._client.close()

    def upsert_video(self, video: dict[str, Any]) -> dict[str, Any]:
        payload = dict(video)
        payload.setdefault("short_code", make_short_code(str(payload["aweme_id"])))
        payload["last_crawled_at"] = payload.get("last_crawled_at") or utc_now_iso()
        resp = self._client.post(
            "/rest/v1/douyin_videos",
            params={"on_conflict": "aweme_id"},
            headers={"Prefer": "resolution=merge-duplicates,return=representation"},
            json=payload,
        )
        resp.raise_for_status()
        rows = resp.json()
        return rows[0] if rows else payload

    def insert_snapshot(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        payload = dict(snapshot)
        payload.setdefault("captured_at", utc_now_iso())
        resp = self._client.post("/rest/v1/douyin_snapshots", json=payload)
        resp.raise_for_status()
        rows = resp.json()
        return rows[0] if rows else payload

    def insert_hot_terms(self, terms: list[dict[str, Any]]) -> int:
        if not terms:
            return 0
        now_iso = utc_now_iso()
        batch = []
        for t in terms:
            item = dict(t)
            item.setdefault("captured_at", now_iso)
            batch.append(item)
        resp = self._client.post("/rest/v1/douyin_hot_terms", json=batch)
        resp.raise_for_status()
        return len(resp.json())

    def get_video(self, aweme_id: str) -> Optional[dict[str, Any]]:
        resp = self._client.get(
            "/rest/v1/douyin_videos",
            params={"aweme_id": f"eq.{aweme_id}", "limit": "1"},
        )
        resp.raise_for_status()
        rows = resp.json()
        return rows[0] if rows else None

    def get_video_by_short_code(self, short_code: str) -> Optional[dict[str, Any]]:
        code = short_code.strip().upper()
        if not code.startswith("DY-"):
            code = f"DY-{code}"
        resp = self._client.get(
            "/rest/v1/douyin_videos",
            params={"short_code": f"eq.{code}", "limit": "1"},
        )
        resp.raise_for_status()
        rows = resp.json()
        return rows[0] if rows else None

    def list_videos(
        self,
        *,
        statuses: Optional[list[str]] = None,
        niche: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        params: dict[str, str] = {
            "order": "viral_score.desc,last_crawled_at.desc",
            "limit": str(limit),
        }
        if statuses:
            params["status"] = f"in.({','.join(statuses)})"
        if niche:
            params["niche"] = f"eq.{niche}"
        resp = self._client.get("/rest/v1/douyin_videos", params=params)
        resp.raise_for_status()
        return resp.json()

    def get_snapshots_since(self, aweme_id: str, since_iso: str) -> list[dict[str, Any]]:
        resp = self._client.get(
            "/rest/v1/douyin_snapshots",
            params={
                "aweme_id": f"eq.{aweme_id}",
                "captured_at": f"gte.{since_iso}",
                "order": "captured_at.asc",
                "limit": "500",
            },
        )
        resp.raise_for_status()
        return resp.json()

    def update_video_fields(self, aweme_id: str, fields: dict[str, Any]) -> Optional[dict[str, Any]]:
        resp = self._client.patch(
            "/rest/v1/douyin_videos",
            params={"aweme_id": f"eq.{aweme_id}"},
            json=fields,
        )
        resp.raise_for_status()
        rows = resp.json()
        return rows[0] if rows else None

    def list_hot_terms_since(self, since_iso: str, board: Optional[str] = None) -> list[dict[str, Any]]:
        params: dict[str, str] = {
            "captured_at": f"gte.{since_iso}",
            "order": "captured_at.desc,rank_pos.asc",
            "limit": "300",
        }
        if board:
            params["board"] = f"eq.{board}"
        resp = self._client.get("/rest/v1/douyin_hot_terms", params=params)
        resp.raise_for_status()
        return resp.json()

    def log_crawl_run(
        self,
        *,
        run_kind: str,
        status: str,
        videos_seen: int = 0,
        shortlisted_count: int = 0,
        notes: str = "",
    ) -> dict[str, Any]:
        now_iso = utc_now_iso()
        resp = self._client.post(
            "/rest/v1/douyin_crawl_runs",
            json={
                "run_kind": run_kind,
                "status": status,
                "videos_seen": videos_seen,
                "shortlisted_count": shortlisted_count,
                "notes": notes[:1000] if notes else None,
                "finished_at": now_iso,
            },
        )
        resp.raise_for_status()
        rows = resp.json()
        return rows[0] if rows else {}


class SQLiteDouyinStore(BaseDouyinStore):
    """Lưu trữ SQLite cục bộ (dùng để test offline hoặc fallback khi chưa nối Supabase)."""

    backend_name = "sqlite"

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            create table if not exists douyin_videos (
                aweme_id text primary key,
                short_code text not null unique,
                niche text not null default 'general',
                source_kind text not null default 'search',
                source_query text,
                author_sec_uid text,
                author_name text,
                author_followers integer not null default 0,
                title text not null default '',
                hashtags text not null default '[]',
                music_title text,
                duration_seconds integer,
                published_at text,
                share_url text not null,
                cover_url text,
                download_url text,
                latest_digg_count integer not null default 0,
                latest_comment_count integer not null default 0,
                latest_collect_count integer not null default 0,
                latest_share_count integer not null default 0,
                latest_play_count integer not null default 0,
                weighted_engagement real not null default 0,
                velocity_1h real not null default 0,
                velocity_24h real not null default 0,
                velocity_7d real not null default 0,
                low_fan_ratio real not null default 0,
                deep_engage_ratio real not null default 0,
                viral_score real not null default 0,
                status text not null default 'discovered',
                assigned_agent_id text,
                summary_vi text,
                hook_vi text,
                local_dir text,
                telegram_message_id integer,
                tiktok_video_id text,
                error_message text,
                first_seen_at text not null,
                last_crawled_at text not null,
                approved_at text,
                updated_at text not null
            );

            create table if not exists douyin_snapshots (
                id integer primary key autoincrement,
                aweme_id text not null,
                captured_at text not null,
                digg_count integer not null default 0,
                comment_count integer not null default 0,
                collect_count integer not null default 0,
                share_count integer not null default 0,
                play_count integer not null default 0,
                author_followers integer not null default 0,
                weighted_engagement real not null default 0
            );
            create index if not exists idx_snap_vid_time on douyin_snapshots (aweme_id, captured_at);

            create table if not exists douyin_hot_terms (
                id integer primary key autoincrement,
                captured_at text not null,
                board text not null default 'hot',
                rank_pos integer not null,
                word text not null,
                hot_value integer not null default 0,
                label text,
                sentence_id text
            );

            create table if not exists douyin_crawl_runs (
                id text primary key,
                run_kind text not null,
                status text not null,
                videos_seen integer not null default 0,
                shortlisted_count integer not null default 0,
                notes text,
                started_at text not null,
                finished_at text
            );
            """
        )
        self._conn.commit()

    def _row_to_dict(self, row: Optional[sqlite3.Row]) -> Optional[dict[str, Any]]:
        if row is None:
            return None
        d = dict(row)
        if "hashtags" in d and isinstance(d["hashtags"], str):
            try:
                d["hashtags"] = json.loads(d["hashtags"])
            except Exception:
                d["hashtags"] = []
        return d

    def upsert_video(self, video: dict[str, Any]) -> dict[str, Any]:
        aweme_id = str(video["aweme_id"])
        existing = self.get_video(aweme_id)
        now_iso = utc_now_iso()
        merged: dict[str, Any] = dict(existing or {})
        merged.update(video)
        merged["aweme_id"] = aweme_id
        merged.setdefault("short_code", make_short_code(aweme_id))
        merged.setdefault("niche", "general")
        merged.setdefault("source_kind", "search")
        merged.setdefault("author_followers", 0)
        merged.setdefault("title", "")
        merged.setdefault("hashtags", [])
        merged.setdefault("latest_digg_count", 0)
        merged.setdefault("latest_comment_count", 0)
        merged.setdefault("latest_collect_count", 0)
        merged.setdefault("latest_share_count", 0)
        merged.setdefault("latest_play_count", 0)
        merged.setdefault("weighted_engagement", 0.0)
        merged.setdefault("velocity_1h", 0.0)
        merged.setdefault("velocity_24h", 0.0)
        merged.setdefault("velocity_7d", 0.0)
        merged.setdefault("low_fan_ratio", 0.0)
        merged.setdefault("deep_engage_ratio", 0.0)
        merged.setdefault("viral_score", 0.0)
        merged.setdefault("status", "discovered")
        merged.setdefault("first_seen_at", now_iso)
        merged["last_crawled_at"] = video.get("last_crawled_at") or now_iso
        merged["updated_at"] = now_iso

        # Không ghi đè ngược trạng thái khi video đã vào quy trình duyệt/sản xuất
        if existing and existing.get("status") not in ("discovered", None) and "status" not in video:
            merged["status"] = existing["status"]

        cols = [
            "aweme_id", "short_code", "niche", "source_kind", "source_query",
            "author_sec_uid", "author_name", "author_followers", "title", "hashtags",
            "music_title", "duration_seconds", "published_at", "share_url", "cover_url",
            "download_url", "latest_digg_count", "latest_comment_count", "latest_collect_count",
            "latest_share_count", "latest_play_count", "weighted_engagement", "velocity_1h",
            "velocity_24h", "velocity_7d", "low_fan_ratio", "deep_engage_ratio", "viral_score",
            "status", "assigned_agent_id", "summary_vi", "hook_vi", "local_dir",
            "telegram_message_id", "tiktok_video_id", "error_message", "first_seen_at",
            "last_crawled_at", "approved_at", "updated_at",
        ]
        values = []
        for c in cols:
            val = merged.get(c)
            if c == "hashtags":
                val = json.dumps(val or [], ensure_ascii=False)
            values.append(val)

        placeholders = ", ".join(["?"] * len(cols))
        updates = ", ".join(f"{c}=excluded.{c}" for c in cols if c != "aweme_id")
        self._conn.execute(
            f"insert into douyin_videos ({', '.join(cols)}) values ({placeholders}) "
            f"on conflict(aweme_id) do update set {updates}",
            values,
        )
        self._conn.commit()
        return self.get_video(aweme_id) or merged

    def insert_snapshot(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        captured = snapshot.get("captured_at") or utc_now_iso()
        cur = self._conn.execute(
            """
            insert into douyin_snapshots (
                aweme_id, captured_at, digg_count, comment_count, collect_count,
                share_count, play_count, author_followers, weighted_engagement
            ) values (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(snapshot["aweme_id"]),
                captured,
                int(snapshot.get("digg_count", 0)),
                int(snapshot.get("comment_count", 0)),
                int(snapshot.get("collect_count", 0)),
                int(snapshot.get("share_count", 0)),
                int(snapshot.get("play_count", 0)),
                int(snapshot.get("author_followers", 0)),
                float(snapshot.get("weighted_engagement", 0.0)),
            ),
        )
        self._conn.commit()
        out = dict(snapshot)
        out["id"] = cur.lastrowid
        out["captured_at"] = captured
        return out

    def insert_hot_terms(self, terms: list[dict[str, Any]]) -> int:
        if not terms:
            return 0
        now_iso = utc_now_iso()
        rows = [
            (
                t.get("captured_at") or now_iso,
                t.get("board", "hot"),
                int(t.get("rank_pos", idx + 1)),
                str(t["word"]),
                int(t.get("hot_value", 0)),
                t.get("label"),
                t.get("sentence_id"),
            )
            for idx, t in enumerate(terms)
            if t.get("word")
        ]
        self._conn.executemany(
            """
            insert into douyin_hot_terms (captured_at, board, rank_pos, word, hot_value, label, sentence_id)
            values (?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        self._conn.commit()
        return len(rows)

    def get_video(self, aweme_id: str) -> Optional[dict[str, Any]]:
        row = self._conn.execute(
            "select * from douyin_videos where aweme_id = ?", (str(aweme_id),)
        ).fetchone()
        return self._row_to_dict(row)

    def get_video_by_short_code(self, short_code: str) -> Optional[dict[str, Any]]:
        code = short_code.strip().upper()
        if not code.startswith("DY-"):
            code = f"DY-{code}"
        row = self._conn.execute(
            "select * from douyin_videos where short_code = ?", (code,)
        ).fetchone()
        return self._row_to_dict(row)

    def list_videos(
        self,
        *,
        statuses: Optional[list[str]] = None,
        niche: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if statuses:
            clauses.append(f"status in ({','.join(['?'] * len(statuses))})")
            params.extend(statuses)
        if niche:
            clauses.append("niche = ?")
            params.append(niche)
        where = f"where {' and '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = self._conn.execute(
            f"select * from douyin_videos {where} order by viral_score desc, last_crawled_at desc limit ?",
            params,
        ).fetchall()
        return [self._row_to_dict(r) for r in rows if r is not None]

    def get_snapshots_since(self, aweme_id: str, since_iso: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            select * from douyin_snapshots
            where aweme_id = ? and captured_at >= ?
            order by captured_at asc
            """,
            (str(aweme_id), since_iso),
        ).fetchall()
        return [dict(r) for r in rows]

    def update_video_fields(self, aweme_id: str, fields: dict[str, Any]) -> Optional[dict[str, Any]]:
        if not fields:
            return self.get_video(aweme_id)
        patch = dict(fields)
        now_iso = utc_now_iso()
        patch["updated_at"] = now_iso
        if patch.get("status") == "approved" and "approved_at" not in patch:
            patch["approved_at"] = now_iso
        assignments = []
        values: list[Any] = []
        for k, v in patch.items():
            assignments.append(f"{k} = ?")
            values.append(json.dumps(v, ensure_ascii=False) if k == "hashtags" else v)
        values.append(str(aweme_id))
        self._conn.execute(
            f"update douyin_videos set {', '.join(assignments)} where aweme_id = ?",
            values,
        )
        self._conn.commit()
        return self.get_video(aweme_id)

    def list_hot_terms_since(self, since_iso: str, board: Optional[str] = None) -> list[dict[str, Any]]:
        if board:
            rows = self._conn.execute(
                "select * from douyin_hot_terms where captured_at >= ? and board = ? "
                "order by captured_at desc, rank_pos asc limit 300",
                (since_iso, board),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "select * from douyin_hot_terms where captured_at >= ? "
                "order by captured_at desc, rank_pos asc limit 300",
                (since_iso,),
            ).fetchall()
        return [dict(r) for r in rows]

    def log_crawl_run(
        self,
        *,
        run_kind: str,
        status: str,
        videos_seen: int = 0,
        shortlisted_count: int = 0,
        notes: str = "",
    ) -> dict[str, Any]:
        run_id = str(uuid4())
        now_iso = utc_now_iso()
        self._conn.execute(
            """
            insert into douyin_crawl_runs (id, run_kind, status, videos_seen, shortlisted_count, notes, started_at, finished_at)
            values (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (run_id, run_kind, status, videos_seen, shortlisted_count, notes, now_iso, now_iso),
        )
        self._conn.commit()
        return {
            "id": run_id,
            "run_kind": run_kind,
            "status": status,
            "videos_seen": videos_seen,
            "shortlisted_count": shortlisted_count,
            "notes": notes,
            "started_at": now_iso,
        }


def build_store(settings: DouyinSettings) -> BaseDouyinStore:
    """Ưu tiên Supabase khi đủ thông tin đăng nhập Muse; tự fallback SQLite nếu chỉ định local/dev."""
    mode = settings.store_backend
    if mode == "supabase":
        return SupabaseDouyinStore(settings)
    if mode == "sqlite":
        return SQLiteDouyinStore(settings.sqlite_path)
    if settings.has_supabase_creds:
        return SupabaseDouyinStore(settings)
    return SQLiteDouyinStore(settings.sqlite_path)
