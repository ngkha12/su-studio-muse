"""Firestore for Su Studio. Clients go through the authenticated API only."""
import hashlib
import json
import os
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from datetime import timedelta

from google.auth import identity_pool
from google.auth.transport.requests import Request
from google.cloud import firestore

from .store import STAFF, today

PROJECT = os.getenv("FIREBASE_PROJECT_ID", "su-stu")
PROVIDER = ("//iam.googleapis.com/projects/915062767315/locations/global/"
            "workloadIdentityPools/su-vercel/providers/su-dashboard")


oidc = ContextVar("vercel_oidc", default="")
_SHARED_CLIENT = None
_CLIENT_LOCK = threading.Lock()


class VercelToken(identity_pool.SubjectTokenSupplier):
    def get_subject_token(self, context, request):
        token = oidc.get()
        if not token:
            raise RuntimeError("Missing Vercel workload identity")
        return token


def client():
    """Tái sử dụng 1 Firestore client ấm xuyên suốt các request để tránh lặp lại STS + gRPC handshake."""
    global _SHARED_CLIENT
    if _SHARED_CLIENT is not None:
        return _SHARED_CLIENT
    with _CLIENT_LOCK:
        if _SHARED_CLIENT is None:
            if not oidc.get():
                raise RuntimeError("Missing Vercel workload identity")
            credentials = identity_pool.Credentials(
                audience=os.getenv("FIRESTORE_PROVIDER", PROVIDER),
                subject_token_type="urn:ietf:params:oauth:token-type:jwt",
                token_url="https://sts.googleapis.com/v1/token",
                subject_token_supplier=VercelToken(),
                scopes=["https://www.googleapis.com/auth/cloud-platform"],
            )
            credentials.refresh(Request())
            _SHARED_CLIENT = firestore.Client(project=PROJECT, credentials=credentials)
    return _SHARED_CLIENT


def root():
    return client().document("studio/dashboard")


@firestore.transactional
def _claim_sync(tx, now):
    # Multiple tabs and function instances may poll at the same time.
    meta = root().get(transaction=tx).to_dict()
    if now - meta.get("last_check", 0) < 3600:
        return False
    tx.update(root(), {"last_check": now})
    return True


def revision_meta(check_tiktok=False):
    snap = root().get()
    if not snap.exists:
        raise RuntimeError("Migrate the dashboard before serving traffic")
    meta = snap.to_dict()
    now = time.time()
    due = (check_tiktok and meta.get("has_channels", False)
           and now - meta.get("last_check", 0) >= 3600)
    return snap.update_time.isoformat(), due and _claim_sync(client().transaction(), now), meta


def revision(check_tiktok=False):
    version, due, _ = revision_meta(check_tiktok=check_tiktok)
    return version, due


def touch(batch, **fields):
    batch.update(root(), {"changed": firestore.SERVER_TIMESTAMP, **fields})


def reports(repo):
    return root().collection("archives").document(
        hashlib.sha256(repo.encode()).hexdigest()).collection("reports")


def report_ref(repo, path):
    return reports(repo).document(hashlib.sha256(path.encode()).hexdigest())


@firestore.transactional
def _edit(tx, agent, profile):
    staff = root().get(transaction=tx).get("staff")
    if profile.code and any(k != agent and item["code"] == profile.code for k, item in staff.items()):
        return False
    staff[agent].update(profile.model_dump(exclude_none=True))
    touch(tx, staff=staff)
    return True


def save_profile(agent, profile):
    return _edit(client().transaction(), agent, profile)


@firestore.transactional
def _mark(tx, ref, sha):
    doc = ref.get(transaction=tx)
    if doc.exists and doc.get("sha") == sha:
        tx.update(ref, {"read_sha": sha})
        touch(tx)


def mark_read(repo, path, sha):
    _mark(client().transaction(), report_ref(repo, path), sha)


def mark_read_batch(repo, refs=None):
    db_client = client()
    if refs:
        requested = {report_ref(repo, path): sha for path, sha in refs}
        docs = db_client.get_all(list(requested), field_paths=["sha", "read_sha"])
    else:
        docs = reports(repo).select(["sha", "read_sha"]).stream()
    batch = db_client.batch()
    changed = 0
    for snap in docs:
        row = snap.to_dict() or {}
        sha = row.get("sha")
        if not sha or row.get("read_sha") == sha or (refs and requested.get(snap.reference) != sha):
            continue
        batch.update(snap.reference, {"read_sha": sha})
        changed += 1
        if changed == 499:  # Reserve one write for the dashboard revision.
            touch(batch)
            batch.commit()
            batch = db_client.batch()
            changed = 0
    if changed:
        touch(batch)
        batch.commit()


def save_report(repo, path, sha, stamp, payload):
    ref = report_ref(repo, path)
    batch = client().batch()
    batch.set(ref, dict(path=path, sha=sha, received=stamp, payload=payload), merge=True)
    touch(batch, synced=time.time())
    batch.commit()
    if ref.get().get("sha") != sha:
        raise RuntimeError("Report changed during delivery")


def account_ref(account):
    return root().collection("accounts").document(hashlib.sha256(account.encode()).hexdigest())


