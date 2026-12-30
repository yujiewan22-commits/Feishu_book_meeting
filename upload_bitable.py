from contextlib import closing, contextmanager
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from time import sleep, time_ns
from urllib.parse import parse_qs, urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

from feishu import DATA_DIR, PROJECT_DIR, FeishuCLI, FeishuRequestError, minute_link, minute_token
from meeting_pdf import LINK, read_minutes, render_pdf


PROJECTS = {"阿城": "阿城污水治理数据智能治理平台", "生产": "生产管控平台项目"}
PROJECT_TABLE_ENV = {
    PROJECTS["生产"]: "FEISHU_BITABLE_PRODUCTION_URL",
    PROJECTS["阿城"]: "FEISHU_BITABLE_ACHENG_URL",
}
ATTACHMENTS = "会议纪要（视频/文档）"
SOURCE_LINK = "会议原始链接"
TOPIC = "会议主题"


def api(cli: FeishuCLI, method: str, path: str, *, params: dict | None = None,
        body: dict | None = None) -> dict:
    args = ["api", method, path, "--as", "user"]
    if params is not None:
        args.extend(("--params", json.dumps(params, ensure_ascii=False)))
    if body is not None:
        args.extend(("--data", json.dumps(body, ensure_ascii=False)))
    return cli.run_json(*args)


def resolve_table(cli: FeishuCLI, project: str) -> tuple[str, str]:
    env_var = PROJECT_TABLE_ENV[project]
    link = os.getenv(env_var, "").strip()
    if not link:
        raise ValueError(f"请在 feishumeeting_tool/.env 中配置 {env_var}")
    url = urlsplit(link)
    domain = url.hostname or ""
    allowed = ("feishu.cn", "larkoffice.com", "larksuite.com")
    table_ids = parse_qs(url.query).get("table", [])
    if (url.scheme != "https" or url.username or
            not any(domain == root or domain.endswith("." + root) for root in allowed) or
            not url.path.startswith(("/base/", "/wiki/")) or
            len(table_ids) != 1 or not re.fullmatch(r"tbl[a-zA-Z0-9]+", table_ids[0])):
        raise ValueError(f"{env_var} 必须是包含 table 参数的飞书多维表格子表链接")
    resolved = cli.run_json("base", "+url-resolve", "--url", link, "--as", "user")
    base = resolved.get("base_token")
    if (resolved.get("table_id") != table_ids[0] or
            not isinstance(base, str) or not re.fullmatch(r"[a-zA-Z0-9]+", base)):
        raise ValueError(f"飞书没有解析出 {project} 的指定子表")
    return base, table_ids[0]


def table_fields(cli: FeishuCLI, path: str) -> dict:
    fields = {}
    page = None
    while True:
        params = {"page_size": 100}
        if page:
            params["page_token"] = page
        data = api(cli, "GET", path + "/fields", params=params)
        for item in data.get("items") or []:
            fields[item["field_name"]] = item
        if not data.get("has_more"):
            return fields
        next_page = data.get("page_token")
        if not next_page or next_page == page:
            raise ValueError("飞书未返回下一页字段，无法核对表结构")
        page = next_page


def same_minute(value: object, token: str) -> bool:
    if isinstance(value, dict):
        value = value.get("link")
    if not isinstance(value, str) or not value.startswith("https://"):
        return False
    try:
        return minute_token(value) == token
    except ValueError:
        return False


def find_record(cli: FeishuCLI, base: str, table: str, token: str) -> str | None:
    offset = 0
    while True:
        response = cli.run_json("base", "+record-list", "--base-token", base, "--table-id", table,
                                "--field-id", SOURCE_LINK, "--format", "json", "--limit", "200",
                                "--offset", str(offset), "--as", "user")
        if "record_id_list" not in response or "data" not in response:
            raise ValueError("飞书未返回记录列表，无法完成查重")
        ids, rows = response["record_id_list"] or [], response["data"] or []
        if (len(ids) != len(rows) or
                (rows and (response.get("fields") != [SOURCE_LINK] or any(len(row) != 1 for row in rows)))):
            raise ValueError("飞书返回的原始链接列与记录无法对应")
        for record_id, (value,) in zip(ids, rows):
            if same_minute(value, token):
                if not record_id:
                    raise ValueError("匹配的妙记缺少记录 ID，无法完成查重")
                return record_id
        if not response.get("has_more"):
            return None
        if not rows:
            raise ValueError("飞书记录分页未能继续，无法完成查重")
        offset += len(rows)


