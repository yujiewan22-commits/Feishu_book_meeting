import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import upload_bitable as upload


TOKEN = "obcn12345678901234567890"
LINK = f"https://example.feishu.cn/minutes/{TOKEN}"
NOW = 1790000000000000000


def records(*links):
    return {"fields": [upload.SOURCE_LINK], "record_id_list": [f"rec{i}" for i in range(len(links))],
            "data": [[link] for link in links]}


class UploadTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.source = root / "minutes.md"
        self.source.write_text(
            f"# 例会\n- **项目分类** 生产管控平台项目\n- **多维表格主题** 巡检培训会\n"
            f"## 相关链接\n[打开飞书妙记]({LINK})\n", encoding="utf-8")
        self.mock("DATA_DIR", root)
        self.mock("resolve_table", return_value=("base", "tbl"))
        self.cli = self.mock("FeishuCLI").return_value
        self.pdf = self.mock("upload_pdf", return_value="file1")
        self.schema = self.mock("table_fields", return_value={
            upload.SOURCE_LINK: {"type": 15}, upload.TOPIC: {"type": 1}, upload.ATTACHMENTS: {"type": 17}})

    def mock(self, *args, **kwargs):
        patcher = patch.object(upload, *args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_existing_skip_even_with_multiple_matches(self):
        self.cli.run_json.side_effect = [dict(records(""), has_more=True), records({"link": LINK}, LINK)]
        self.assertIn("已跳过", upload.upload_minutes(self.source))
        self.schema.assert_not_called()
        self.pdf.assert_not_called()
        self.assertEqual([call.args[:2] for call in self.cli.run_json.call_args_list],
                         [("base", "+record-list")] * 2)

    def test_inserted_during_pdf_upload(self):
        self.cli.run_json.side_effect = [records(), records(LINK)]
        self.assertIn("已跳过", upload.upload_minutes(self.source))
        self.pdf.assert_called_once()
        self.assertEqual(self.cli.run_json.call_count, 2)

    def test_create_skip_and_recreate(self):
        self.mock("time_ns", side_effect=[NOW, NOW + 1])
        created = {"record": {"record_id": "rec0"}}
        saved = {"record": {"fields": {upload.SOURCE_LINK: LINK,
                                       upload.ATTACHMENTS: [{"name": f"{TOKEN}-例会-会议纪要.pdf"}]}}}
        self.cli.run_json.side_effect = [records(), records(), created, saved, records(LINK),
                                         records(), records(), created, saved]
        for expected in ("已上传 PDF", "已跳过", "已上传 PDF"):
            self.assertIn(expected, upload.upload_minutes(self.source))
        posts = [c.args for c in self.cli.run_json.call_args_list if c.args[:2] == ("api", "POST")]
        tokens = [json.loads(args[args.index("--params") + 1])["client_token"] for args in posts]
        self.assertEqual(len(tokens), 2)
        self.assertEqual(tokens[0], "61b56789-15f8-48dd-a32d-93b166577727")
        self.assertNotEqual(tokens[0], tokens[1])
        self.assertEqual(self.pdf.call_count, 2)
        fields = json.loads(posts[0][posts[0].index("--data") + 1])["fields"]
        self.assertEqual(fields[upload.TOPIC], "巡检培训会")
        self.assertEqual(fields[upload.SOURCE_LINK]["link"], LINK)
        self.assertEqual(fields[upload.ATTACHMENTS], [{"file_token": "file1"}])

    def test_timeout_checks_table_without_second_post(self):
        self.cli.run_json.side_effect = [subprocess.TimeoutExpired("api", 10), records(LINK)]
        self.assertEqual(upload.create_record(self.cli, "base", "tbl", TOKEN, {}), "rec0")
        self.assertEqual([c.args[:2] for c in self.cli.run_json.call_args_list],
                         [("api", "POST"), ("base", "+record-list")])

    def test_acheng_filter_before_any_remote_calls(self):
        self.assertIsNone(upload.upload_minutes(self.source, project_filter="阿城"))
        upload.FeishuCLI.assert_not_called()
        upload.resolve_table.assert_not_called()
        self.source.write_text(self.source.read_text(encoding="utf-8").replace(
            "生产管控平台项目", "阿城污水治理数据智能治理平台"), encoding="utf-8")
        self.cli.run_json.side_effect = [records(LINK)]
        self.assertIn("已跳过", upload.upload_minutes(self.source, project_filter="阿城"))
        upload.resolve_table.assert_called_once_with(self.cli, "阿城污水治理数据智能治理平台")
        self.pdf.assert_not_called()
