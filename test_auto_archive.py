from contextlib import closing, nullcontext
from datetime import datetime, timezone
import json
import os
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import auto_archive as archive
from feishu import FeishuRequestError

APP = "cli_testapp"
TOKEN = "obcn12345678901234567890"
TITLE = "生产管控平台巡检归档测试"
LINK = "https://example.feishu.cn/minutes/" + TOKEN
EVENT = {"type": archive.EVENT, "minute_token": TOKEN, "title": TITLE,
         "minute_source": {"source_type": "meeting", "source_entity_id": "101"}}
MINUTE = {"minute": {"title": TITLE, "token": TOKEN, "url": LINK, "duration": "61000"}}
MANAGER = {"items": [{"member_type": "appid", "member_id": APP, "perm": "full_access"}]}


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.patch("DATA_DIR", self.root)
        self.patch("log")
        self.patch("deepseek_settings")
        self.patch("sleep")
        self.api = self.patch("api")
        self.cli = Mock()
        self.cli.export_transcript.return_value = self.root / "transcript.txt"
        self.cli.export_transcript.return_value.write_text("妙记链接：" + LINK + "\n测试")
        self.summary = self.patch("summarize_transcript")
        self.summary.side_effect = self.make_md
        self.upload = self.patch("upload_minutes")

    def patch(self, key, *args):
        p = patch.object(archive, key, *args)
        self.addCleanup(p.stop)
        return p.start()

    @staticmethod
    def make_md(txt, md, minute_info):
        md.parent.mkdir(exist_ok=True)
        md.write_text(f"# {minute_info['title']}\n- **项目分类** 生产管控平台项目\n"
                      f"## 相关链接\n[打开飞书妙记]({LINK})\n", encoding="utf-8")

    def test_only_meeting_minute_events(self):
        self.assertEqual(archive.event_token(EVENT), TOKEN)
        for change in ({"type": "vc.meeting.all_meeting_ended_v1"}, {"minute_source": None},
                       {"minute_token": "../test"}, {"minute_source": {"source_type": "upload"}}):
            self.assertIsNone(archive.event_token({**EVENT, **change}))

    def test_poll_pages_owner_source_cutoff_title_and_duplicates(self):
        start = datetime(2026, 12, 30, tzinfo=timezone.utc)
        tokens = [str(i) * 24 for i in range(5)]
        minute = {**MINUTE["minute"], "owner_id": "me", "generated_source": {"source_type": "meeting"},
                  "create_time": str(int(start.timestamp() * 1000))}
        changes = [{"owner_id": "other"}, {"generated_source": {}}, {"create_time": "1"},
                   {"title": "不匹配"}, {}]
        self.api.side_effect = [{"minute": {**minute, "token": t, **c}} for t, c in zip(tokens, changes)]
        self.cli.run_json.side_effect = [
            {"items": [{"token": t} for t in tokens[:3]], "has_more": True, "page_token": "next"},
            {"items": [{"token": t} for t in tokens[3:] + tokens[-1:]], "has_more": False}]
        self.assertEqual(list(archive.search_new(self.cli, "me", start, TITLE, set())), [tokens[-1]])
        self.assertEqual(self.cli.run_json.call_args.args[-2:], ("--page-token", "next"))
        self.assertEqual(self.api.call_count, 5)

    def test_poll_checks_owner_again_before_grant(self):
        self.api.return_value = {"minute": {**MINUTE["minute"], "owner_id": "other",
                                            "generated_source": {"source_type": "meeting"}}}
        self.assertEqual(archive.process(self.cli, TOKEN, APP, TITLE, True, "me"), "skipped")
        self.cli.run_json.assert_not_called()
        self.cli.export_transcript.assert_not_called()

    def test_poll_retries_after_search_error(self):
        search = self.patch("search_new")
        search.side_effect = [ValueError("网络异常"), [TOKEN]]
        self.patch("monotonic").side_effect = [0, 1, 601]
        self.assertEqual(list(archive.polled_tokens(self.cli, "me", TITLE, 600)), [TOKEN])
        self.assertEqual(search.call_count, 2)

    def test_default_search_immediate_then_every_ten_minutes(self):
        self.assertEqual(archive.POLL_SECONDS, 600)
        search = self.patch("search_new")
        search.side_effect = [[], [TOKEN], []]
        self.patch("monotonic").side_effect = [0, 4, 605, 1205]
        self.assertEqual(list(archive.polled_tokens(self.cli, "me", TITLE, 1200)), [TOKEN])
        self.assertEqual([c.args[0] for c in archive.sleep.call_args_list], [596, 595])
        self.assertEqual(search.call_count, 3)

    def test_resume_after_downtime_with_overlap_and_no_repeat(self):
        self.patch("FeishuCLI").return_value = self.cli
        self.patch("status").return_value = {"openId": "ou_test"}
        self.cli.run_json.return_value = {"open_id": "ou_test"}
        run = self.patch("run_job")
        run.return_value = "done"
        search = self.patch("search_new")
        search.side_effect = [[TOKEN], [TOKEN]]
        since = "2020-01-01T10:00:00+08:00"
        with patch.dict(os.environ, FEISHU_APP_ID=APP):
            self.assertEqual(archive.listen(None, 1, True, since=since), 0)
            with closing(sqlite3.connect(self.root / ".archive.sqlite3")) as db:
                start, success = db.execute("SELECT scan_from,last_success FROM checkpoints").fetchone()
                self.assertEqual((datetime.fromisoformat(success) - datetime.fromisoformat(start)).days, 1)
            self.assertEqual(archive.listen(None, 1, True), 0)
        self.assertEqual(search.call_args_list[0].args[2], datetime.fromisoformat(since))
        self.assertEqual(search.call_args_list[1].args[2], datetime.fromisoformat(start))
        run.assert_called_once()

    def test_partial_scan_never_advances_checkpoint(self):
        checkpoint = Mock()
        def partial(*args):
            yield TOKEN
            raise ValueError("second page failed")
        self.patch("search_new").side_effect = partial
        tokens = archive.polled_tokens(self.cli, "me", None, 1, checkpoint=checkpoint)
        self.assertEqual(next(tokens), TOKEN)
        with self.assertRaises(ValueError):
            next(tokens)
        checkpoint.assert_not_called()

    def test_checkpoint_isolated_by_scope_and_initial_start_retained(self):
        with closing(sqlite3.connect(":memory:")) as db:
            start = archive.poll_start(db, "upload", "2020-01-01T10:00:00+08:00")
            self.assertEqual(archive.poll_start(db, "upload", None), start)
            self.assertGreater(archive.poll_start(db, "local", None), start)
            with self.assertRaises(ValueError):
                archive.poll_start(db, "other", "2020-01-01")

    def test_key_required_before_any_feishu_changes(self):
        archive.deepseek_settings.side_effect = archive.DeepSeekConfigError("missing")
        with self.assertRaises(archive.DeepSeekConfigError):
            archive.listen(TITLE, 60, True)
        self.api.assert_not_called()

    def test_create_recheck_export_pdf_and_upload(self):
        self.api.side_effect = [MINUTE, {"items": []}, MANAGER]
        self.assertEqual(archive.process(self.cli, TOKEN, APP, TITLE, True), "done")
        args = self.cli.run_json.call_args.args
        self.assertEqual(args[:3], ("drive", "permission.members", "create"))
        self.assertEqual(args[args.index("--as")+1], "user")
        self.assertEqual(json.loads(args[-1]), {"member_id": APP, "member_type": "appid", "perm": "full_access"})
        self.cli.export_transcript.assert_called_once_with(LINK)
        self.assertEqual(self.summary.call_args.kwargs["minute_info"]["duration"], "00:01:01")
        md = self.root / "meeting_minutes" / f"{TOKEN}.md"
        self.assertTrue(md.with_suffix(".pdf").read_bytes().startswith(b"%PDF"))
        self.upload.assert_called_once_with(md)

    def test_existing_viewer_upgraded_and_rechecked(self):
        viewer = {"items": [{**MANAGER["items"][0], "perm": "view"}]}
        self.api.side_effect = [viewer, {}, MANAGER]
        archive.ensure_manager(self.cli, TOKEN, APP)
        call = self.api.call_args_list[1]
        self.assertEqual(call.args[1], "PUT")
        self.assertTrue(call.args[2].endswith("/members/" + APP))
        self.assertEqual(call.kwargs["body"]["perm"], "full_access")

    def test_denial_stops_before_export(self):
        self.api.side_effect = [MINUTE, FeishuRequestError("GET", 1063002, "denied")]
        self.assertEqual(archive.run_job(self.cli, TOKEN, APP, TITLE, True), "failed")
        self.cli.export_transcript.assert_not_called()
        self.upload.assert_not_called()

    def test_title_checked_again_before_grant(self):
        self.api.return_value = MINUTE
        self.assertEqual(archive.process(self.cli, TOKEN, APP, "另一场会", True), "skipped")
        self.assertEqual(self.api.call_count, 1)
        self.cli.run_json.assert_not_called()

    def test_export_not_ready_then_retry_no_duplicate_grant(self):
        self.api.side_effect = [MINUTE, MANAGER, MINUTE, MANAGER]
        self.cli.export_transcript.side_effect = [ValueError("未就绪"), self.cli.export_transcript.return_value]
        self.assertEqual(archive.run_job(self.cli, TOKEN, APP, TITLE, False), "done")
        self.cli.run_json.assert_not_called()
        self.summary.assert_called_once()
        self.upload.assert_not_called()

    def test_persistent_deduplication_and_restart(self):
        self.patch("FeishuCLI").return_value = self.cli
        self.patch("status").return_value = {"openId": "ou_test"}
        self.cli.run_json.return_value = {"open_id": "ou_test"}
        run = self.patch("run_job")
        run.side_effect = ["failed", "done"]
        stream = self.patch("event_stream")
        stream.side_effect = [nullcontext([json.dumps(row) for row in rows]) for rows in (
            [EVENT, {**EVENT, "event_id": "different"}, {**EVENT, "title": "无关", "minute_token": "1"*24}],
            [], [EVENT])]
        with patch.dict(os.environ, FEISHU_APP_ID=APP):
            self.assertEqual(archive.listen(TITLE, 1, True, poll=False), 1)
            self.assertEqual(archive.listen(TITLE, 1, True, poll=False), 0)
            self.assertEqual(archive.listen(TITLE, 1, True, poll=False), 0)
        self.assertEqual(run.call_count, 2)
