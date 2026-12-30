"""Process Feishu Minutes generation events on a Mac or Linux workstation."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from time import monotonic, sleep

from auth_manager import status
from feishu import DATA_DIR, PROJECT_DIR, FeishuCLI, FeishuRequestError, minute_link, minute_token
from meeting_pdf import read_minutes, render_pdf
from meeting_summary import DeepSeekConfigError, deepseek_settings, summarize_transcript
from upload_bitable import api, source_link, upload_minutes

EVENT = "minutes.minute.generated_v1"
POLL_SECONDS = 600
RETRY_DELAYS = (5, 15, 30, 60, 120, 240)


def log(message):
    print(datetime.now().astimezone().isoformat(timespec="seconds"), message, flush=True)


def event_token(event):
    if not isinstance(event, dict) or event.get("type") != EVENT:
        return None
    source = event.get("minute_source")
    if not isinstance(source, dict) or source.get("source_type") != "meeting":
        return None
    token = event.get("minute_token")
    return token if isinstance(token, str) and re.fullmatch(r"[a-zA-Z0-9_-]{24}", token) else None


def manager_role(cli, path, app_id):
    data = api(cli, "GET", path, params={"type": "minutes", "fields": "*"})
    return next((item["perm"] for item in data["items"]
                 if item.get("member_type") == "appid" and item.get("member_id") == app_id), None)


def ensure_manager(cli, token, app_id):
    path = f"/open-apis/drive/v1/permissions/{token}/members"
    role = manager_role(cli, path, app_id)
    if role == "full_access":
        return
    if role is None:
        cli.run_json("drive", "permission.members", "create", "--token", token,
                     "--type", "minutes", "--as", "user", "--yes", "--data",
                     json.dumps({"member_type": "appid", "member_id": app_id, "perm": "full_access"}))
    else:
        api(cli, "PUT", f"{path}/{app_id}", params={"type": "minutes", "need_notification": False},
            body={"member_type": "appid", "perm": "full_access"})
    if manager_role(cli, path, app_id) != "full_access":
        raise ValueError("未确认本应用的可管理权限")


def metadata(minute):
    info = {"title": minute["title"]}
    if minute.get("duration"):
        seconds = int(minute["duration"]) // 1000
        info["duration"] = f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"
    # create_time is the minute creation time. Do not mislabel it as the meeting start.
    return info


def process(cli, token, app_id, match, upload, owner=None):
    minute = api(cli, "GET", f"/open-apis/minutes/v1/minutes/{token}",
                 params={"user_id_type": "open_id"})["minute"]
    if minute.get("token") != token or not minute.get("title"):
        raise ValueError("妙记详情暂未就绪")
    if match and match not in minute["title"]:
        return "skipped"
    if owner and not owned_meeting(minute, owner):
        return "skipped"
    link = minute_link(minute.get("url") or token)
    if minute_token(link) != token:
        raise ValueError("妙记链接与事件不一致")
    ensure_manager(cli, token, app_id)
    log("已核实应用可管理权限，正在以应用身份导出逐字稿")
    txt = cli.export_transcript(link)
    log(f"已取得 TXT（{txt.stat().st_size} 字节）")
    md = DATA_DIR / "meeting_minutes" / f"{token}.md"
    if not md.exists():
        summarize_transcript(txt, md, minute_info=metadata(minute))
    _, fields, sections = read_minutes(md)
    if minute_token(source_link(dict(sections))) != token:
        raise ValueError("本地纪要链接与事件不一致")
    pdf = render_pdf(md)
    log(f"已生成 {md.name} 和 {pdf.name}，分类为{fields.get('项目分类', '未知')}")
    if upload:
        log(upload_minutes(md))
    return "done"


def run_job(cli, token, app_id, match, upload, owner=None):
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            result = process(cli, token, app_id, match, upload, owner)
            log("归档完成" if result == "done" else "妙记不在本次归档范围内，已跳过")
            return result
        except DeepSeekConfigError as exc:
            log(f"归档暂停重试，{exc}")
            return "failed"
        except Exception as exc:
            # Avoid logging event contents, meeting URLs or raw CLI credentials on failure.
            code = exc.code if isinstance(exc, FeishuRequestError) else getattr(exc, "returncode", "")
            detail = str(exc) if type(exc) is ValueError else f"{type(exc).__name__} {code}"
            if attempt == len(RETRY_DELAYS) or code in {"1063002", "1063004", "1063005", "99991672"}:
                log(f"归档失败，任务保留待下次重试。{detail}")
                return "failed"
            delay = RETRY_DELAYS[attempt]
            log(f"归档暂未完成，{delay} 秒后重试。{detail}")
            sleep(delay)


@contextmanager
def event_stream(cli, seconds):
    env = os.environ.copy()
    config = env["LARKSUITE_CLI_CONFIG_DIR"]
    with TemporaryDirectory(prefix="fs-", dir="/tmp") as tmp:
        # Darwin limits the length of a Unix socket path. Keep the original CLI profile.
        if sys.platform == "darwin" and len(os.fsencode(config)) > 55:
            alias = Path(tmp) / "cli"
            alias.symlink_to(Path(config).resolve(), target_is_directory=True)
            env["LARKSUITE_CLI_CONFIG_DIR"] = str(alias)
        args = [cli.executable, "event", "consume", EVENT, "--as", "user", "--timeout", f"{seconds}s"]
        with subprocess.Popen(args, cwd=PROJECT_DIR, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, encoding="utf-8") as proc:
            def diagnostics():
                for line in proc.stderr:
                    if "feishu-websocket: connected" in line:
                        log("飞书长连接已建立")
                    elif "[event] ready " in line:
                        log("妙记生成事件订阅就绪")
                    elif "skipped console precheck" in line:
                        log("无法预查控制台事件发布状态，请以实际事件为准")
                    elif "error" in line.lower() or "failed" in line.lower() or "drop" in line.lower():
                        log("CLI 报告事件流异常，请检查订阅、登录状态和网络")
            reporter = Thread(target=diagnostics, daemon=True)
            reporter.start()
            try:
                yield proc.stdout
                if proc.wait():
                    raise ValueError("妙记监听异常退出，请检查用户身份与后台事件订阅")
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                reporter.join(timeout=2)


def subscribed_tokens(cli, match, seconds):
    with event_stream(cli, seconds) as stream:
        for line in stream:
            event = json.loads(line)
            token = event_token(event)
            if token and (not match or not event.get("title") or match in event["title"]):
                yield token


def owned_meeting(minute, uid):
    source = minute.get("generated_source") or {}
    return minute.get("owner_id") == uid and source.get("source_type") == "meeting"


def search_new(cli, uid, start, match, seen):
    # Revisit the overlapping window so delayed search indexing does not lose recordings.
    args = ["minutes", "+search", "--as", "user", "--owner-ids", "me", "--page-size", "30",
            "--start", start.isoformat(timespec="seconds")]
    if match:
        args.extend(["--query", match])
    pages = set()
    page = None
    while True:
        result = cli.run_json(*args, *(["--page-token", page] if page else []))
        for item in result["items"]:
            token = minute_token(item["token"])
            if token in seen:
                continue
            minute = api(cli, "GET", f"/open-apis/minutes/v1/minutes/{token}",
                         params={"user_id_type": "open_id"})["minute"]
            if minute.get("token") != token or not owned_meeting(minute, uid):
                continue
            if int(minute.get("create_time") or 0) < int(start.timestamp() * 1000):
                continue
            if match and match not in (minute.get("title") or ""):
                continue
            seen.add(token)
            yield token
        if not result.get("has_more"):
            break
        page = result.get("page_token")
        if not page or page in pages:
            raise ValueError("妙记搜索分页异常")
        pages.add(page)


def poll_start(db, scope, since):
    """Persist the initial lower bound even if the very first request fails."""
    db.execute("CREATE TABLE IF NOT EXISTS checkpoints "
               "(scope TEXT PRIMARY KEY, scan_from TEXT NOT NULL, last_success TEXT)")
    now = datetime.now().astimezone()
    if since:
        start = datetime.fromisoformat(since)
        if start.tzinfo is None or start > now:
            raise ValueError("--since 需要带时区的过去时间")
    else:
        start = now
    db.execute("INSERT OR IGNORE INTO checkpoints(scope, scan_from) VALUES (?, ?)",
               (scope, start.isoformat()))
    row = db.execute("SELECT scan_from FROM checkpoints WHERE scope=?", (scope,)).fetchone()
    return datetime.fromisoformat(row[0])


def polled_tokens(cli, uid, match, seconds, *, start=None, checkpoint=None):
    start = start or datetime.now().astimezone()
    next_tick = monotonic()
    deadline = next_tick + seconds if seconds is not None else None
    seen = set()
    log(f"每 {POLL_SECONDS // 60} 分钟轮询本人新建的会议妙记，搜索起点 {start.isoformat(timespec='seconds')}")
    while True:
        scan_start = datetime.now().astimezone()
        before = len(seen)
        try:
            yield from search_new(cli, uid, start, match, seen)
            # Reaching here means all pages were read and each token was durably queued.
            start = max(start, scan_start - timedelta(days=1))
            if checkpoint:
                checkpoint(start, scan_start)
            log(f"本轮搜索完成，发现 {len(seen) - before} 份匹配妙记，按妙记标识去重")
            if len(seen) > 10000:
                seen.clear()  # SQLite still prevents duplicate jobs.
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            code = getattr(error, "code", "")
            if code == "99991672" or (deadline is not None and next_tick + POLL_SECONDS > deadline):
                raise
            log(f"本轮搜索失败（{type(error).__name__} {code}），下一轮重试")
        now = monotonic()
        next_tick += POLL_SECONDS
        while next_tick < now:
            next_tick += POLL_SECONDS
        if deadline is not None and (next_tick > deadline or now >= deadline):
            break
        sleep(next_tick - now)


def listen(match, seconds, upload, *, poll=True, since=None):
    if since and not poll:
        raise ValueError("--since 仅适用于轮询模式")
    deepseek_settings()
    if match is not None and not match.strip():
        raise ValueError("标题筛选不可为空")
    cli = FeishuCLI()
    app = os.environ.get("FEISHU_APP_ID", "").strip()
    if not re.fullmatch(r"cli_[a-zA-Z0-9]+", app):
        raise ValueError("请检查 A 企业应用 ID")
    user = status(cli, app)
    uid = user.get("openId")
    if not uid or user.get("tokenStatus") in {"expired", "revoked", "missing"}:
        raise ValueError("需要先登录飞书用户")
    current = cli.run_json("api", "GET", "/open-apis/authen/v1/user_info", "--as", "user")
    if current.get("open_id") != uid:
        raise ValueError("飞书授权用户与 CLI 当前用户不一致")
    scope = json.dumps([app, uid, match, upload] + (["owned"] if poll else []))
    DATA_DIR.mkdir(exist_ok=True, parents=True)
    with (DATA_DIR / ".archive.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("本目录已有自动归档实例") from None
        path = DATA_DIR / ".archive.sqlite3"
        with closing(sqlite3.connect(path, isolation_level=None, check_same_thread=False)) as db:
            path.chmod(0o600)
            db.execute("CREATE TABLE IF NOT EXISTS jobs (scope TEXT, token TEXT, state TEXT, PRIMARY KEY(scope, token))")
            db_lock = Lock()

            def checkpoint(start, completed):
                with db_lock:
                    db.execute("UPDATE checkpoints SET scan_from=?, last_success=? WHERE scope=?",
                               (start.isoformat(), completed.isoformat(), scope))

            if poll:
                start = poll_start(db, scope, since)
                tokens = polled_tokens(cli, uid, match, seconds, start=start, checkpoint=checkpoint)
            else:
                tokens = subscribed_tokens(cli, match, seconds or 900)
            return consume(db, cli, app, scope, match, upload, tokens, uid if poll else None, db_lock)


def consume(db, cli, app, scope, match, upload, tokens, owner, db_lock):
    # Persist before dispatch. One worker serializes inference without blocking the CLI event stream.
    jobs = []

    def handle(token):
        result = run_job(cli, token, app, match, upload, owner)
        with db_lock:
            db.execute("UPDATE jobs SET state=? WHERE scope=? AND token=?", (result, scope, token))

    with ThreadPoolExecutor(max_workers=1) as worker:
        pending = db.execute("SELECT token FROM jobs WHERE scope=? AND state IN ('pending','failed')", (scope,))
        for (token,) in pending.fetchall():
            jobs.append(worker.submit(handle, token))
        count = 0
        for token in tokens:
            for job in jobs:
                if job.done():
                    job.result()
            jobs = [job for job in jobs if not job.done()]
            with db_lock:
                inserted = db.execute("INSERT OR IGNORE INTO jobs VALUES (?, ?, 'pending')", (scope, token))
            if inserted.rowcount:
                count += 1
                log("发现新的会议妙记，已加入本地队列")
                jobs.append(worker.submit(handle, token))
            else:
                log("重复妙记，已跳过")
    for job in jobs:
        job.result()
    log(f"本次监听结束，新增 {count} 个会议任务")
    return int(bool(db.execute("SELECT 1 FROM jobs WHERE scope=? AND state='failed'", (scope,)).fetchone()))
