import argparse
import getpass
import os
from pathlib import Path
import subprocess
import sys

from feishu import FeishuCLI, app_credentials, load_settings, minute_link
from meeting_events import listen_for_meetings
from meeting_summary import summarize_transcript


def positive_number(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("请输入大于 0 的整数")
    return number


def setup_application(cli: FeishuCLI, app_id: str | None) -> None:
    if app_id:
        if not sys.stdin.isatty():
            raise ValueError("请在 PyCharm Terminal 中运行 setup --app-id，以便安全输入 App Secret")
        secret = getpass.getpass("App Secret: ")
        if not secret.strip():
            raise ValueError("App Secret 不能为空")
    else:
        app_id, secret = app_credentials()
        if not app_id and not secret.strip():
            cli.run("config", "init", "--brand", "feishu", "--new")
            return
        if not app_id or not secret.strip():
            raise ValueError("请在 feishumeeting_tool/.env 中同时填写 FEISHU_APP_ID 和 FEISHU_APP_SECRET")

    if "\n" in secret or "\r" in secret:
        raise ValueError("App Secret 应填写为单行")
    cli.run(
        "config", "init", "--brand", "feishu", "--app-id", app_id,
        "--app-secret-stdin", input_text=secret + "\n",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="飞书会议预约、妙记采集与归档")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("status", help="查看 CLI 版本和应用身份配置")
    keepalive = commands.add_parser("auth-keepalive", aliases=["授权保活"], help="检查并续期妙记用户授权，失效时通知")
    keepalive.add_argument("--watch", action="store_true", help="启动后持续运行，每 30 分钟检查一次")
    keepalive.add_argument("--force", action="store_true", help="本次立即调用只读用户接口验证身份")
    keepalive.add_argument("--no-notify", action="store_true", help="只检查和续期，不发送飞书通知")
    commands.add_parser("auth-test-notify", aliases=["测试授权提醒"], help="向提醒接收人发送一条飞书测试消息")
    booking = commands.add_parser("booking", aliases=["预约会议"], help="B 企业机器人预约 A 企业日历会议")
    actions = booking.add_subparsers(dest="action", required=True)
    actions.add_parser("status", help="检查 A 企业用户授权和预约组件配置")
    actions.add_parser("whoami", help="查看当前 A 企业日历用户")
    actions.add_parser("auth", help="在妙记用户原有授权范围上补充预约权限")
    actions.add_parser("run", help="启动预约机器人和共享授权保活")
    actions.add_parser("search", help="查询 A 企业通讯录中的关联组织成员").add_argument("query")
    setup = commands.add_parser("setup", help="读取组件 .env 绑定应用，或创建飞书 CLI 测试应用")
    setup.add_argument("--app-id", help="绑定已有的飞书自建应用")
    listen = commands.add_parser("listen", help="通过飞书应用长连接接收企业会议结束事件")
    listen.add_argument("--seconds", type=positive_number, default=180, help="监听时长，默认 180 秒")
    listen.add_argument("--limit", type=positive_number, default=1, help="收到多少条事件后结束，默认 1 条")
    listen.add_argument("--topic", help="按会议主题精确匹配一场测试会")
    archive = commands.add_parser("archive", help="每 10 分钟搜索新会议妙记并自动授权、导出和生成纪要")
    target = archive.add_mutually_exclusive_group()
    target.add_argument("--match", help="仅处理妙记标题包含该文字的会议")
    target.add_argument("--all-meetings", action="store_true", help="不按标题筛选（默认）")
    archive.add_argument("--since", help="首次轮询补漏起点，须含时区，如 2026-12-30T15:16:46+08:00")
    archive.add_argument("--seconds", type=positive_number, help="限制发现窗口的秒数，默认持续轮询")
    mode = archive.add_mutually_exclusive_group()
    mode.add_argument("--poll", dest="poll", action="store_true", default=True, help="默认每 10 分钟轮询")
    mode.add_argument("--events", dest="poll", action="store_false", help="仅用于事件联调，默认 900 秒")
    archive.add_argument("--upload", action="store_true", help="将项目纪要写入对应的飞书多维表格")
    archive.add_argument("--grant-manager", action="store_true", required=True,
                         help="允许用当前用户给本应用授予匹配妙记的可管理权限")

    transcript = commands.add_parser("transcript", help="导出妙记逐字稿")
    transcript.add_argument("source", nargs="?", help="妙记链接或 minute_token，默认读取 FEISHU_MINUTE_SOURCE")
    summary = commands.add_parser("summarize", help="使用 DeepSeek API 将逐字稿整理成会议纪要")
    summary.add_argument("source", type=Path, help="已导出的 TXT 逐字稿路径")
    summary.add_argument("--output", type=Path, help="纪要 Markdown 路径，默认保存在 data/feishu/meeting_minutes")
    pdf = commands.add_parser("pdf", help="将会议纪要 Markdown 排版成 PDF")
    pdf.add_argument("source", type=Path, help="会议纪要 Markdown 路径")
    pdf.add_argument("--output", type=Path, help="PDF 输出路径，默认与 Markdown 同名同目录")
    upload = commands.add_parser("upload", aliases=["上传多维表格"], help="上传多维表格，跳过已有妙记",
                                 description="按妙记链接查重，只为未收录的妙记新建记录并上传 PDF。")
    upload.add_argument("sources", type=Path, nargs="+", help="一个或多个会议纪要 Markdown 路径")
    upload.add_argument("--project", choices=("阿城", "生产"), help="仅上传指定项目的会议纪要")
    args = parser.parse_args()

    try:
        load_settings()
        if args.command == "archive":
            from auto_archive import listen
            return listen(args.match, args.seconds, args.upload, poll=args.poll, since=args.since)
        if args.command in ("booking", "预约会议"):
            from booking import execute
            return execute(args.action, getattr(args, "query", None))
        if args.command in ("auth-test-notify", "测试授权提醒"):
            from auth_manager import send_test_notice
            send_test_notice()
            return 0
        if args.command in ("auth-keepalive", "授权保活"):
            from auth_manager import run_keepalive
            return run_keepalive(watch=args.watch, force=args.force, notify=not args.no_notify)
        if args.command == "listen":
            listen_for_meetings(seconds=args.seconds, limit=args.limit, topic=args.topic)
            return 0
        if args.command == "summarize":
            path = summarize_transcript(args.source, args.output)
            print(f"已保存会议纪要\n{path}")
            return 0
        if args.command == "pdf":
            try:
                from meeting_pdf import render_pdf
            except ModuleNotFoundError as error:
                raise ValueError("PDF 生成需要 ReportLab，请在项目虚拟环境安装 requirements.txt") from error
            print(f"已保存会议纪要 PDF\n{render_pdf(args.source, args.output)}")
            return 0
        if args.command in ("upload", "上传多维表格"):
            try:
                from upload_bitable import upload_minutes
            except ModuleNotFoundError as error:
                raise ValueError("上传需要 ReportLab，请在项目虚拟环境安装 requirements.txt") from error
            failed = False
            matched = 0
            for source in args.sources:
                try:
                    result = upload_minutes(source, project_filter=args.project)
                    if result is not None:
                        matched += 1
                        print(f"{source.name}\n{result}", flush=True)
                except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                    print(f"{source.name}：{error}", file=sys.stderr)
                    failed = True
            if args.project:
                print(f"{args.project}项目处理完成 {matched} 份（含已存在的记录）")
            return int(failed)
        cli = FeishuCLI()
        match args.command:
            case "setup":
                setup_application(cli, args.app_id)
            case "transcript":
                source = args.source or os.getenv("FEISHU_MINUTE_SOURCE", "")
                link = minute_link(source)
                path = cli.export_transcript(link)
                print(f"逐字稿（{path.stat().st_size} 字节）\n{path}\n妙记链接：{link}")
            case _:
                cli.run("--version")
                cli.run("whoami", "--as", "bot")
    except subprocess.CalledProcessError as error:
        return error.returncode
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(str(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
