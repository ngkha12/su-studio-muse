"""Local dashboard persistence. Public views never select OAuth credentials."""
import json
import os
import sqlite3
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import AUTH_DIR

DB = AUTH_DIR / "dashboard.sqlite"
VN = timezone(timedelta(hours=7))
STAFF = {
    "threads": ("Muse", "Chief of Staff & Head of Threads Content", "#3a6db5"),
    "reddit": ("Rumi", "Reddit Channel Manager", "#d4633c"),
    "data": ("Atlas", "Data Content Lead", "#d9a02b"),
    "chess": ("Gambit", "Chess Content Lead", "#6c5fb3"),
    "trivia": ("Pip", "Trivia Content Lead", "#cf5a86"),
}


def today():
    return datetime.now(VN).date()


@contextmanager
def db():
    if os.getenv("VERCEL"):
        raise RuntimeError("SQLite is local only")
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()


def init():
    if os.getenv("VERCEL"):
        return
    DB.parent.mkdir(parents=True, exist_ok=True)
    DB.touch(mode=0o600, exist_ok=True)
    DB.chmod(0o600)
    with db() as con:
        con.executescript("""
          CREATE TABLE IF NOT EXISTS staff (
            id TEXT PRIMARY KEY, name TEXT, role TEXT, color TEXT, code TEXT);
          CREATE TABLE IF NOT EXISTS reports (
            repo TEXT, path TEXT, sha TEXT, received REAL, payload TEXT,
            PRIMARY KEY(repo,path));
          CREATE TABLE IF NOT EXISTS report_reads (
            repo TEXT, path TEXT, sha TEXT, PRIMARY KEY(repo,path));
          CREATE TABLE IF NOT EXISTS accounts (
            id TEXT PRIMARY KEY, credentials TEXT, name TEXT, avatar TEXT,
            videos TEXT DEFAULT '[]', updated REAL, error TEXT);
          CREATE TABLE IF NOT EXISTS history (
            account TEXT, day TEXT, followers INTEGER, likes INTEGER, posts INTEGER,
            views INTEGER, shares INTEGER,
            PRIMARY KEY(account,day));
        """)
        cols = {row["name"] for row in con.execute("PRAGMA table_info(staff)")}
        if "code" not in cols:
            con.execute("ALTER TABLE staff ADD COLUMN code TEXT")
        hcols = {row["name"] for row in con.execute("PRAGMA table_info(history)")}
        if "views" not in hcols:
            con.execute("ALTER TABLE history ADD COLUMN views INTEGER")
        if "shares" not in hcols:
            con.execute("ALTER TABLE history ADD COLUMN shares INTEGER")
        # Đổi màu mặc định cũ sang bảng màu mới, giữ nguyên màu người dùng đã tự chọn.
        palettes = (("#c4f82a", "#ff875c", "#5cdad2", "#b9a0ff", "#ff83b5"),
                    ("#467467", "#ba7458", "#6786a2", "#867699", "#bf9151"))
        version = con.execute("PRAGMA user_version").fetchone()[0]
        for previous in palettes[version:]:
            con.executemany("UPDATE staff SET color=? WHERE id=? AND color=?",
                            [(STAFF[key][2], key, old) for key, old in zip(STAFF, previous)])
        if version < len(palettes):
            con.execute(f"PRAGMA user_version={len(palettes)}")
        con.executemany("INSERT OR IGNORE INTO staff VALUES(?,?,?,?,?)",
                        [(key, *value, key) for key, value in STAFF.items()])
        con.execute("UPDATE staff SET code=id WHERE code IS NULL OR TRIM(code)=''")


