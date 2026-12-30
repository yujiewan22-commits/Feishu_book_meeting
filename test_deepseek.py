import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests
import meeting_summary as summary


def reply(value, status=200):
    response = Mock(status_code=status)
    response.json.return_value = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(value)}}]}
    return response


class DeepSeekTest(unittest.TestCase):
    def test_config_is_isolated(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / ".env.deepseek"
            with patch.object(summary, "DEEPSEEK_CONFIG", config):
                with self.assertRaises(summary.DeepSeekConfigError):
                    summary.deepseek_settings()
                config.write_text("DEEPSEEK_API_KEY=test-only\n")
                self.assertEqual(summary.deepseek_settings(), ("test-only", "deepseek-flash"))

    def test_all_stages_use_deepseek(self):
        part = {"title": "巡检", "overview": "概述", "topics": [
            {"title": "路线", "points": [{"text": "配置", "timestamp": ""}]}],
            "actions": [{"task": "配置", "owner": "", "deadline": "", "timestamp": ""}]}
        merge = {"title": "巡检", "overview": "概述",
                 "topics": [{"title": "路线", "point_ids": ["P1"]}], "action_ids": ["A1"]}
        prose = {"topics": [{"id": "1", "paragraphs": ["各水厂配置。"]}]}
        details = {"A1": {"owner": "各水厂", "deadline": "周五"}}
        meta = {"project_category": "生产管控平台项目", "bitable_topic": "巡检配置会"}
        with patch.object(summary, "deepseek_settings", return_value=("test-only", "deepseek-flash")), \
                patch.object(summary, "split_transcript", return_value=["前半段", "后半段"]), \
                patch.object(requests.Session, "post", autospec=True) as post:
            post.side_effect = [reply(x) for x in (part, part, merge, prose, details, meta)]
            result = summary.generate_summary("测试", "测试")
        self.assertEqual(result["actions"][0]["owner"], "各水厂")
        self.assertEqual(result["project_category"], meta["project_category"])
        self.assertEqual(post.call_count, 6)
        for call in post.call_args_list:
            self.assertEqual(call.args[1], "https://api.deepseek.com/chat/completions")
            self.assertEqual(call.args[0].headers["Authorization"], "Bearer test-only")
            self.assertFalse(call.kwargs["allow_redirects"])
            body = call.kwargs["json"]
            self.assertEqual(body["response_format"]["type"], "json_object")
            self.assertIn("JSON Schema", body["messages"][0]["content"])
            self.assertNotIn("test-only", str(body))

    def test_retry_empty_json_only_for_current_stage(self):
        client = Mock()
        client.post.side_effect = [reply(""), reply({"topics": []})]
        self.assertEqual(summary.request_summary(client, "deepseek-flash", "模拟", summary.PROSE_SCHEMA),
                         {"topics": []})
        self.assertEqual(client.post.call_count, 2)

    def test_auth_or_balance_failure_does_not_retry_or_log_response(self):
        for code in (401, 402, 403):
            client = Mock()
            client.post.return_value = reply("private text", code)
            with self.assertRaises(summary.DeepSeekConfigError) as err:
                summary.request_summary(client, "deepseek-flash", "模拟")
            self.assertIn(str(code), str(err.exception))
            self.assertNotIn("private text", str(err.exception))
            client.post.assert_called_once()