def plain(value: str) -> str:
    return re.sub(r"\\([\\|`*_\[\]<>])", r"\1", value.strip())


def action_text(lines: list[str]) -> str:
    table = [re.split(r"(?<!\\)\|", line.strip()[1:-1]) for line in lines
             if line.strip().startswith("|") and line.strip().endswith("|")]
    tasks = []
    for row in table[2:]:
        if len(row) != 3:
            raise ValueError("待办表格需要包含事项、负责方和完成时间三列")
        task, owner, deadline = map(plain, row)
        if task:
            details = [f"{label}：{value}" for label, value in (
                ("负责方", owner), ("完成时间", deadline)) if value]
            suffix = f"（{'，'.join(details)}）" if details else ""
            tasks.append(f"{len(tasks) + 1}. {task}{suffix}")
    return "\n".join(tasks)


def meeting_start(metadata: dict[str, str]) -> datetime | None:
    value = metadata.get("妙记开始时间", "").strip().replace(".", "-")
    try:
        start = datetime.fromisoformat(value)
    except ValueError:
        return None
    local = ZoneInfo("Asia/Shanghai")
    return start.astimezone(local) if start.tzinfo else start.replace(tzinfo=local)


def new_record_fields(schema: dict, title: str, metadata: dict[str, str],
                      sections: dict[str, list[str]], link: str, start: datetime | None) -> dict:
    fields = {TOPIC: title, SOURCE_LINK: link}
    if schema[SOURCE_LINK]["type"] == 15:
        fields[SOURCE_LINK] = {"text": link, "link": link}
    overview = plain("\n".join(sections.get("总结", [])).split("\n### ", 1)[0])
    tasks = action_text(sections.get("核心工作内容（待办任务）", []))
    speakers = plain(metadata.get("转写中可识别的发言人", ""))
    for name, value in (("会议摘要", overview), ("待办事项", tasks), ("待办任务", tasks),
                        ("参会人员", speakers if speakers != "未识别" else "")):
        if value and schema.get(name, {}).get("type") == 1:
            fields[name] = value
    if start and schema.get("日期", {}).get("type") == 5:
        fields["日期"] = int(start.timestamp() * 1000)
    if schema.get("会议场地", {}).get("type") == 3:
        options = (schema["会议场地"].get("property") or {}).get("options") or []
        for option in options:
            if option.get("name") in ("飞书线上会议", "飞书会议"):
                fields["会议场地"] = option["name"]
                break
    return fields


def upload_pdf(cli: FeishuCLI, base: str, source: Path, filename: str) -> str:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="upload-", dir=DATA_DIR) as staging:
        pdf = render_pdf(source, Path(staging) / filename)
        form = {"file_name": filename, "parent_node": base,
                "parent_type": "bitable_file", "size": str(pdf.stat().st_size)}
        result = cli.run_json("api", "POST", "/open-apis/drive/v1/medias/upload_all", "--as", "user",
                              "--data", json.dumps(form, ensure_ascii=False),
                              "--file", f"file={pdf.relative_to(PROJECT_DIR)}")
    if not result.get("file_token"):
        raise ValueError("飞书未返回 PDF 附件标识")
    return result["file_token"]


def existing_fields(cli: FeishuCLI, path: str, token: str) -> dict:
    fields = api(cli, "GET", path).get("record", {}).get("fields", {})
    if not same_minute(fields.get(SOURCE_LINK), token):
        raise ValueError("已有记录的妙记链接已变更，请重新运行上传")
    return fields


def has_pdf(fields: dict, filename: str) -> bool:
    return any(item.get("name") == filename for item in (fields.get(ATTACHMENTS) or []))


def upload_client_token(base: str, table: str, token: str, uploaded_at_ns: int) -> str:
    # Format the SHA-256 prefix with the UUID version and variant bits expected by Feishu.
    material = f"{base}|{table}|{token}|{uploaded_at_ns}".encode("utf-8")
    return str(UUID(bytes=sha256(material).digest()[:16], version=4))


