"""Run against a local Firestore emulator only."""
import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.dashboard import github, routes, store


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST", "").startswith("127.0.0.1:"),
                     "Requires local Firestore emulator")
class CloudDashboardTests(unittest.TestCase):
    def setUp(self):
        from google.cloud import firestore
        from backend.dashboard import cloud, migrate
        self.cloud = cloud
        db = firestore.Client(project="demo-" + uuid.uuid4().hex[:15])
        self.enterContext(patch.object(cloud, "client", return_value=db))
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "DB", Path(tmp) / "backup"))
        store.init()
        with store.db() as source:
            migrate.migrate(source, "test/reports")
        self.enterContext(patch.dict(os.environ, VERCEL="1", MUSE_ARCHIVE_KEY="archive-only"))
        self.enterContext(patch.object(github, "REPO", "test/reports"))
        app = FastAPI()
        app.include_router(routes.router)
        app.include_router(routes.login)
        self.api = self.enterContext(TestClient(app, base_url="https://dashboard.test"))

    def test_delivery_read_revision_and_protection(self):
        url = "/api/dashboard"
        headers = {"X-Su-Dashboard": "1", "Authorization": "Bearer archive-only",
                   "X-Report-Path": "reports/2026/12/data-1.json"}
        body = dict(agent="data", summary="Chào", received_at="2026-12-19T03:04:05Z")
        self.assertIn(self.api.get(url, headers={"X-Su-Dashboard": "1"}).status_code, (401, 503))
        self.assertEqual(self.api.post(url + "/archive", json=body).status_code, 403)
        def send():
            reply = self.api.post(url + "/archive", headers=headers, json=body)
            self.assertEqual(reply.status_code, 200)
            return reply.json()["sha"]
        sha = send()
        with patch.object(routes, "_verify_firebase"):
            result = self.api.get(url, headers=headers)
            ref = result.json()["reports"][0]["_meta"]
            self.assertEqual(sha, ref["sha"])
            headers["If-None-Match"] = result.headers["ETag"]
            self.assertEqual(self.api.get(url, headers=headers).status_code, 304)
            self.api.post(url + "/reports/read", headers=headers, json=ref)
            send()
            self.assertTrue(self.api.get(url, headers=headers).json()["reports"][0]["_meta"]["read"])
            body["summary"] = "Sửa"
            send()
            self.assertFalse(self.api.get(url, headers=headers).json()["reports"][0]["_meta"]["read"])
            profile = dict(name="Test", role="Biên tập", color="#123abc", code="xyz")
            self.assertEqual(self.api.put(url+"/staff/threads", headers=headers, json=profile).status_code, 200)
            self.assertEqual(self.api.put(url+"/staff/chess", headers=headers, json=profile).status_code, 404)
            self.assertEqual(self.api.get(url, headers=headers).json()["staff"][0]["code"], "xyz")

    @patch.object(routes, "_verify_firebase")
    def test_mark_all_survives_reload_and_only_marks_current_repo(self, _verify):
        url = "/api/dashboard"
        headers = {"X-Su-Dashboard": "1", "Authorization": "Bearer test"}
        repo = github.REPO
        for i in range(14):
            self.cloud.save_report(repo, f"{i}.json", f"v{i}", i, "{}")
        self.cloud.save_report("another/repo", "0.json", "v0", 0, "{}")
        before = self.api.get(url, headers=headers)
        headers["If-None-Match"] = before.headers["ETag"]
        marked = self.api.post(url + "/reports/read-batch", headers=headers, json={"items": []})
        self.assertEqual(marked.status_code, 200)
        reloaded = self.api.get(url, headers=headers)
        self.assertEqual(reloaded.status_code, 200)
        rows = reloaded.json()["reports"]
        self.assertEqual(len(rows), 14)
        self.assertTrue(all(r["_meta"]["read"] for r in rows))
        self.assertFalse(self.cloud.view("another/repo")["reports"][0]["_meta"]["read"])
        self.cloud.save_report(repo, "0.json", "v0", 0, "{}")
        self.cloud.save_report(repo, "1.json", "edited", 1, "{}")
        self.cloud.save_report(repo, "new.json", "first", 20, "{}")
        unread = {r["_meta"]["path"] for r in self.api.get(url, headers=headers).json()["reports"]
                  if not r["_meta"]["read"]}
        self.assertEqual(unread, {"1.json", "new.json"})

    def test_new_instance_and_repeated_migration(self):
        from google.api_core.exceptions import AlreadyExists
        from google.cloud import firestore
        from backend.dashboard import migrate
        profile = routes.Profile(name="Muse 2", role="Biên tập", color="#123abc")
        self.cloud.save_profile("threads", profile)
        other = firestore.Client(project=self.cloud.client().project)
        with patch.object(self.cloud, "client", return_value=other):
            with patch.dict(os.environ, VERCEL=""), store.db() as source:
                with self.assertRaises(AlreadyExists):
                    migrate.migrate(source, "test/reports")
            self.assertEqual(self.cloud.view("test/reports")["staff"][0]["name"], profile.name)

    def test_tiktok(self):
        db = self.cloud
        db.save_credentials({"open_id": "account", "access_token": "private"}, connect=True)
        self.assertTrue(db.revision(check_tiktok=True)[1])
        self.assertFalse(db.revision(check_tiktok=True)[1])
        db.save_stats("account", dict(display_name="Su", follower_count=4, likes_count=6, video_count=1))
        db.save_videos("account", [{"id": "v1"}])
        db.save_error("account", "retry")
        public = db.view("test/reports")["accounts"]
        self.assertNotIn("private", json.dumps(public))
        self.assertEqual(public[0]["history"][0]["posts"], 1)
        self.assertEqual(public[0]["videos"][0]["id"], "v1")
        db.save_credentials({"open_id": "account", "access_token": "updated"})
        self.assertEqual(db.credentials()[0]["access_token"], "updated")
        db.remove_account("account")
        self.assertEqual(db.credentials(), [])
        self.assertEqual(list(db.account_ref("account").collection("history").stream()), [])
