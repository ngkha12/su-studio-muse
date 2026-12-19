import json
import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.dashboard import chat, routes

ROOT = "/api/dashboard/chat"
ROOM = {"id": "12", "guild_id": "1", "name": "chung", "parent_id": "4", "type": 0, "position": 1}
USER = {"id": "24", "username": "Muse", "bot": True}
POST = {
    "id": "101",
    "channel_id": "12",
    "author": USER,
    "content": "Hello",
    "timestamp": "2026-12-19T11:05:20Z",
}


class DiscordTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ,
                DISCORD_BOT_TOKEN="private-test-token",
                DISCORD_GUILD_ID="1",
                DISCORD_CHANNEL_IDS="12",
                VERCEL="",
                DASHBOARD_PUBLIC="",
            )
        )
        app = FastAPI()
        app.include_router(routes.router)
        self.client = TestClient(app, base_url="http://127.0.0.1:8000", headers={"x-su-dashboard": "1"})

    def test_dashboard_guard_and_preview_without_token(self):
        with patch.object(chat, "discord", new_callable=AsyncMock) as api:
            self.assertEqual(self.client.get(ROOT, headers={"origin": "https://other.test"}).status_code, 403)
            with (
                patch.dict(os.environ, DASHBOARD_PUBLIC="1"),
                patch.object(routes, "_verify_firebase", side_effect=routes.HTTPException(401, "Required")),
            ):
                self.assertEqual(self.client.get(ROOT + "/12/messages").status_code, 401)
            with patch.dict(os.environ, DISCORD_BOT_TOKEN=""):
                self.assertEqual(self.client.get(ROOT).json(), {"configured": False})
                self.assertEqual(
                    self.client.post(ROOT + "/12/messages", data={"content": "preview"}).status_code, 503
                )
            api.assert_not_called()

    def test_missing_guild_prompts_invite_without_fetching_channels(self):
        for status in (403, 404):
            with self.subTest(status=status), patch.object(
                chat, "discord", side_effect=[routes.HTTPException(status), USER]
            ) as api:
                result = self.client.get(ROOT)
                self.assertTrue(result.json()["needsInvite"])
                self.assertEqual(result.json()["guildId"], "1")
                self.assertEqual(result.json()["me"]["id"], USER["id"])
                self.assertEqual([call.args[1] for call in api.await_args_list], ["/guilds/1", "/users/@me"])
                self.assertNotIn("private-test-token", result.text)

    def test_workspace_filters_channels_and_thread_parents(self):
        data = {
            "/guilds/1": {"name": "Studio"},
            "/guilds/1/channels": [ROOM, dict(ROOM, id="13"), dict(ROOM, id="4", type=4, name="Category")],
            "/guilds/1/threads/active": {
                "threads": [
                    dict(ROOM, id="20", type=11, parent_id="12"),
                    dict(ROOM, id="21", type=11, parent_id="13"),
                ]
            },
            "/guilds/1/members": [{"user": USER, "nick": "Head"}],
            "/users/@me": USER,
        }
        with patch.object(chat, "discord", side_effect=lambda method, path, **kw: data[path]):
            result = self.client.get(ROOT)
            self.assertNotIn("private-test-token", result.text)
            body = result.json()
            self.assertEqual([c["id"] for c in body["channels"]], ["12"])
            self.assertEqual(body["channels"][0]["group"], "Category")
            self.assertEqual([t["id"] for t in body["threads"]], ["20"])
            self.assertEqual(body["members"][0]["name"], "Head")

    def test_all_operations_check_scope(self):
        for row in [
            dict(ROOM, guild_id="999"),
            dict(ROOM, id="13"),
            dict(ROOM, type=1),
            dict(ROOM, type=11, parent_id="99"),
        ]:
            with self.subTest(room=row), patch.object(chat, "discord", return_value=row) as api:
                path = f"{ROOT}/{row['id']}/messages"
                self.assertEqual(self.client.get(path).status_code, 403)
                self.assertEqual(self.client.post(path, data={"content": "x"}).status_code, 403)
                self.assertEqual(
                    self.client.put(path + "/101/reaction", json={"emoji": "🔥", "active": True}).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post(path + "/101/thread", json={"name": "Topic"}).status_code, 403
                )
                self.assertTrue(all(c.args[0] == "GET" for c in api.await_args_list))

    def test_history_in_allowed_thread(self):
        row = dict(POST, channel_id="20", referenced_message=POST)
        with patch.object(
            chat, "discord", side_effect=[dict(ROOM, type=11, id="20", parent_id="12"), [row]]
        ) as api:
            res = self.client.get(ROOT + "/20/messages?before=111")
            self.assertEqual(res.status_code, 200)
            self.assertIsNone(res.json()["messages"][0]["reply"])
            self.assertEqual(api.await_args.kwargs["params"]["before"], "111")

    def test_form_send_reply_and_upload(self):
        with patch.object(chat, "discord", side_effect=[ROOM, POST]) as api:
            response = self.client.post(
                ROOT + "/12/messages",
                data={"content": "@everyone <@24>", "reply_to": "101"},
                files={"file": ("hello.txt", b"hello")},
            )
            self.assertEqual(response.status_code, 200)
            payload = json.loads(api.await_args.kwargs["data"]["payload_json"])
            self.assertEqual(payload["allowed_mentions"], {"parse": ["users"], "replied_user": False})
            self.assertEqual(payload["message_reference"], {"channel_id": "12", "message_id": "101"})
            self.assertEqual(api.await_args.kwargs["files"]["files[0]"][1], b"hello")
        with patch.object(chat, "discord", return_value=ROOM), patch.object(chat, "MAX_FILE", 2):
            self.assertEqual(
                self.client.post(ROOT + "/12/messages", files={"file": ("a", b"123")}).status_code, 413
            )

    def test_reaction_and_start_thread(self):
        path = ROOT + "/12/messages/101"
        with patch.object(
            chat, "discord", side_effect=[ROOM, None, ROOM, dict(ROOM, type=11, id="101")]
        ) as api:
            self.assertEqual(
                self.client.put(path + "/reaction", json={"emoji": "🔥", "active": False}).status_code, 200
            )
            self.assertEqual(
                api.await_args.args, ("DELETE", "/channels/12/messages/101/reactions/%F0%9F%94%A5/@me")
            )
            self.assertEqual(
                self.client.post(path + "/thread", json={"name": "Test"}).json()["thread"]["id"], "101"
            )

    def test_error_does_not_expose_bot_credentials(self):
        with patch.object(
            httpx.AsyncClient,
            "request",
            return_value=httpx.Response(429, headers={"retry-after": "12"}, text="private-test-token"),
        ):
            res = self.client.get(ROOT + "/12/messages")
            self.assertEqual(res.status_code, 429)
            self.assertEqual(res.headers["retry-after"], "12")
            self.assertNotIn("private-test-token", res.text)