def credentials(account=None):
    docs = ([account_ref(account).get()] if account else
            root().collection("accounts").select(["credentials"]).stream())
    return [snap.get("credentials") for snap in docs if snap.exists]


def save_credentials(auth, *, connect=False):
    ref = account_ref(auth["open_id"])
    batch = client().batch()
    if connect:
        batch.set(ref, {"id": auth["open_id"], "credentials": auth}, merge=True)
    else:
        batch.update(ref, {"credentials": auth})
    touch(batch, has_channels=True)
    batch.commit()


def save_stats(account, user):
    ref = account_ref(account)
    batch = client().batch()
    day = today().isoformat()
    batch.set(ref.collection("history").document(day),
              dict(day=day, followers=user["follower_count"], likes=user["likes_count"],
                   posts=user["video_count"]),
              merge=True)
    batch.update(ref, dict(name=user["display_name"], avatar=user.get("avatar_url"), updated=time.time()))
    touch(batch)
    batch.commit()


def video_chunks(items):
    # Stay below Firestore's 1 MiB document limit even for long video lists.
    data = zlib.compress(json.dumps(items, ensure_ascii=False).encode())
    return [data[i:i + 800000] for i in range(0, len(data), 800000)]


def save_videos(account, items):
    ref = account_ref(account)
    chunks = video_chunks(items)
    total_views = sum(int(v.get("view_count") or 0) for v in items)
    total_shares = sum(int(v.get("share_count") or 0) for v in items)
    day = today().isoformat()
    batch = client().batch()
    snap = ref.get(field_paths=["chunks"])
    previous = snap.to_dict().get("chunks", 0)
    for index, chunk in enumerate(chunks):
        batch.set(ref.collection("videos").document(str(index)), {"data": chunk})
    for index in range(len(chunks), previous):
        batch.delete(ref.collection("videos").document(str(index)))
    # Lưu tổng lượt xem & chia sẻ vào snapshot ngày hôm nay để tính đúng biến động so với hôm qua.
    batch.set(ref.collection("history").document(day),
              dict(day=day, views=total_views, shares=total_shares),
              merge=True)
    batch.update(ref, {"chunks": len(chunks), "error": None},
                 option=client().write_option(last_update_time=snap.update_time))
    touch(batch)
    batch.commit()


def mark_synced():
    root().update({"last_check": time.time(), "changed": firestore.SERVER_TIMESTAMP})


def save_error(account, error):
    batch = client().batch()
    batch.update(account_ref(account), {"error": error})
    touch(batch)
    batch.commit()


def remove_account(account):
    client().recursive_delete(account_ref(account))
    batch = client().batch()
    touch(batch, has_channels=any(root().collection("accounts").limit(1).stream()))
    batch.commit()


def view(repo, meta=None):
    """Đọc song song reports, accounts, videos và history trên Firestore để giảm tối đa thời gian chờ."""
    db_client = client()
    root_doc = db_client.document("studio/dashboard")
    rep_col = root_doc.collection("archives").document(
        hashlib.sha256(repo.encode()).hexdigest()).collection("reports")
    cutoff = (today() - timedelta(days=96)).isoformat()
    public = ["id", "name", "avatar", "updated", "error"]

    def _load_meta():
        return meta if meta is not None else root_doc.get().to_dict()

    def _load_reports():
        items = []
        for doc in rep_col.order_by("received", direction="DESCENDING").limit(200).stream():
            row = doc.to_dict()
            items.append({**json.loads(row["payload"]), "_meta": {
                "path": row["path"], "sha": row["sha"], "read": row.get("read_sha") == row["sha"]}})
        return items

    def _load_accounts_list():
        return list(root_doc.collection("accounts").select(public + ["chunks"]).stream())

    def _hydrate_account(doc):
        row = doc.to_dict()
        entry = {k: row.get(k) for k in public}
        ref = doc.reference
        with ThreadPoolExecutor(max_workers=2) as sub_pool:
            f_vid = sub_pool.submit(
                lambda: ({int(d.id): d.get("data") for d in ref.collection("videos").stream()}
                         if row.get("chunks") else {})
            )
            f_his = sub_pool.submit(
                lambda: [d.to_dict() for d in ref.collection("history").order_by("day")
                         .start_at({"day": cutoff}).stream()]
            )
            parts = f_vid.result()
            entry["videos"] = (json.loads(zlib.decompress(b"".join(parts[i] for i in range(row["chunks"]))))
                               if row.get("chunks") else [])
            entry["history"] = f_his.result()
        return entry

    with ThreadPoolExecutor(max_workers=4) as pool:
        f_meta = pool.submit(_load_meta)
        f_reports = pool.submit(_load_reports)
        f_acc_docs = pool.submit(_load_accounts_list)
        meta_data = f_meta.result()
        acc_docs = f_acc_docs.result()
        if acc_docs:
            accounts = list(pool.map(_hydrate_account, acc_docs))
        else:
            accounts = []
        items = f_reports.result()

    staff = [meta_data["staff"][key] for key in STAFF]
    return dict(accounts=accounts, staff=staff, reports=items, today=today().isoformat(),
                github=dict(repo=repo, updated=meta_data.get("synced"), error=None))
