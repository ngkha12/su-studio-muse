"""Read the private report archive without putting GitHub credentials in the UI."""
import asyncio
import base64
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime

import httpx

from .store import STAFF, db

REPO = os.getenv("MUSE_REPORTS_REPO", "").strip()
TOKEN = os.getenv("MUSE_REPORTS_TOKEN", "").strip()
USE_GH = os.getenv("MUSE_REPORTS_USE_GH") == "1"
lock = asyncio.Lock()
status = {"repo": REPO, "updated": None, "error": None}


async def read(client, path):
    endpoint = f"repos/{REPO}/git/{path}"
    if TOKEN:
        response = await client.get("https://api.github.com/" + endpoint,
                                    headers={"Authorization": "Bearer " + TOKEN})
        response.raise_for_status()
        return response.json()
    if not USE_GH:
        raise ValueError("Missing GitHub credentials")
    command = [shutil.which("gh") or "/opt/homebrew/bin/gh", "api",
               "--hostname", "github.com", endpoint]
    raw = await asyncio.to_thread(subprocess.check_output, command,
                                  timeout=25, stderr=subprocess.DEVNULL)
    return json.loads(raw)


async def pull():
    if not REPO:
        return
    async with lock:
        try:
            if not re.fullmatch(r"[\w.-]+/[\w.-]+", REPO):
                raise ValueError("Invalid repository")
            async with httpx.AsyncClient(timeout=25) as client:
                tree = await read(client, "trees/main?recursive=1")
                if tree.get("truncated"):
                    raise ValueError("Incomplete tree")
                with db() as con:
                    seen = dict(con.execute("SELECT path,sha FROM reports WHERE repo=?", (REPO,)))
                    valid_agents = set(STAFF) | {
                        row[0] for row in con.execute("SELECT code FROM staff WHERE code IS NOT NULL")
                    }
                skipped = 0
                for entry in tree["tree"]:
                    path, sha = entry["path"], entry["sha"]
                    if (not path.startswith("reports/") or not path.endswith(".json")
                            or seen.get(path) == sha or entry["type"] != "blob"):
                        continue
                    if entry["size"] > 524288:
                        skipped += 1
                        continue
                    blob = await read(client, f"blobs/{sha}")
                    try:
                        payload = json.loads(base64.b64decode(blob["content"]))
                        stamp = datetime.fromisoformat(payload["received_at"]).timestamp()
                        agent = payload["agent"]
                        has_text = isinstance(payload.get("summary"), str) or isinstance(payload.get("content"), str)
                        if (not isinstance(agent, str)
                                or (agent not in valid_agents and not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", agent))
                                or not has_text):
                            raise ValueError()
                        data = json.dumps(payload, allow_nan=False)
                    except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
                        skipped += 1
                        continue
                    with db() as con:
                        con.execute("INSERT OR REPLACE INTO reports VALUES(?,?,?,?,?)",
                                    (REPO, path, sha, stamp, data))
                status.update(updated=time.time(), error=f"Bỏ qua {skipped} báo cáo sai định dạng." if skipped else None)
        except (OSError, subprocess.SubprocessError, httpx.HTTPError, ValueError, KeyError, TypeError):
            status["error"] = "Không đọc được GitHub. Kiểm tra mạng, tên repo và quyền đọc Contents."
