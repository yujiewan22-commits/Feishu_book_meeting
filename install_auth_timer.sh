#!/usr/bin/env bash
# Run as the same Ubuntu user that authorized the meeting CLI.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -s)" != Linux || $EUID == 0 ]]; then
    echo "请用已授权飞书 CLI 的 Ubuntu 普通用户执行，不要使用 sudo。" >&2
    exit 1
fi
systemctl --user show-environment >/dev/null
.venv/bin/python feishumeeting_tool/main.py auth-keepalive --force --no-notify

umask 077
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$units"
name=feishu-minutes-auth
root=$(.venv/bin/python - <<'PY'
import json, os
print(json.dumps(os.getcwd(), ensure_ascii=False)[1:-1].replace("%", "%%").replace("$", "$$"))
PY
)

cat >"$units/$name.service" <<EOF
[Unit]
Description=Check Feishu Minutes user authorization

[Service]
Type=oneshot
ExecStart="$root/.venv/bin/python" "$root/feishumeeting_tool/main.py" auth-keepalive
TimeoutStartSec=5min
UMask=0077
EOF

cat >"$units/$name.timer" <<EOF
[Unit]
Description=Check Feishu Minutes authorization every 30 minutes

[Timer]
OnStartupSec=30s
OnCalendar=*-*-* *:00,30:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now "$name.timer"
systemctl --user list-timers "$name.timer" --no-pager
