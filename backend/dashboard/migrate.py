"""One-time, create-only SQLite import. Run with python -m backend.dashboard.migrate."""
import argparse
import json
import sqlite3
import subprocess
import time
from pathlib import Path

from google.cloud import firestore
from google.oauth2.credentials import Credentials

from . import cloud, store


def migrate(source, repo):
    # A single atomic create batch. Never merge an old backup into a live installation.
    staff = {row["id"]: dict(row) for row in source.execute("SELECT * FROM staff")}
    if set(staff) != set(store.STAFF):
        raise ValueError("Incomplete staff table")
    batch = cloud.client().batch()
    has_channels = bool(source.execute("SELECT 1 FROM accounts LIMIT 1").fetchone())
    batch.create(cloud.root(), {"staff": staff, "synced": time.time(), "has_channels": has_channels,
                                "changed": firestore.SERVER_TIMESTAMP})
    for row in source.execute("""SELECT r.*, s.sha AS read_sha FROM reports r
                                LEFT JOIN report_reads s USING(repo,path)"""):
        payload = json.dumps(json.loads(row["payload"]), ensure_ascii=False, allow_nan=False)
        batch.create(cloud.report_ref(row["repo"], row["path"]),
                     dict(path=row["path"], sha=row["sha"], received=row["received"],
                          read_sha=row["read_sha"], payload=payload))
    for row in source.execute("SELECT * FROM accounts"):
        ref = cloud.account_ref(row["id"])
        chunks = cloud.video_chunks(json.loads(row["videos"]))
        batch.create(ref, {**{k: row[k] for k in ("id", "name", "avatar", "updated", "error")},
                           "credentials": json.loads(row["credentials"]), "chunks": len(chunks)})
        for index, data in enumerate(chunks):
            batch.create(ref.collection("videos").document(str(index)), {"data": data})
    for row in source.execute("SELECT * FROM history"):
        ref = cloud.account_ref(row["account"]).collection("history").document(row["day"])
        batch.create(ref, {k: row[k] for k in ("day", "followers", "likes", "posts")})
    batch.commit()
    result = cloud.view(repo)
    print("Imported", {key: len(result[key]) for key in ("staff", "accounts", "reports")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--project", required=True)
    args = parser.parse_args()
    if args.project != cloud.PROJECT:
        parser.error("Project must match FIREBASE_PROJECT_ID")
    token = subprocess.check_output(["gcloud", "auth", "print-access-token"], text=True).strip()
    db = firestore.Client(project=args.project, credentials=Credentials(token))
    cloud.client = lambda: db
    with sqlite3.connect(args.backup.resolve().as_uri() + "?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity check failed")
        migrate(con, args.repo)
