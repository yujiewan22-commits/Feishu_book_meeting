#!/usr/bin/env bash
# Prepare a second checkout. Never stop, enable or start a service.
set -euo pipefail
umask 077
old="$HOME/projects/feishu_booking_meeting_app"
if [[ "$(uname -s)" != Linux || $EUID == 0 ]]; then
    echo "请以原预约服务的 Ubuntu 普通用户运行。" >&2
    exit 1
fi
if [[ ${1:-} == --check ]]; then
    uname -m
    id -un
    systemctl show feishu-booking-meeting.service -p ActiveState -p User -p WorkingDirectory -p UnitFileState
    for tool in git curl tar sha256sum python3 systemd-analyze; do
        command -v "$tool" || { echo "缺少命令 $tool" >&2; exit 1; }
    done
    git --version
    python3 --version
    python3 -m venv --help >/dev/null
    python3 -m ensurepip --version
    df -h "$HOME"
    loginctl show-user "$USER" -p Linger || true
    python3 - "$old/.env" <<'PY'
import re, sys
from pathlib import Path
source = Path(sys.argv[1])
if not source.is_file():
    raise SystemExit("未找到旧预约配置，请核对旧服务目录")
names = set(re.findall(r"(?m)^\s*(?:export\s+)?([A-Z0-9_]+)\s*=", source.read_text()))
required = ["APP_ID_A", "APP_SECRET_A", "APP_ID_B", "APP_SECRET_B", "DIFY_API_URL", "DIFY_API_KEY"]
for name in required:
    print(name, "已声明" if name in names else "缺失")
if not names.issuperset(required):
    raise SystemExit("缺少旧服务配置，无法自动迁移")
if sys.version_info < (3, 10):
    raise SystemExit("需要 Python 3.10 或更高版本")
PY
    exit 0
fi
if [[ ${1:-} != --prepare || $# != 1 ]]; then
    echo '用法：bash feishumeeting_tool/prepare_ubuntu.sh --check 或 --prepare' >&2
    exit 2
fi
cd "$(dirname "$0")/.."
if [[ "$(pwd -P)" != "$(realpath "$HOME/projects/feishu_meeting/Code")" ]]; then
    echo "请从集成版目录 ~/projects/feishu_meeting/Code 启动预部署。" >&2
    exit 1
fi
if systemctl --user is-active --quiet feishu-meeting.service; then
    echo "集成版已运行，请按手册的日常更新流程操作。" >&2
    exit 1
fi
python3 -m venv .venv
.venv/bin/python -m pip install -r feishumeeting_tool/requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m unittest discover -s feishumeeting_tool
.venv/bin/python feishumeeting_tool/import_booking_env.py "$old/.env"
.venv/bin/python feishumeeting_tool/import_booking_env.py "$old/.env" --check

arch=$(dpkg --print-architecture)
case "$arch" in
  amd64) sha=cd7363f731c9e5dd2becd909837922cffea8aad229d581a84eb13c6aa0ce6808 ;;
  arm64) sha=166e95ffaec34f82123f50316480250329884c09e71a6f92313047e2c5c3fa5d ;;
  *) echo "请手动安装匹配的 Linux 版飞书 CLI" >&2; exit 1 ;;
esac
if [[ ! -e .tools/lark-cli ]]; then
    tmp=$(mktemp -d)
    trap 'rm -rf -- "$tmp"' EXIT
    file="lark-cli-1.0.100-linux-${arch}.tar.gz"
    curl -fsSL "https://github.com/larksuite/cli/releases/download/v1.0.100/$file" -o "$tmp/$file"
    printf '%s  %s\n' "$sha" "$tmp/$file" | sha256sum -c -
    tar -xzf "$tmp/$file" -C "$tmp"
    install -d -m 700 .tools
    install -m 700 "$(find "$tmp" -type f -name lark-cli -print -quit)" .tools/lark-cli
fi
.tools/lark-cli --version
# A staged unit is not installed or activated here.
systemd-analyze --user verify "$PWD/feishumeeting_tool/feishu-meeting.service"
echo "预部署检查通过。请执行 setup 和 booking auth。旧服务保持不变，新服务未启动。"
