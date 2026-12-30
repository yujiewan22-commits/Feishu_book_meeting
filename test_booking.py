"""Offline tests. Never connect to Feishu or call a live Dify workflow."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch, call

import booking
from booking.dialogue import BookingBot
from booking.enterprise import Settings, EnterpriseA

CONFIG = Settings("cli_b", "secret", "other-org", "https://example.invalid/workflows/run", "fake")
START = "2027-01-03 14:00"
END = "2027-01-03 15:00"


def person(user_id, tenant="other-org", name="预约人", cross=True):
    return {"id": user_id, "meta_data": {"tenant_id": tenant, "is_cross_tenant": cross,
                                          "i18n_names": {"zh_cn": name}}}


def parsed(**fields):
    response = Mock()
    response.json.return_value = {"data": {"status": "succeeded", "outputs": fields}}
    return response


class BookingTest(unittest.TestCase):
    def setUp(self):
        self.cli, self.robot = Mock(), Mock()
        self.robot.booker.return_value = {"name": "预约人", "enterprise_email": "b@example.invalid"}
        self.calendar = EnterpriseA(self.cli, CONFIG)
        self.bot = BookingBot(self.calendar, self.robot)
        self.bot.handle("chat", "ou_b", "m1", "预约会议")
        workflow = patch("booking.dialogue.requests.post")
        self.workflow = workflow.start()
        self.addCleanup(workflow.stop)

    def test_multiturn_calendar_and_duplicate_delivery(self):
        self.workflow.side_effect = [parsed(title="巡检", start_text=START), parsed(end_text=END)]
        self.cli.run_json.side_effect = [
            {"items": [person("ou_other", tenant="ignored"), person("ou_a", cross=False), person("ou_ext")]},
            {"event": {"event_id": "evt", "app_link": "https://example.invalid/event"}},
            {},
        ]
        self.bot.handle("chat", "ou_b", "m2", "1月3日下午两点巡检")
        self.assertIn("结束时间", self.robot.send.call_args.args[1])
        self.bot.handle("chat", "ou_b", "m3", "一小时")
        self.bot.handle("chat", "ou_b", "m3", "一小时")
        self.assertEqual(self.workflow.call_count, 2)
        payload = self.workflow.call_args.kwargs["json"]["inputs"]
        self.assertEqual((payload["current_step"], payload["current_start_text"]), ("end", START))
        search, create, invite = [c.args for c in self.cli.run_json.call_args_list]
        self.assertTrue(all(c[3:5] == ("--as", "user") for c in (search, create, invite)))
        self.assertEqual(json.loads(search[-1])["query"], "b@example.invalid")
        self.assertTrue(create[2].endswith("/primary/events"))
        self.assertIn("idempotency_key", json.loads(create[-3]))
        body = json.loads(create[-1])
        self.assertEqual(body["vchat"]["vc_type"], "vc")
        self.assertEqual(body["summary"], "巡检")
        self.assertEqual(int(body["end_time"]["timestamp"]) - int(body["start_time"]["timestamp"]), 3600)
        self.assertTrue(invite[2].endswith("/evt/attendees"))
        self.assertEqual(json.loads(invite[-1])["attendees"][0]["user_id"], "ou_ext")
        self.assertIn("预约成功", self.robot.send.call_args.args[1])
        self.assertFalse(self.bot.drafts)

    def test_partial_failure_only_retries_invitation(self):
        self.workflow.return_value = parsed(title="讨论", start_text=START, end_text=END)
        self.cli.run_json.side_effect = [
            {"items": [person("ou_ext")]}, {"event": {"event_id": "e"}}, ValueError("private"), {},
        ]
        self.bot.handle("chat", "ou_b", "m2", "讨论")
        self.assertIn("重试邀请", self.robot.send.call_args.args[1])
        self.bot.handle("chat", "ou_b", "m3", "重试邀请")
        self.assertEqual(self.workflow.call_count, 1)
        paths = [c.args[2].split("/")[-1] for c in self.cli.run_json.call_args_list]
        self.assertEqual(paths, ["search", "events", "attendees", "attendees"])
        self.assertNotIn("private", str(self.robot.send.call_args_list))
        self.assertFalse(self.bot.drafts)

    def test_explicit_times_work_offline_without_dify(self):
        self.cli.run_json.side_effect = [
            {"items": [person("ou_ext")]}, {"event": {"event_id": "e"}}, {},
        ]
        self.bot.handle("chat", "ou_b", "m2", f"巡检｜{START} | {END}")
        self.workflow.assert_not_called()
        self.assertIn("预约成功", self.robot.send.call_args.args[1])
        self.assertFalse(self.bot.drafts)

    def test_bad_time_and_cancel_are_isolated_by_chat(self):
        self.workflow.return_value = parsed(title="讨论", start_text=END, end_text=START)
        self.bot.handle("chat", "ou_b", "m2", "试试")
        draft = self.bot.drafts["chat", "ou_b"]
        self.assertEqual((draft.title, draft.start_text, draft.end_text), ("讨论", END, ""))
        self.bot.handle("group", "ou_b", "m3", "取消")
        self.assertTrue(self.bot.drafts)
        self.bot.handle("chat", "ou_b", "m4", "取消")
        self.assertFalse(self.bot.drafts)
        self.cli.run_json.assert_not_called()

    def test_ambiguous_match_and_unrelated_user_refused(self):
        self.robot.booker.return_value = {"name": "预约人"}
        self.workflow.return_value = parsed(title="会议", start_text=START, end_text=END)
        for i, entries in enumerate(([person("x"), person("y")], [person("z", name="同姓")])):
            self.cli.run_json.return_value = {"items": entries}
            self.bot.handle("chat", "ou_b", f"turn{i}", "会议")
            self.assertIn("无法唯一", self.robot.send.call_args.args[1])
        self.assertTrue(all(c.args[2].endswith("/search") for c in self.cli.run_json.call_args_list))

    def test_receive_text_and_ignore_bots(self):
        sender = SimpleNamespace(sender_type="user", sender_id=SimpleNamespace(open_id="ou_sender"))
        message = SimpleNamespace(message_type="text", chat_id="chat", message_id="id",
                                  content=json.dumps({"text": "@_user_1 预约会议"}))
        data = SimpleNamespace(event=SimpleNamespace(message=message, sender=sender))
        enqueue = Mock()
        booking._receive(data, enqueue)
        sender.sender_type = "app"
        booking._receive(data, enqueue)
        enqueue.assert_called_once_with("chat", "ou_sender", "id", "预约会议")

    def test_booking_shares_keepalive_and_never_runs_if_expired(self):
        with patch.object(booking, "FeishuCLI", return_value=self.cli), \
                patch.object(booking, "status", return_value={"scope": list(booking.REQUIRED)}), \
                patch.object(booking, "check_once", side_effect=[1, 0]) as check, \
                patch.object(booking.Settings, "load", return_value=CONFIG), \
                patch.object(booking, "run_bot") as run:
            with self.assertRaises(ValueError):
                booking.execute("run", None)
            run.assert_not_called()
            booking.execute("run", None)
            run.assert_called_once_with(self.cli, CONFIG)
            self.assertEqual(check.call_args_list, [call(self.cli, force=True)] * 2)

    def test_booking_auth_retains_existing_scopes(self):
        with patch.object(booking, "FeishuCLI", return_value=self.cli), \
                patch.object(booking, "status", return_value={"scope": "minutes:minutes bitable:app"}):
            booking.execute("auth", None)
        self.assertEqual(set(self.cli.run.call_args.args[-1].split()),
                         booking.REQUIRED | {"minutes:minutes", "bitable:app"})
