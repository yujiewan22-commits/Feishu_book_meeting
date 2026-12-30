"""Import only the required settings from the old Ubuntu booking service."""
import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from dotenv import dotenv_values


COMPONENT = Path(__file__).resolve().parent
OLD_CONFIG = Path.home() / "projects/feishu_booking_meeting_app/.env"


def write_new(path: Path, values: dict[str, str]) -> None:
    with TemporaryDirectory(dir=path.parent) as tmp:
        candidate = Path(tmp) / "settings"
        with candidate.open("x", encoding="utf-8") as stream:
            candidate.chmod(0o600)
            for key, value in values.items():
                escaped = value.replace("\\", "\\\\").replace("'", "\\'")
                stream.write(f"{key}='{escaped}'\n")
        # Publish complete files only. Never replace an existing service configuration.
        if dotenv_values(candidate, interpolate=False) != values:
            raise ValueError("配置无法完整保存，请检查文件格式")
        os.link(candidate, path)


def migrate(source: Path, directory: Path = COMPONENT, *, check: bool = False) -> None:
    if not source.is_file():
        raise ValueError("找不到旧预约项目的 .env，请指定实际文件路径")
    old = dotenv_values(source, interpolate=False)
    required = ("APP_ID_A", "APP_SECRET_A", "APP_ID_B", "APP_SECRET_B", "DIFY_API_URL", "DIFY_API_KEY")
    missing = [key for key in required if not (old.get(key) or "").strip()]
    if missing:
        raise ValueError("旧配置缺少 " + ", ".join(missing) + "，请核对旧服务实际配置")
    url = urlsplit(old["DIFY_API_URL"])
    if url.scheme not in ("http", "https") or not url.hostname:
        raise ValueError("旧 DIFY_API_URL 无效")
    main = directory / ".env"
    booking = directory / "booking/.env"
    a = {"FEISHU_APP_ID": old["APP_ID_A"], "FEISHU_APP_SECRET": old["APP_SECRET_A"]}
    b = {key: old[key] for key in ("APP_ID_B", "APP_SECRET_B", "B_TENANT_ID", "TIMEZONE",
                                  "JOIN_MEETING_PERMISSION", "ALLOW_ATTENDEES_START",
                                  "DIFY_API_URL", "DIFY_API_KEY") if old.get(key) is not None}
    for path, values in ((main, a), (booking, b)):
        if path.exists():
            local = dotenv_values(path, interpolate=False)
            conflicts = [key for key in values if local.get(key) != values[key]]
            if conflicts:
                raise ValueError(f"{path.relative_to(directory)} 已有不同配置，保留原文件，请核对 " +
                                 ", ".join(conflicts))
        elif check:
            raise ValueError(f"缺少 {path.relative_to(directory)}，请先迁移")
    if not check:
        if not main.exists():
            template = dotenv_values(directory / ".env.example", interpolate=False)
            write_new(main, {**template, **a, "LARK_CLI": ".tools/lark-cli"})
        if not booking.exists():
            write_new(booking, b)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="从 Ubuntu 旧预约应用迁移配置，保留已有 .env")
    parser.add_argument("source", nargs="?", type=Path, default=OLD_CONFIG, help="旧项目的 .env 路径")
    parser.add_argument("--check", action="store_true", help="只核对配置，不写文件或调用 Dify")
    args = parser.parse_args()
    try:
        migrate(args.source.expanduser(), check=args.check)
    except (ValueError, OSError) as error:
        parser.exit(1, f"迁移检查失败：{error}\n")
    print("配置核对通过，沿用旧项目的 A、B 企业与 Dify 配置。未复制登录令牌。")