def view(repo):
    with db() as con:
        staff = [dict(row) for row in con.execute("SELECT * FROM staff ORDER BY rowid")]
        reports = []
        for row in con.execute("""
                SELECT r.payload, r.path, r.sha, seen.sha IS NOT NULL AS is_read
                FROM reports r LEFT JOIN report_reads seen USING(repo,path,sha)
                WHERE r.repo=? ORDER BY r.received DESC, r.path DESC LIMIT 500""", (repo,)):
            reports.append({**json.loads(row["payload"]),
                            "_meta": {"path": row["path"], "sha": row["sha"], "read": bool(row["is_read"])}})
        accounts = []
        for row in con.execute("SELECT id,name,avatar,videos,updated,error FROM accounts ORDER BY rowid"):
            account = dict(row)
            account["videos"] = json.loads(account["videos"])
            account["history"] = [dict(entry) for entry in con.execute(
                """SELECT day,followers,likes,posts,views,shares FROM history
                WHERE account=? AND day>=? ORDER BY day""",
                (account["id"], (today() - timedelta(days=96)).isoformat()))]
            accounts.append(account)
        return dict(accounts=accounts, staff=staff, reports=reports, today=today().isoformat())


def backend():
    if os.getenv("VERCEL"):
        from . import cloud
        return cloud
    return sys.modules[__name__]


def save_profile(agent, profile):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if profile.code and con.execute("SELECT 1 FROM staff WHERE code=? AND id!=?",
                                        (profile.code, agent)).fetchone():
            return False
        con.execute("UPDATE staff SET name=?,role=?,color=?,code=COALESCE(?,code) WHERE id=?",
                    (profile.name, profile.role, profile.color, profile.code, agent))
        return True


def mark_read(repo, path, sha):
    with db() as con:
        con.execute("""INSERT OR REPLACE INTO report_reads(repo,path,sha)
                       SELECT repo,path,sha FROM reports WHERE repo=? AND path=? AND sha=?""",
                    (repo, path, sha))


def mark_read_batch(repo, refs=None):
    with db() as con:
        if refs:
            con.executemany("""INSERT OR REPLACE INTO report_reads(repo,path,sha)
                               SELECT repo,path,sha FROM reports WHERE repo=? AND path=? AND sha=?""",
                            [(repo, path, sha) for path, sha in refs])
        else:
            con.execute("""INSERT OR REPLACE INTO report_reads(repo,path,sha)
                           SELECT repo,path,sha FROM reports WHERE repo=?""",
                        (repo,))


def credentials(account=None):
    with db() as con:
        return [json.loads(row[0]) for row in con.execute(
            "SELECT credentials FROM accounts WHERE ? IS NULL OR id=?", (account, account))]


def save_credentials(auth, *, connect=False):
    with db() as con:
        if connect:
            con.execute("""INSERT INTO accounts(id, credentials) VALUES(?,?)
                           ON CONFLICT(id) DO UPDATE SET credentials=excluded.credentials""",
                        (auth["open_id"], json.dumps(auth)))
        else:
            con.execute("UPDATE accounts SET credentials=? WHERE id=?", (json.dumps(auth), auth["open_id"]))


def save_stats(account, user):
    with db() as con:
        con.execute("""INSERT INTO history(account,day,followers,likes,posts) VALUES(?,?,?,?,?)
                       ON CONFLICT(account,day) DO UPDATE SET
                         followers=excluded.followers,
                         likes=excluded.likes,
                         posts=MAX(COALESCE(history.posts,0), excluded.posts)""",
                    (account, today().isoformat(), user["follower_count"],
                     user["likes_count"], user["video_count"]))
        con.execute("UPDATE accounts SET name=?,avatar=?,updated=? WHERE id=?",
                    (user["display_name"], user.get("avatar_url"), time.time(), account))


def save_videos(account, items):
    total_views = sum(int(v.get("view_count") or 0) for v in items)
    total_shares = sum(int(v.get("share_count") or 0) for v in items)
    with db() as con:
        con.execute("UPDATE accounts SET videos=?,error=NULL WHERE id=?", (json.dumps(items), account))
        con.execute("""UPDATE history
                       SET views=?, shares=?, posts=MAX(COALESCE(posts,0), ?)
                       WHERE account=? AND day=?""",
                    (total_views, total_shares, len(items), account, today().isoformat()))


def save_error(account, error):
    with db() as con:
        con.execute("UPDATE accounts SET error=? WHERE id=?", (error, account))


def remove_account(account):
    with db() as con:
        con.execute("DELETE FROM accounts WHERE id=?", (account,))
        con.execute("DELETE FROM history WHERE account=?", (account,))
