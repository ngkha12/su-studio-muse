import asyncio
import base64
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.dashboard import github, routes, store, tiktok

HEADERS = {"x-su-dashboard": "1"}
URL = "/api/dashboard"


def response(data):
    return httpx.Response(200, json=data, request=httpx.Request("GET", "https://example.com"))


def grant(account, sequence=1):
    return {"open_id": account, "scope": tiktok.SCOPES, "refresh_expires_in": 36000,
            "expires_in": 7200, "access_token": "access-private-" + str(sequence),
            "refresh_token": "refresh-private-" + str(sequence)}


class DashboardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(store, "DB", Path(tmp.name) / "stats.db"))
        self.enterContext(patch.object(github, "REPO", ""))
        self.enterContext(patch.object(github, "status", {}))
        self.enterContext(patch.multiple(tiktok, KEY="key", SECRET="not-for-display",
                                         sessions={}, lock=asyncio.Lock()))
        app = FastAPI()
        app.include_router(routes.router)
        app.include_router(routes.login)
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1:8000"))

    def test_local_guard_profiles_and_config(self):
        client = self.client
        self.assertEqual(client.get(URL).status_code, 403)
        client.headers.update(HEADERS)
        self.assertEqual(client.get(URL, headers={"origin": "https://external.example"}).status_code, 403)
        self.assertEqual(client.get(URL, headers={"host": "other.test"}).status_code, 403)
        profile = dict(name="Muse", role="Biên tập", color="#cc9988", code="muse-01")
        self.assertEqual(client.put(URL + "/staff/threads", json=profile).status_code, 200)
        self.assertEqual(client.put(URL + "/staff/chess", json=profile).status_code, 404)
        self.assertEqual(client.put(URL + "/staff/threads", json={**profile, "name": " "}).status_code, 422)
        self.assertEqual(client.get(URL).json()["staff"][0], {"id": "threads", **profile})
        with patch.object(tiktok, "update_env_file") as save:
            path = URL + "/tiktok/app"
            self.assertEqual(client.put(path, json=dict(key="id", secret="x\ny")).status_code, 422)
            res = client.put(path, json=dict(key="client", secret="sensitive"))
            save.assert_called_once_with({"TIKTOK_CLIENT_KEY": "client", "TIKTOK_CLIENT_SECRET": "sensitive"})
            self.assertNotIn("sensitive", res.text)

    def test_desktop_auth_state_and_pkce(self):
        client = self.client
        client.headers.update(HEADERS)
        def start():
            url = client.post(URL + "/tiktok/start").json()["url"]
            return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}

        def callback(state):
            r = client.get(tiktok.CALLBACK, params={"state": state, "code": "a+b"}, follow_redirects=False)
            self.assertEqual(r.status_code, 303)
            return r.headers["location"]

        with patch.object(tiktok, "collect", new_callable=AsyncMock), \
                patch.object(tiktok, "token", new_callable=AsyncMock, return_value=grant("abc")) as token:
            start()
            self.assertIn("failed", callback("forged"))
            token.assert_not_called()
            auth = start()
            self.assertEqual(auth["redirect_uri"], tiktok.REDIRECT)
            self.assertIn("connected", callback(auth["state"]))
            kwargs = token.await_args.kwargs
            self.assertEqual(kwargs["code"], "a+b")
            digest = hashlib.sha256(kwargs["code_verifier"].encode()).hexdigest()
            self.assertEqual(auth["code_challenge"], digest)
            self.assertIn("failed", callback(auth["state"]))
            token.assert_awaited_once()
            self.assertNotIn("private", client.get(URL).text)

    def test_refresh_and_pagination(self):
        async def check():
            original = dict(grant("a"), expires=0, refresh_expires=time.time()+500)
            with store.db() as db:
                db.execute("INSERT INTO accounts(id,credentials) VALUES(?,?)", ("a", json.dumps(original)))
            client = AsyncMock()
            client.post.side_effect = [
                response(grant("a", 2)),
                response({"data": {"videos": [{"id": "v1", "like_count": 20}], "cursor": 3, "has_more": True}}),
                response({"data": {"videos": [{"id": "v2"}], "has_more": False}}),
            ]
            client.get.return_value = response({"data":{"user":{
                "display_name": "Su", "open_id": "a", "follower_count": 42, "video_count": 2, "likes_count": 62}}})
            await tiktok.collect(client, original)
            self.assertEqual(client.post.await_args.kwargs["json"]["cursor"], 3)
            account = store.view("")["accounts"][0]
            self.assertEqual(len(account["videos"]), 2)
            self.assertEqual(account["videos"][0]["like_count"], 20)
            self.assertEqual(account["history"][0]["followers"], 42)
            with store.db() as db:
                updated = json.loads(db.execute("SELECT credentials FROM accounts").fetchone()[0])
            self.assertEqual(updated["refresh_token"], "refresh-private-2")
            client.post.side_effect = httpx.ReadTimeout("timeout")
            client.get.return_value = response({"data":{"user":{
                "display_name": "Su", "open_id": "a", "follower_count": 43, "video_count": 2, "likes_count": 62}}})
            await tiktok.collect(client, updated)
            new = store.view("")["accounts"][0]
            self.assertEqual(new["videos"], account["videos"])
            self.assertTrue(new["error"])
            self.assertEqual(len(new["history"]), 1)
            self.assertEqual(new["history"][0]["followers"], 43)
        asyncio.run(check())

    def test_github_reports_cached_and_invalid_skipped(self):
        repo = "owner/reports"
        report = dict(agent="chess", summary="Chào", received_at="2026-01-02T03:04:05Z", custom=["x"])
        tree = {"tree": [dict(type="blob", size=128, path=f"reports/{i}.json", sha=str(i)) for i in range(2)]}
        blob = {"content": base64.b64encode(json.dumps(report).encode()).decode()}
        invalid = {"content": "e30="}
        with patch.object(github, "REPO", repo), patch.object(github, "read",
                side_effect=[tree, blob, invalid, tree, invalid]) as get:
            asyncio.run(github.pull())
            asyncio.run(github.pull())
            self.assertEqual(get.await_count, 5)
            item = store.view(repo)["reports"][0]
            ref = item.pop("_meta")
            self.assertEqual(item, report)
            self.assertFalse(ref["read"])
            self.client.post(URL + "/reports/read", headers=HEADERS, json=ref)
            self.assertTrue(store.view(repo)["reports"][0]["_meta"]["read"])
            with store.db() as con:
                con.execute("UPDATE reports SET sha='revised'")
            self.assertFalse(store.view(repo)["reports"][0]["_meta"]["read"])
            # Đánh dấu tất cả đã đọc bằng read-batch (items rỗng = toàn bộ)
            res_all = self.client.post(URL + "/reports/read-batch", headers=HEADERS, json={"items": []})
            self.assertEqual(res_all.status_code, 200)
            self.assertTrue(store.view(repo)["reports"][0]["_meta"]["read"])
            self.assertIn("1 báo cáo", github.status["error"])