@contextmanager
def upload_lock():
    # Serialize the lookup and write across local CLI processes, including PDF upload.
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with closing(sqlite3.connect(DATA_DIR / ".bitable-upload-lock.sqlite3", timeout=180)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            yield
    except sqlite3.Error as error:
        raise ValueError(f"无法获取多维表格上传锁：{error}") from error


def create_record(cli: FeishuCLI, base: str, table: str, token: str, fields: dict) -> str:
    path = f"/open-apis/bitable/v1/apps/{base}/tables/{table}/records"
    client_token = upload_client_token(base, table, token, time_ns())
    try:
        reply = api(cli, "POST", path, params={"client_token": client_token}, body={"fields": fields})
    except FeishuRequestError as error:
        if error.code in ("1255040", "504"):
            reason = "飞书新增记录请求超时"
        elif error.code == "1254608" or "same api requests are submitted repeatedly" in str(error).lower():
            reason = "飞书提示重复提交（1254608）"
        else:
            raise
    except subprocess.TimeoutExpired:
        reason = "飞书新增记录请求超时"
    else:
        record_id = (reply.get("record") or {}).get("record_id")
        if record_id:
            return record_id
        reason = "飞书未返回新增记录 ID"

    # The server may have committed the request even when the response was lost.
    for delay in (0, 1, 2):
        if delay:
            sleep(delay)
        if record_id := find_record(cli, base, table, token):
            return record_id
    raise ValueError(f"{reason}，回查仍未找到该妙记，已停止本次创建。稍后可重跑该文件。")


def source_link(sections: dict[str, list[str]]) -> str:
    for line in sections.get("相关链接", []):
        match = LINK.search(line)
        if match and match[1] == "打开飞书妙记":
            return minute_link(match[2])
    raise ValueError("纪要缺少飞书妙记链接")


def upload_minutes(source: Path, *, project_filter: str | None = None) -> str | None:
    source = source.expanduser().resolve()
    if source.suffix.lower() != ".md":
        raise ValueError("请传入项目生成的会议纪要 Markdown")
    heading, metadata, raw_sections = read_minutes(source)
    project = metadata.get("项目分类", "")
    if project_filter is not None and project != PROJECTS[project_filter]:
        return None
    if project == "其他会议":
        return "其他会议未配置目标表，已跳过"
    if project not in PROJECT_TABLE_ENV:
        raise ValueError("纪要缺少有效的项目分类，请先生成带分类的会议纪要")
    sections = dict(raw_sections)
    link = source_link(sections)
    token = minute_token(link)
    cli = FeishuCLI()
    base, table = resolve_table(cli, project)
    path = f"/open-apis/bitable/v1/apps/{base}/tables/{table}"
    skipped = f"{project}｜妙记已存在，已跳过\n{link}"
    with upload_lock():
        if find_record(cli, base, table, token):
            return skipped

        schema = table_fields(cli, path)
        for name, types, description in (
            (SOURCE_LINK, (1, 15), "文本或超链接"),
            (TOPIC, (1,), "文本"),
            (ATTACHMENTS, (17,), "附件"),
        ):
            if schema.get(name, {}).get("type") not in types:
                raise ValueError(f"{project}的目标表需要「{name}」{description}列")

        topic = plain(metadata.get("多维表格主题", ""))
        original = plain(metadata.get(TOPIC, heading))
        if not original:
            raise ValueError("纪要缺少会议主题")
        start = meeting_start(metadata)
        safe_title = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", original)[:45].strip(" .") or "会议"
        prefix = f"{start:%Y%m%d}" if start else token
        filename = f"{prefix}-{safe_title}-会议纪要.pdf"
        fields = new_record_fields(schema, topic or original, metadata, sections, link, start)
        file_token = upload_pdf(cli, base, source, filename)
        # Another uploader may have created the record while the PDF was prepared.
        if find_record(cli, base, table, token):
            return skipped
        fields[ATTACHMENTS] = [{"file_token": file_token}]
        record_id = create_record(cli, base, table, token, fields)
        saved = existing_fields(cli, f"{path}/records/{record_id}", token)
        if not has_pdf(saved, filename):
            raise ValueError(f"飞书记录 {record_id} 回查时未找到 PDF，请核对附件")
        return f"{project}｜已上传 PDF｜{record_id}\n{link}"
