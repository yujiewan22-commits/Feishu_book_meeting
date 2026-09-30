import argparse
from datetime import datetime

from auth.user_auth import UserAuth
from config import B_RELATED_USER_ID, validate_config
from services.calendar_service import CalendarService


def parse_local_datetime(text: str) -> datetime:
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError:
        raise argparse.ArgumentTypeError(
            "时间格式必须为：YYYY-MM-DD HH:MM，例如 2026-09-30 14:00"
        )


def cmd_auth(_args):
    UserAuth().login()


def cmd_whoami(_args):
    info = UserAuth().get_user_info()
    print("当前 user_access_token 对应用户：")
    print(f"name     = {info.get('name')}")
    print(f"open_id  = {info.get('open_id')}")
    print(f"union_id = {info.get('union_id')}")
    print(f"user_id  = {info.get('user_id')}")


def cmd_create(args):
    attendee_id = args.attendee_id or B_RELATED_USER_ID
    if not attendee_id:
        validate_config(require_attendee=True)

    service = CalendarService()

    result = service.create_event_with_attendee(
        summary=args.title,
        start_at=args.start,
        end_at=args.end,
        attendee_user_id=attendee_id,
        description="由 Python 使用 A 企业固定用户的 user_access_token 创建。",
    )

    event = result["event"]

    print("\n✅ 创建成功")
    print(f"calendar_id = {result['calendar_id']}")
    print(f"event_id    = {event.get('event_id')}")
    print(f"summary     = {event.get('summary')}")
    print(f"app_link    = {event.get('app_link')}")
    print("\n✅ 已执行添加关联组织参与人请求")
    print(result["attendee_result"])


def cmd_logout(_args):
    UserAuth().logout_local()


def build_parser():
    parser = argparse.ArgumentParser(
        description="飞书 user_access_token 跨关联组织日程验证项目"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_auth = sub.add_parser("auth", help="以 A 企业固定用户身份完成 OAuth 授权")
    p_auth.set_defaults(func=cmd_auth)

    p_who = sub.add_parser("whoami", help="查看当前 user_access_token 对应的用户")
    p_who.set_defaults(func=cmd_whoami)

    p_create = sub.add_parser(
        "create",
        help="在 A 用户主日历创建原生飞书会议，并添加关联组织 B 用户",
    )
    p_create.add_argument("--title", default="AB 企业跨组织会议测试")
    p_create.add_argument("--start", required=True, type=parse_local_datetime)
    p_create.add_argument("--end", required=True, type=parse_local_datetime)
    p_create.add_argument(
        "--attendee-id",
        default="",
        help="A 用户视角可识别的 B 关联组织用户 ID；不填则读取 .env",
    )
    p_create.set_defaults(func=cmd_create)

    p_logout = sub.add_parser("logout-local", help="仅删除本地 token 文件")
    p_logout.set_defaults(func=cmd_logout)

    return parser


if __name__ == "__main__":
    args = build_parser().parse_args()
    args.func(args)
