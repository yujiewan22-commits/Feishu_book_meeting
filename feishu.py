from codecs import BOM_UTF8
from contextlib import closing
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from dotenv import dotenv_values, load_dotenv


COMPONENT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = COMPONENT_DIR.parent
DATA_DIR = PROJECT_DIR / "data" / "feishu"
TRANSCRIPT_LINK_PREFIX = "妙记链接："


def app_credentials() -> tuple[str, str]:
    settings = dotenv_values(COMPONENT_DIR / ".env", interpolate=False)
    return (settings.get("FEISHU_APP_ID") or "").strip(), settings.get("FEISHU_APP_SECRET") or ""


def load_settings() -> None:
    settings = dotenv_values(COMPONENT_DIR / ".env")
    load_dotenv(COMPONENT_DIR / ".env", override=True)
    profile_dir = settings.get("LARKSUITE_CLI_CONFIG_DIR") or ".lark-cli"
    os.environ["LARKSUITE_CLI_CONFIG_DIR"] = str(COMPONENT_DIR / Path(profile_dir).expanduser())
    os.environ.setdefault("LARKSUITE_CLI_NO_UPDATE_NOTIFIER", "1")
    os.environ.setdefault("LARKSUITE_CLI_NO_SKILLS_NOTIFIER", "1")


def minute_token(source: str) -> str:
    source = source.strip()
    if "://" in source:
        url = urlsplit(source)
        domain = url.hostname or ""
        official_domains = ("feishu.cn", "larkoffice.com", "larksuite.com")
        official = any(domain == root or domain.endswith("." + root) for root in official_domains)
        match = re.fullmatch(r"/minutes/([^/]+)/?", url.path)
        if url.scheme != "https" or not official or not match:
            raise ValueError("请输入飞书妙记链接，路径格式为 /minutes/<minute_token>")
        source = match[1]
    if not re.fullmatch(r"[a-zA-Z0-9_-]{24}", source):
        raise ValueError("请传入妙记链接或 24 位 minute_token，也可以填写 .env 的 FEISHU_MINUTE_SOURCE")
    return source


def minute_link(source: str) -> str:
    token = minute_token(source)
    domain = urlsplit(source.strip()).hostname or "meetings.feishu.cn"
    return f"https://{domain}/minutes/{token}"


def find_saved_transcript(directory: Path, token: str) -> Path | None:
    canonical_name = f"{token}.txt"
    candidates = sorted(directory.glob("*.txt"), key=lambda path: (path.name != canonical_name, path.name))
    for path in candidates:
        if not path.is_file():
            continue
        try:
            with path.open(encoding="utf-8-sig") as file:
                first = file.readline()
                if first.startswith(TRANSCRIPT_LINK_PREFIX):
                    if minute_token(first.removeprefix(TRANSCRIPT_LINK_PREFIX)) != token:
                        continue
                elif path.stem != token:
                    continue
                elif first.strip():
                    return path
                if any(line.strip() for line in file):
                    return path
        except (OSError, ValueError):
            continue
    return None


def save_transcript_with_link(transcript: Path, destination: Path, link: str) -> Path:
    with TemporaryDirectory(dir=destination.parent, prefix=".transcript-") as staging:
        output = Path(staging) / "transcript.txt"
        with transcript.open("rb") as body, output.open("wb") as file:
            if body.read(len(BOM_UTF8)) == BOM_UTF8:
                file.write(BOM_UTF8)
            else:
                body.seek(0)
            file.write(f"{TRANSCRIPT_LINK_PREFIX}{link}\n\n".encode("utf-8"))
            shutil.copyfileobj(body, file)
        output.chmod(0o600)
        return output.replace(destination)


class FeishuRequestError(ValueError):
    def __init__(self, operation: str, code: object, message: str) -> None:
        self.code = str(code or "")
        detail = f"（{self.code}）" if self.code else ""
        super().__init__(f"飞书请求失败 {operation}{detail}：{message}")


class FeishuCLI:
    def __init__(self) -> None:
        configured = os.getenv("LARK_CLI") or "lark-cli"
        path = Path(configured).expanduser()
        if path.is_absolute() or "/" in configured or "\\" in configured:
            configured = str(PROJECT_DIR / path)
        executable = shutil.which(configured)
        if not executable:
            raise FileNotFoundError("找不到 lark-cli，请在 .env 中设置 LARK_CLI")
        self.executable = executable

    def run(self, *args: str, input_text: str | None = None, timeout: int | None = None) -> None:
        subprocess.run([self.executable, *args], cwd=PROJECT_DIR, input=input_text,
                       encoding="utf-8", timeout=timeout, check=True)

    def run_json(self, *args: str, timeout: int = 60) -> dict:
        result = subprocess.run([self.executable, *args], cwd=PROJECT_DIR, capture_output=True,
                                encoding="utf-8", timeout=timeout)
        try:
            reply = json.loads(result.stdout or result.stderr)
        except json.JSONDecodeError as error:
            raise ValueError(result.stderr.strip() or "飞书 CLI 未返回有效 JSON") from error
        if not isinstance(reply, dict):
            raise ValueError("飞书 CLI 未返回 JSON 对象")
        if result.returncode or reply.get("ok") is False or reply.get("code") not in (None, 0):
            detail = reply.get("error") or reply.get("msg") or reply.get("message")
            code = reply.get("code")
            if isinstance(detail, dict):
                code = detail.get("code") or code
                detail = detail.get("message") or detail.get("type")
            operation = " ".join(args[:2])
            if args[0] == "api" and len(args) >= 3:
                operation = f"{args[1]} {args[2].rsplit('/', 1)[-1]}"
            raise FeishuRequestError(operation, code, str(detail or result.stderr.strip() or result.returncode))
        data = reply.get("data", reply)
        if not isinstance(data, dict):
            raise ValueError("飞书 CLI 未返回有效的数据对象")
        return data

    def export_transcript(self, source: str) -> Path:
        link = minute_link(source)
        token = minute_token(link)
        output_dir = DATA_DIR / "transcripts"
        output_dir.mkdir(parents=True, exist_ok=True)
        if existing := find_saved_transcript(output_dir, token):
            return existing

        try:
            with closing(sqlite3.connect(output_dir / ".download-lock.sqlite3", timeout=120)) as lock:
                # Serialize cache misses so a concurrent caller can reuse the completed download.
                lock.execute("BEGIN IMMEDIATE")
                if existing := find_saved_transcript(output_dir, token):
                    return existing
                return self._download_transcript(link, token, output_dir)
        except sqlite3.Error as error:
            raise ValueError(f"无法获取逐字稿下载锁：{error}") from error

    def _download_transcript(self, link: str, token: str, output_dir: Path) -> Path:
        params = json.dumps({"file_format": "txt", "need_speaker": True, "need_timestamp": True})
        with TemporaryDirectory(dir=output_dir, prefix="export-") as staging:
            temporary_file = Path(staging) / "transcript.txt"
            self.run("api", "GET", f"/open-apis/minutes/v1/minutes/{token}/transcript",
                     "--as", "bot", "--params", params,
                     "--output", temporary_file.relative_to(PROJECT_DIR).as_posix(), timeout=60)
            if not temporary_file.is_file():
                raise ValueError("飞书未返回非空逐字稿文件")
            with temporary_file.open(encoding="utf-8-sig") as file:
                if not any(line.strip() for line in file):
                    raise ValueError("飞书未返回非空逐字稿文件")
            destination = output_dir / f"{token}.txt"
            if os.path.lexists(destination):
                destination = output_dir / (Path(staging).name + ".txt")
            return save_transcript_with_link(temporary_file, destination, link)
