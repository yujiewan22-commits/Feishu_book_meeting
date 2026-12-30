from contextlib import redirect_stdout
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import auth_manager as auth
from feishu import FeishuRequestError

NOW = 1800000000


def iso(offset):
    return datetime.fromtimestamp(NOW + offset, timezone.utc).isoformat()


class KeepaliveTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.user = dict(status="ready", tokenStatus="valid", openId="ou_owner",
                         expiresAt=iso(7200), refreshExpiresAt=iso(7 * auth.DAY), grantedAt=iso(-100))
        self.cli = Mock()
        self.cli.run_json.side_effect = self.request
        self.sent = []
        self.probes = 0
        self.failure = None
        self.notify_failure = False
        self.now = NOW
        self.logs = io.StringIO()
        for p in (patch.object(auth, "DATA_DIR", self.root),
                  patch.dict(os.environ, FEISHU_APP_ID="app", FEISHU_AUTH_ALERT_OPEN_ID=""),
                  patch.object(auth.time, "time", side_effect=lambda: self.now)):
            p.start()
            self.addCleanup(p.stop)

    def request(self, *args, timeout):
        if args[:2] == ("auth", "status"):
            return {"appId": "app", "identities": {"user": dict(self.user)}}
        if args[:2] == ("api", "GET"):
            self.assertEqual(args[2:], ("/open-apis/authen/v1/user_info", "--as", "user"))
            self.probes += 1
            if self.failure:
                raise self.failure
            self.user.update(status="ready", tokenStatus="valid", expiresAt=iso(self.now - NOW + 7200))
            return {"open_id": "ou_owner"}
        self.assertEqual(args[:4], ("im", "+messages-send", "--as", "bot"))
        self.sent.append(dict(zip(args[2::2], args[3::2])))
        if self.notify_failure:
            raise FeishuRequestError("im", 999, "sensitive-error")
        return {"message_id": "om_fake"}

    def check(self, **kwargs):
        with redirect_stdout(self.logs):
            return auth.check_once(self.cli, **kwargs)

    def test_refresh_and_idle_checks(self):
        self.user.update(status="needs_refresh", tokenStatus="needs_refresh", expiresAt=iso(-100))
        self.assertEqual(self.check(), 0)
        self.now += auth.CHECK_INTERVAL
        self.assertEqual(self.check(), 0)
        self.assertEqual(self.probes, 1)
        self.now += auth.PROBE_INTERVAL
        self.assertEqual(self.check(), 0)
        self.assertEqual(self.probes, 2)
        self.assertFalse(self.sent)

    def test_missing_user_uses_cached_recipient_and_recovers(self):
        self.check()
        normal = self.user
        self.user = {"status": "missing"}
        self.assertEqual(self.check(), 1)
        self.check()
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0]["--user-id"], "ou_owner")
        self.user = normal
        self.assertEqual(self.check(), 0)
        self.user = {"status": "expired"}
        self.check()
        self.assertEqual(len(self.sent), 2)

    def test_expired_first_check_and_daily_reminder(self):
        self.user.update(status="expired", tokenStatus="expired")
        self.check(notify=False)
        self.assertFalse(self.sent)
        self.check()
        self.now += auth.DAY
        self.check()
        self.assertEqual(len(self.sent), 2)
        self.assertNotEqual(self.sent[0]["--idempotency-key"], self.sent[1]["--idempotency-key"])

    def test_timeout_alert_after_three_failures(self):
        self.failure = subprocess.TimeoutExpired("secret", 40)
        for _ in range(2):
            self.assertEqual(self.check(), 1)
            self.assertFalse(self.sent)
        self.check()
        self.assertIn("网络", self.sent[0]["--text"])
        self.assertNotIn("secret", self.logs.getvalue())
        self.failure = None
        self.assertEqual(self.check(), 0)

    def test_revoked_retries_notification_and_uses_configured_recipient(self):
        os.environ["FEISHU_AUTH_ALERT_OPEN_ID"] = "ou_admin"
        self.failure = FeishuRequestError("user_info", 20064, "sensitive-error")
        self.notify_failure = True
        self.check()
        self.notify_failure = False
        self.check()
        self.check()
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self.sent[0]["--user-id"], "ou_admin")
        self.assertEqual(self.sent[0]["--idempotency-key"], self.sent[1]["--idempotency-key"])
        self.assertNotIn("sensitive-error", self.logs.getvalue())
        self.assertNotIn(b"sensitive-error", (self.root / ".auth-health.sqlite3").read_bytes())

    def test_missing_refresh_token_and_annual_warning(self):
        self.user["refreshExpiresAt"] = None
        self.assertEqual(self.check(), 1)
        self.assertIn("offline_access", self.sent[-1]["--text"])
        self.user.update(refreshExpiresAt=iso(7 * auth.DAY), grantedAt=iso(-350 * auth.DAY))
        self.assertEqual(self.check(), 0)
        self.assertIn("350", self.sent[-1]["--text"])

    def test_different_app_never_sends(self):
        os.environ["FEISHU_APP_ID"] = "other"
        with self.assertRaises(auth.ProfileMismatch):
            self.check()
        self.assertFalse(self.sent)

    def test_test_notification_uses_bot_without_changing_alert_state(self):
        with patch.object(auth, "FeishuCLI", return_value=self.cli), redirect_stdout(self.logs):
            auth.send_test_notice()
        self.assertIn("测试消息", self.sent[0]["--text"])
        self.assertEqual(self.sent[0]["--user-id"], "ou_owner")
        self.assertFalse((self.root / ".auth-health.sqlite3").exists())

    def test_watch_waits_between_checks_and_forces_first_probe_only(self):
        with patch.object(auth, "FeishuCLI", return_value=self.cli), redirect_stdout(self.logs), \
             patch.object(auth.time, "sleep", side_effect=[None, KeyboardInterrupt]) as wait:
            with self.assertRaises(KeyboardInterrupt):
                auth.run_keepalive(watch=True, force=True, notify=False)
        self.assertEqual(self.probes, 1)
        self.assertEqual(wait.call_count, 2)
        wait.assert_called_with(1800)
