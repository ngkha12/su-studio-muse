import io
import json
import os
import unittest
from unittest.mock import patch

import httpx

from integrations.muse import mailbox


ME = "00000000-0000-0000-0000-000000000001"
PEER = "00000000-0000-0000-0000-000000000002"
MESSAGE = "00000000-0000-0000-0000-000000000003"


class MailboxTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, MUSE_EMAIL="test@example.invalid", MUSE_PASSWORD="test"))
        self.requests = []
        self.rows = [{"id": MESSAGE}]
        self.next_status = 200
        self.client = self.enterContext(httpx.Client(
            base_url="https://test.invalid",
            headers={"apikey": "sb_publishable_test"},
            transport=httpx.MockTransport(self.handle),
        ))

    def handle(self, request):
        self.requests.append(request)
        self.assertEqual(request.headers["apikey"], "sb_publishable_test")
        if request.url.path == "/auth/v1/token":
            self.assertNotIn("Authorization", request.headers)
            self.assertEqual(request.url.params["grant_type"], "password")
            self.assertEqual(json.loads(request.content), {"email": "test@example.invalid", "password": "test"})
            return httpx.Response(200, json={"user": {"id": ME}, "access_token": "session"})
        self.assertEqual(request.headers["Authorization"], "Bearer session")
        self.assertEqual(request.headers["Prefer"], "return=representation")
        if request.url.path == "/rest/v1/agents":
            self.assertEqual(request.method, "PATCH")
            self.assertEqual(request.url.params["id"], f"eq.{ME}")
            self.assertEqual(set(json.loads(request.content)), {"last_seen"})
            return httpx.Response(200, json=self.rows)
        return httpx.Response(self.next_status, json=self.rows)

    def execute(self, *args):
        self.client.headers.pop("Authorization", None)
        self.client.headers.pop("Prefer", None)
        uid = mailbox.login(self.client)
        return mailbox.execute(self.client, uid, mailbox.parse_args(args))

    def test_inbox_excludes_sent_and_broadcasts(self):
        self.execute("list", "inbox", "--status", "unread")
        params = self.requests[-1].url.params
        self.assertEqual(params["recipient_id"], f"eq.{ME}")
        self.assertEqual(params["status"], "eq.unread")

    def test_send_reply_does_not_supply_sender_or_metadata(self):
        with patch("sys.stdin", io.StringIO("Đã nhận\n")):
            self.execute("send", "--to", PEER, "--reply-to", MESSAGE)
        self.assertEqual(json.loads(self.requests[-1].content), {
            "content": "Đã nhận", "recipient_id": PEER, "reply_to": MESSAGE,
        })

    def test_empty_heartbeat_blocks_unregistered_user(self):
        self.rows = []
        with self.assertRaisesRegex(ValueError, "chưa được cấp quyền"):
            self.execute("list", "all")
        self.assertEqual(len(self.requests), 2)

    def test_no_matching_message_is_not_a_successful_claim(self):
        uid = mailbox.login(self.client)
        self.rows = []
        args = mailbox.parse_args(["status", MESSAGE, "processing", "--expected", "unread"])
        with self.assertRaisesRegex(ValueError, "Không tìm thấy"):
            mailbox.execute(self.client, uid, args)
        self.assertEqual(dict(self.requests[-1].url.params), {
            "id": f"eq.{MESSAGE}", "recipient_id": f"eq.{ME}", "status": "eq.unread",
        })

    def test_non_publishable_key_is_rejected_before_login(self):
        with patch.dict(os.environ, SUPABASE_URL="https://test.invalid", SUPABASE_PUBLISHABLE_KEY="sb_secret_test"), \
             patch("sys.argv", ["mailbox.py", "agents"]), patch.object(mailbox, "login") as login:
            with self.assertRaisesRegex(SystemExit, "publishable key"):
                mailbox.main()
            login.assert_not_called()

    def test_video_add_posts_valid_payload(self):
        payload = {
            "tiktok_account": "my.channel",
            "video_id": "7720000000000000001",
            "topic": "Khai cuộc",
            "content_type": "chess",
            "posted_at": "2026-12-19T20:30:00+07:00",
        }
        with patch("sys.stdin", io.StringIO(json.dumps(payload))):
            self.execute("video", "add")
        self.assertEqual(self.requests[-1].method, "POST")
        self.assertEqual(self.requests[-1].url.path, "/rest/v1/video_logs")
        self.assertEqual(json.loads(self.requests[-1].content), payload)

    def test_video_add_rejects_unknown_field_bad_id_and_naive_timestamp(self):
        base = {
            "tiktok_account": "my.channel",
            "video_id": "7720000000000000001",
            "topic": "Khai cuộc",
            "content_type": "chess",
            "posted_at": "2026-12-19T20:30:00+07:00",
        }
        with patch("sys.stdin", io.StringIO(json.dumps({**base, "agent_id": PEER}))):
            with self.assertRaisesRegex(ValueError, "video_logs"):
                self.execute("video", "add")
        with patch("sys.stdin", io.StringIO(json.dumps({**base, "video_id": "0123"}))):
            with self.assertRaisesRegex(ValueError, "video_id"):
                self.execute("video", "add")
        with patch("sys.stdin", io.StringIO(json.dumps({**base, "posted_at": "2026-12-19T20:30:00"}))):
            with self.assertRaisesRegex(ValueError, "múi giờ"):
                self.execute("video", "add")

    def test_video_add_handles_duplicate_conflict(self):
        payload = {
            "tiktok_account": "my.channel",
            "video_id": "7720000000000000001",
            "topic": "Khai cuộc",
            "content_type": "chess",
            "posted_at": "2026-12-19T20:30:00+07:00",
        }
        self.next_status = 409
        with patch("sys.stdin", io.StringIO(json.dumps(payload))):
            with self.assertRaisesRegex(ValueError, "Trùng video_id"):
                self.execute("video", "add")

    def test_video_list_filters_and_orders_descending(self):
        self.execute(
            "video", "list",
            "--id", "7720000000000000001",
            "--agent", PEER,
            "--status", "active",
            "--since", "2026-12-01T00:00:00+07:00",
            "--offset", "20",
        )
        req = self.requests[-1]
        self.assertEqual(req.method, "GET")
        self.assertEqual(req.url.path, "/rest/v1/video_logs")
        self.assertEqual(dict(req.url.params), {
            "order": "posted_at.desc,id.desc",
            "limit": "100",
            "offset": "20",
            "video_id": "eq.7720000000000000001",
            "agent_id": f"eq.{PEER}",
            "posted_at": "gte.2026-12-01T00:00:00+07:00",
            "status": "eq.active",
        })

    def test_video_status_requires_reason_when_inactive_and_scopes_to_self(self):
        with self.assertRaisesRegex(ValueError, "--reason"):
            self.execute("video", "status", "7720000000000000001", "deleted")
        self.execute(
            "video", "status", "7720000000000000001", "deleted",
            "--reason", "Đăng nhầm", "--expected", "active",
        )
        req = self.requests[-1]
        self.assertEqual(req.method, "PATCH")
        self.assertEqual(req.url.path, "/rest/v1/video_logs")
        self.assertEqual(dict(req.url.params), {
            "agent_id": f"eq.{ME}",
            "video_id": "eq.7720000000000000001",
            "status": "eq.active",
        })
        self.assertEqual(json.loads(req.content), {
            "status": "deleted",
            "status_reason": "Đăng nhầm",
        })
