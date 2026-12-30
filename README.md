# 飞书跨企业会议预约与妙记归档组件

本组件把原预约项目的 B 企业机器人接入当前项目，由 A 企业固定用户创建日程。预约、妙记管理和多维表格上传共用 A 企业的飞书 CLI 配置。

```text
B 企业用户 → B 机器人 → 固定格式解析或 Dify 多轮对话
         → B 通讯录查预约人 → A 关联组织搜索 → A 主日历创建日程和原生视频会议
         → 邀请预约人 → 机器人回复日程链接

已有妙记链接 → 导出 TXT → Ollama 整理 Markdown → 选择项目 → 上传 PDF 到多维表格
```

**部署范围**　`booking run` 常驻运行预约机器人和授权保活。会后归档由独立命令执行。当前 `listen` 仅用于短时验证企业会议结束事件，尚未串联新妙记发现、协作者授权、逐字稿下载和自动上传。

**第一次迁移**　依次完成第 1～4 节。在第 5 节切换时才停旧服务。第 6～8 节说明业务规则和会后归档，第 9～11 节用于排错、回滚和二次开发。

[安装](#1-安装) · [首次授权](#2-a-企业首次用户授权) · [关联组织搜索](#3-先测试关联组织搜索) · [机器人](#4-b-企业机器人配置) · [上线验收](#5-启动完整预约流程) · [会后归档](#7-会后妙记与归档) · [常用命令](#8-常用命令) · [排错](#9-常见问题) · [回滚](#10-回滚与日常更新) · [源码索引](#11-组件开发索引)

## 1. 安装

### 1.1 部署约定

| 项目 | 本文示例 |
| --- | --- |
| Ubuntu 主机与运行用户 | `bobo@<服务器地址>` |
| 旧项目目录 | `/home/bobo/projects/feishu_booking_meeting_app` |
| 旧服务（系统级） | `feishu-booking-meeting.service`，使用 `sudo systemctl` |
| 新项目工作目录 | `/home/bobo/projects/feishu_meeting/Code` |
| 新服务（用户级） | `feishu-meeting.service`，使用 `systemctl --user` |
| Python 与 CLI | 现有服务器为 Ubuntu 26.04、Python 3.14。本文固定飞书 CLI 1.0.100，与开发机一致 |

新目录和服务名是建议值。若更换用户名或路径，请同步修改传输命令与服务配置。下文除注明 Mac 外，均以 Ubuntu 的 `bobo` 用户执行。请勿使用 `sudo` 运行项目或登录飞书 CLI。保留旧项目及其授权文件，便于回滚。

### 1.2 准备服务器

```bash
read -r -p "Ubuntu 地址 " server
ssh "bobo@$server"
```

在 Ubuntu 上确认旧服务路径与启用状态。记录输出，回滚时按原状态恢复。此处不停止服务。

```bash
systemctl show feishu-booking-meeting.service -p FragmentPath -p User -p ActiveState -p UnitFileState
sudo apt-get update
sudo apt-get install -y python3 python3-venv ca-certificates curl git tzdata
python3 --version
dpkg --print-architecture
mkdir -p "$HOME/projects"
```

### 1.3 从原 Git 仓库的集成分支部署

Git 根目录为 `Code/feishumeeting_tool`，对应原预约仓库的 `integrated-meetings` 分支。旧版保留在 `dify_version` 分支。运行命令仍从上级 `Code` 目录执行，虚拟环境、CLI 和业务数据都放在仓库外。不要在 Ubuntu 旧服务目录里直接切换分支。

在 Mac 的 `Code` 目录打开终端，进入组件目录后核对并推送本地提交。

```bash
cd feishumeeting_tool
git status -sb
git log -1 --oneline
git push -u origin integrated-meetings
```

在 Ubuntu 上用有仓库读取权限的账号克隆到**新目录**。若已有同名目录，先核对分支和提交，不要覆盖或删除它。下列命令使用 HTTPS，已有 GitHub SSH 授权时可改用该仓库的 SSH 地址。不要把访问令牌写进 URL。

```bash
mkdir -p "$HOME/projects/feishu_meeting/Code"
cd "$HOME/projects/feishu_meeting/Code"
git clone --branch integrated-meetings --single-branch \
  https://github.com/yujiewan22-commits/Feishu_book_meeting.git feishumeeting_tool
git -C feishumeeting_tool log -1 --oneline
bash feishumeeting_tool/prepare_ubuntu.sh --check
```

核对与 Mac 的提交号一致。预检只读查看旧服务、Python、磁盘和旧配置的字段名，不显示配置值。若旧服务目录或用户不同，先修改部署路径。旧服务配置应当来自 `~/projects/feishu_booking_meeting_app/.env`。若 systemd 另行覆盖 Dify 配置，需先确认旧服务实际使用的值。

### 1.4 准备集成版

在新目录执行以下命令。脚本创建 Linux 虚拟环境、安装依赖、运行离线测试、迁移配置并验证 systemd 单元。不会操作旧服务、替用户登录或启用新服务。

```bash
cd "$HOME/projects/feishu_meeting/Code"
bash feishumeeting_tool/prepare_ubuntu.sh --prepare
```

[预部署脚本](prepare_ubuntu.sh) 在缺少 `.tools/lark-cli` 时，从[官方发行包](https://github.com/larksuite/cli/releases/tag/v1.0.100)下载匹配的 Linux amd64 或 arm64 版本，校验[官方 SHA-256](https://github.com/larksuite/cli/releases/expanded_assets/v1.0.100)后安装。已有 CLI 时保留原文件并显示版本。若 GitHub 无法访问，可手动校验并放入 Linux 版二进制文件，赋予执行权限，再重跑脚本。

### 1.5 两份配置文件

[迁移工具](import_booking_env.py) 在服务器本机读取旧预约应用的配置，仅按下表映射字段。直接沿用旧服务的 `DIFY_API_URL` 和 `DIFY_API_KEY`，不从 Mac 拷贝，不使用样例默认地址覆盖。工具只新建缺失的文件，权限为 `600`。如果已有不同值，工具会报告冲突字段并停止。以下命令可以重复核对，不会写文件或调用 Dify。

```bash
.venv/bin/python feishumeeting_tool/import_booking_env.py --check
```

新建的 A 企业配置不会包含项目表格链接。若要归档，需在服务器另填两张子表链接。可用 `nano feishumeeting_tool/.env` 修改。后续拉取代码不会覆盖这两份本地配置。

**A 企业与妙记**　[feishumeeting_tool/.env.example](.env.example)

| 新配置项 | 来源及用途 |
| --- | --- |
| `FEISHU_APP_ID`、`FEISHU_APP_SECRET` | 原预约项目 `APP_ID_A`、`APP_SECRET_A`。在本机集成时已核对为同一应用 |
| `LARK_CLI` | 按本文安装时填 `.tools/lark-cli`，相对 `Code` 目录 |
| `LARKSUITE_CLI_CONFIG_DIR` | 填 `.lark-cli`，相对 `feishumeeting_tool` 目录 |
| `FEISHU_AUTH_ALERT_OPEN_ID` | 可选，填写 A 应用下接收提醒的 open_id。留空默认使用当前或上次识别的用户 |
| `FEISHU_MINUTE_SOURCE` | 可选，导出时未传参数则使用这条妙记链接或标识 |
| `FEISHU_SUMMARY_MODEL`、`FEISHU_PDF_FONT` | 默认 `qwen3:32b` 和随附中文字体。仅运行预约时无需安装 Ollama |
| `FEISHU_BITABLE_PRODUCTION_URL`、`FEISHU_BITABLE_ACHENG_URL` | 分别填写两个项目的会议纪要子表链接，保留 `table` 查询参数。只运行预约时可暂留空 |

**B 企业与 Dify**　[feishumeeting_tool/booking/.env.example](booking/.env.example)

| 配置项 | 迁移方法 |
| --- | --- |
| `APP_ID_B`、`APP_SECRET_B` | 从旧项目同名项迁移。B 机器人用这组应用凭证连接飞书 |
| `B_TENANT_ID` | 沿用旧值。对应 A 侧搜索结果中的 `meta_data.tenant_id`，用于排除其他关联组织 |
| `DIFY_API_URL`、`DIFY_API_KEY` | 使用服务器旧配置的原值。若地址中包含 `localhost`，Dify 应在该 Ubuntu 主机可访问。缺少任一项时，可使用固定格式预约 |
| `TIMEZONE` | 原值 `Asia/Shanghai`，用于计算当前日期及日程时间 |
| `JOIN_MEETING_PERMISSION` | 原项目本地配置为 `anyone_can_join`，样例为 `only_event_attendees`。部署时明确选择入会范围 |
| `ALLOW_ATTENDEES_START` | 原值 `true`，允许参与者发起会议 |

旧版的 `OAUTH_SCOPES` 和 `data/user_token.json` 不需要复制。不要将 App Secret、Dify 密钥、登录授权链接或 Token 写入开发文档、工单和服务单元。

## 2. A 企业首次用户授权

### 2.1 配置应用并登录

确认 A 企业自建应用已开通且发布用户权限 `calendar:calendar`、`calendar:calendar:read`、`contact:user:search` 和 `offline_access`，并允许刷新用户凭证。填妥 A 企业的应用凭证后再执行 `setup`，两项留空会进入创建新应用流程。

```bash
.venv/bin/python feishumeeting_tool/main.py setup
.venv/bin/python feishumeeting_tool/main.py status
.venv/bin/python feishumeeting_tool/main.py booking auth
.venv/bin/python feishumeeting_tool/main.py booking whoami
.venv/bin/python feishumeeting_tool/main.py booking status
```

使用 **A 企业负责持有会议日程的固定用户** 打开终端给出的链接并确认。核对 `booking whoami` 显示的用户。根命令 `status` 只看 CLI 和应用身份，`booking status` 会实际查询当前用户并核对预约权限、B 企业配置及入会设置。它不会验证 Dify 或建立 B 企业长连接。

`booking auth` 在 CLI 当前可读到的授权范围上追加预约权限。全新登录时只保证请求预约所需权限。若 Ubuntu 还要同步多维表格，需另外为该用户开通目标表访问、附件上传、读写记录及解析知识库节点等权限。使用以下命令时保持同一配置目录。按应用实际开通的权限审核授权页面，已有用户需保留正在使用的其他权限。

```bash
export LARKSUITE_CLI_CONFIG_DIR="$PWD/feishumeeting_tool/.lark-cli"
.tools/lark-cli auth status --json --verify
```

需要补充归档权限时，可在已成功上传的 Mac 上，从 `Code` 目录执行上面两行命令，核对 `identities.user.scope`。在 Ubuntu 上只输入确认要沿用的权限名，以空格分隔，包含预约的四项权限。不要复制任何凭证或整段 JSON。

```bash
export LARKSUITE_CLI_CONFIG_DIR="$PWD/feishumeeting_tool/.lark-cli"
read -r -p "确认后的完整用户权限列表 " scopes
if [ -n "$scopes" ]; then
  .tools/lark-cli auth login --scope "$scopes"
fi
.venv/bin/python feishumeeting_tool/main.py booking status
```

### 2.2 续期和通知

```bash
.venv/bin/python feishumeeting_tool/main.py 授权保活 --force --no-notify
```

看到「用户接口验证通过」及两个有效期后，再验证提醒接收人。下面命令会由 **A 企业应用机器人发送一条真实私信**，需要机器人已启用、接收人在可用范围内，并具有 `im:message:send_as_bot` 或等效权限。

```bash
.venv/bin/python feishumeeting_tool/main.py 测试授权提醒
```

- 预约服务启动时验证用户，运行中每 30 分钟检查一次。需要刷新或距离上次在线验证已满 6 小时时，调用只读用户接口，由 CLI 按需续期。正常运行期间不必另开 `--watch`。
- 已确认授权失效时立即尝试通知。网络或检查异常连续出现 3 次才告警。同类提醒发送成功后 24 小时内不重复发送。若应用本身或网络不可用，还需检查系统日志。
- 刷新期限不足 24 小时或 CLI 记录的授权已满 350 天时提前提醒。按[飞书用户凭证刷新说明](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/authentication-management/access-token/refresh-user-access-token-v3)，刷新凭证只能使用一次，授权满 365 天需重新授权。以实际返回的到期时间为准。
- 若只运行妙记模块，可执行 `bash feishumeeting_tool/install_auth_timer.sh` 安装独立的 `feishu-minutes-auth.timer`。此定时器只维护用户授权，不启动预约或归档。旧版预约服务的凭证不受本组件管理。

## 3. 先测试关联组织搜索

在 A 企业用户下搜索一位确知属于 B 企业的同事。将示例姓名替换为实际姓名。

```bash
.venv/bin/python feishumeeting_tool/main.py booking search "示例姓名"
```

期望返回以下结构，示例已脱敏。

```json
[
  {"name": "示例姓名", "open_id": "ou_example", "tenant_id": "示例租户ID"}
]
```

只保留跨组织候选人。核对姓名和 B 租户。若为空、同名无法区分或匹配过多，先检查通讯录可见范围、关联组织和 `B_TENANT_ID`。此命令不会创建会议。

## 4. B 企业机器人配置

1. 在 B 企业自建应用中启用机器人，配置长连接事件接收，订阅 `im.message.receive_v1`。
2. 开通与聊天场景对应的消息接收权限、机器人发送消息权限，以及查询 B 企业用户资料所需的通讯录权限和数据范围。将测试用户纳入应用可用范围，发布配置。
3. 对照原 Dify 工作流核对输入和输出。预约对话及发送者标识会传给配置的工作流。固定格式解析在本地执行。
4. 保持旧服务在线直到切换窗口。不要在 Mac 的 PyCharm 和 Ubuntu 同时启动同一 B 应用的预约监听。

| Dify 字段 | 含义 |
| --- | --- |
| `inputs.user_input`、`inputs.current_date` | 本轮消息和按配置时区计算的日期 |
| `inputs.current_step` | 当前待补字段，通常为 `title`、`start` 或 `end` |
| `inputs.current_title`、`inputs.current_start_text`、`inputs.current_end_text` | 已收集的信息。工作流可以据此理解「一个半小时」等补充说明 |
| `user`、`response_mode` | B 侧发送者标识和 `blocking` |
| `data.outputs` | 返回 `title`、`start_text`、`end_text`。时间格式为 `YYYY-MM-DD HH:MM`，空字段保留上轮内容 |

## 5. 启动完整预约流程

### 5.1 准备服务单元

前面的预部署只校验[服务文件](feishu-meeting.service)，不启动它。以下为后续上线步骤。请先确认运行用户、目录及配置，等待明确切换指令后再安装并启用服务。开启 linger 让该用户的服务可在无人登录时运行，详见 [Ubuntu loginctl 手册](https://manpages.ubuntu.com/manpages/noble/man1/loginctl.1.html)。

```bash
cd "$HOME/projects/feishu_meeting/Code"
sudo loginctl enable-linger bobo
loginctl show-user bobo -p Linger
install -d -m 700 "$HOME/.config/systemd/user"
cp -n feishumeeting_tool/feishu-meeting.service "$HOME/.config/systemd/user/"
diff -u feishumeeting_tool/feishu-meeting.service "$HOME/.config/systemd/user/feishu-meeting.service"
```

若已有文件且内容不一致，请先比对后手动合并。服务以 `booking run` 前台运行。失败后间隔 60 秒重启，连续失败时先查日志。参见 [Ubuntu systemd.service 手册](https://manpages.ubuntu.com/manpages/noble/man5/systemd.service.5.html)。

### 5.2 在 systemd 环境验证授权

下面的临时任务只检查用户身份，禁用消息发送。这样可在停旧服务前发现 CLI 路径、凭证存储和运行用户不一致的问题。[Ubuntu systemd-run 手册](https://manpages.ubuntu.com/manpages/noble/man1/systemd-run.1.html)

```bash
systemd-analyze --user verify "$HOME/.config/systemd/user/feishu-meeting.service"
systemctl --user daemon-reload
systemd-run --user --wait --pipe --collect --working-directory="$PWD" \
  "$PWD/.venv/bin/python" "$PWD/feishumeeting_tool/main.py" auth-keepalive --force --no-notify
```

**切换前检查**　单元校验无错误、临时任务返回成功、A 日历账号正确、B 关联组织搜索通过。若任一项不符合预期，保留旧服务运行，按第 9 节排查。

### 5.3 切换旧服务

等待旧机器人未完成的预约对话结束。先停止旧服务，确认输出为 `inactive`。如仍为 `active`，不要启动新服务。

```bash
sudo systemctl stop feishu-booking-meeting.service
systemctl show feishu-booking-meeting.service -p ActiveState
```

仅启动新服务，验收通过后再切换开机自启。

```bash
systemctl --user start feishu-meeting.service
systemctl --user status feishu-meeting.service --no-pager
journalctl --user -u feishu-meeting.service -n 50 --no-pager
```

日志应显示用户接口验证通过，随后启动 B 企业预约机器人。服务进程处于 `active` 只能说明进程在运行，还要验证机器人能接收和回复消息。

### 5.4 验收与开机自启

先用 B 企业测试账号向机器人发送「预约会议」，收到输入提示后回复「取消」。此步骤验证消息收发，不应创建日程。

确认可以创建测试日程后，再发送以下两条消息。请将日期替换为未来时间。第二条会创建真实日程并邀请发送人。

```text
预约会议
部署验收会 | 2027-01-03 14:00 | 2027-01-03 14:30
```

| 验收项 | 通过标准 |
| --- | --- |
| 固定格式 | 机器人回复会议主题、开始及结束时间、参与人和日程链接。A 主日历只有一条对应日程 |
| 跨企业邀请 | B 预约人收到邀请，能打开正确的日程和原生视频会议 |
| 入会设置 | 按实际配置验证 B 预约人能否在 A 创建者未入会时发起会议 |
| 自然语言（使用 Dify 时） | 另发「预约会议」「明天下午两点讨论生产巡检」「一个小时」，核对日期与时长。信息齐全会再创建一条日程 |
| 保活 | 运行 30 分钟后，日志出现下一轮检查结果。测试提醒能够送达指定人员 |

验收通过后切换开机自启。若失败，直接转第 10 节。无需删除旧服务文件或清除旧凭证。

```bash
sudo systemctl disable feishu-booking-meeting.service
systemctl --user enable feishu-meeting.service
systemctl --user is-enabled feishu-meeting.service
systemctl --user is-active feishu-meeting.service
```

在下次计划重启后，核对新服务为 `active`、旧服务为 `inactive`。验收时创建的测试日程可由 A 用户在日历中清理。

## 6. 身份解析与重复预约处理

| 步骤 | 实现 |
| --- | --- |
| 接收消息 | B 机器人只处理用户文本。按聊天和发送者隔离对话，按顺序处理消息 |
| 识别预约人 | B 应用按发送者 open_id 查询姓名、企业邮箱、邮箱、手机号 |
| 匹配关联组织 | A 用户按企业邮箱、邮箱、手机号、姓名依次搜索，筛选跨组织成员及配置的 B 租户。仅按姓名时要求唯一精确匹配 |
| 创建日程 | 使用 A 用户的主日历和原生视频会议。根据 B 应用标识及消息 ID 生成日程创建幂等键 |
| 邀请参与人 | 使用 A 应用通讯录解析出的 external open_id。B 机器人收到的 open_id 仅用于 B 侧查询 |

最近 4096 条消息 ID、预约草稿、待重试邀请保存在进程内存中。服务重启后这些状态会丢失。相同内容重新发送会产生新消息 ID，可能再次创建日程。

- 结束时间不晚于开始时间时，保留主题和开始时间，重新询问结束时间。
- 创建已成功、邀请未确认时，在原会话发送「重试邀请」，只重试添加参与人。
- 创建结果不明确或服务已重启时，先检查 A 主日历和参与人列表。不要直接重复预约。
- 「取消」只退出对话，已经创建的日程仍在日历中。当前没有通过聊天删除日程的功能。

## 7. 会后妙记与归档

### 7.1 会议事件和逐字稿

A 应用按需开通 `vc:meeting.all_meeting:readonly` 并订阅 `vc.meeting.all_meeting_ended_v1`。以下命令最多监听 180 秒，收齐一条事件后退出。事件保存到 `data/feishu/events/`。

```bash
.venv/bin/python feishumeeting_tool/main.py listen --seconds 180 --limit 1
```

导出需要 A 应用具备 `minutes:minutes.transcript:export` 和该份妙记的实际导出权限。若只有阅读权限，检查妙记协作者角色及「谁可以下载视频、导出妙记」。当前导出代码使用应用身份，不会自动给机器人增加协作者权限。

```bash
read -r -p "妙记链接或 24 位 minute_token " source
.venv/bin/python feishumeeting_tool/main.py transcript "$source"
```

记录命令打印的 TXT 路径。程序优先复用已有非空逐字稿，文件首行包含妙记原始链接。旧版 TXT 有可能使用其他文件名。

### 7.2 生成 Markdown 与 PDF

`summarize` 需要本机 `http://127.0.0.1:11434/api/chat` 的 Ollama 服务及已安装的模型。预约用的 Dify 与纪要生成用的 Ollama 可独立运行。服务器仅承担预约时，可在 Mac 上完成纪要生成和上传。

```bash
read -r -p "逐字稿 TXT 路径 " txt
.venv/bin/python feishumeeting_tool/main.py summarize "$txt"
read -r -p "生成的会议纪要 Markdown 路径 " md
.venv/bin/python feishumeeting_tool/main.py pdf "$md"
```

Markdown 默认输出在 `data/feishu/meeting_minutes/`。程序从 `data/feishu/妙记清单.md` 匹配原名、时间和所有者。仅部署代码时清单为空，新导出的纪要可能缺少这部分元信息。上传前检查「项目分类」「多维表格主题」和妙记链接。独立 `pdf` 命令用于本地预览，上传命令会自行生成附件。

### 7.3 新增多维表格记录

以下操作会实际写入飞书。先核对两个目标子表及权限。单份上传使用上一步的 `md` 变量。

```bash
.venv/bin/python feishumeeting_tool/main.py upload "$md"
```

历史批次目录 `data/feishu/meeting_minutes_batch/` 需要另外迁入。下面三个命令根据需要选择一个。

```bash
# 仅阿城
.venv/bin/python feishumeeting_tool/main.py 上传多维表格 --project 阿城 data/feishu/meeting_minutes_batch/*.md
# 仅生产
.venv/bin/python feishumeeting_tool/main.py 上传多维表格 --project 生产 data/feishu/meeting_minutes_batch/*.md
# 分别录入两个项目
.venv/bin/python feishumeeting_tool/main.py 上传多维表格 data/feishu/meeting_minutes_batch/*.md
```

目标子表必须有「会议主题」文本列、「会议原始链接」文本或超链接列、「会议纪要（视频/文档）」附件列。主题优先使用「多维表格主题」，缺失时回退到妙记原名。「其他会议」只保留在本地。按目标表中原始链接的 `minute_token` 查重，已有记录一律跳过，不改标题、不补附件。

| 飞书必需列 | 列类型 | 新建记录时的数据来源 |
| --- | --- | --- |
| 会议主题 | 文本 | 优先使用 Markdown 的「多维表格主题」，缺失或为空时沿用妙记原名。上传前可编辑短标题。 |
| 会议原始链接 | 文本或超链接 | Markdown「相关链接」中的「打开飞书妙记」。此列用于后续查重。 |
| 会议纪要（视频/文档） | 附件 | 从 Markdown 临时生成 PDF，文件名沿用妙记原名。Markdown 保留在本地。 |

表中有匹配的列且源数据可用时，还会填写「日期」「会议场地」「参会人员」「会议摘要」「待办事项」或「待办任务」。参会人员取自逐字稿中可识别的发言人。待办保留事项、负责方和完成时间，空白字段省略。

### 查重与请求编号

1. [上传组件](upload_bitable.py) 从妙记链接提取 `minute_token`，每页读取目标子表最多 200 条「会议原始链接」。匹配到第一条即跳过。若原始链接被清空或改错，程序可能无法识别已有记录。
2. 未匹配时，程序生成并上传 PDF，在新建记录前再次查重。本机通过 SQLite 锁串行执行查重与写入，上传状态以飞书目标表为准。
3. 每次新建时，将 `base_token|table_id|minute_token|上传时间` 按 UTF-8 编码并计算 SHA-256。上传时间取发送新建请求前的 Unix 纳秒时间戳。取摘要前 16 字节，设置 UUID v4 的版本和变体位，得到本次请求的 `client_token`。删除后重新录入时，妙记标识保持不变，请求编号随上传时间变化。
4. 新建请求超时、提示重复提交或未返回记录 ID 时，程序按妙记标识最多回查三次。仍查不到就报告失败，本次不再发送新建请求。

## 8. 常用命令

`booking` 与「预约会议」等效。以下命令按运行环境区分。

| 用途 | 命令 |
| --- | --- |
| 核对 A 日历账号 | `.venv/bin/python feishumeeting_tool/main.py booking whoami` |
| 只读检查预约授权 | `.venv/bin/python feishumeeting_tool/main.py booking status` |
| 查看关联组织候选人 | `.venv/bin/python feishumeeting_tool/main.py booking search "姓名"` |
| 前台运行，仅在其他监听已停止时使用 | `.venv/bin/python feishumeeting_tool/main.py booking run` |
| 单次验证授权，禁用提醒 | `.venv/bin/python feishumeeting_tool/main.py auth-keepalive --force --no-notify` |
| 实时查看新服务日志 | `journalctl --user -u feishu-meeting.service -f` |
| 重启新服务 | `systemctl --user restart feishu-meeting.service` |
| 临时停止新服务 | `systemctl --user stop feishu-meeting.service` |
| 查看旧系统服务 | `systemctl status feishu-booking-meeting.service --no-pager` |

## 9. 常见问题

| 现象 | 排查顺序 |
| --- | --- |
| 终端正常，systemd 无法读取授权 | 确认运行用户是 `bobo`、`LARK_CLI=.tools/lark-cli`、组件配置目录一致，再运行第 5.2 节预检。不要用 root 重新授权 |
| 需要频繁登录 | 检查 `offline_access`、应用刷新设置、服务器时间、保活日志及刷新期限。终端出现 `needs_refresh` 时先运行强制只读检查 |
| 授权过期，服务停止重启 | 重新运行 `booking auth` 和 `booking status`。确认用户无误后执行下方恢复命令 |
| 预约机器人无回复或对话断续 | 检查 B 机器人凭证、事件订阅、应用可用范围及旧服务、PyCharm 是否仍在监听 |
| 固定格式成功，自然语言失败 | 检查 Ubuntu 上的 Dify 地址、工作流密钥和输入输出字段。若 Dify 运行在容器里，核对宿主机端口 |
| 提醒未收到 | 核对 A 机器人发送权限、接收人所属应用、可用范围及服务日志，使用「测试授权提醒」验证 |
| 新服务反复退出 | 先看最近 100 行日志、CLI 路径、A 用户授权和配置文件读权限。修复后再解除重启限制 |

```bash
systemctl --user reset-failed feishu-meeting.service
systemctl --user restart feishu-meeting.service
journalctl --user -u feishu-meeting.service -n 100 --no-pager
```

## 10. 回滚与日常更新

**回滚到旧预约服务**　先停止新监听并取消新服务自启。确认没有前台或 PyCharm 实例后，再恢复旧系统服务。

```bash
systemctl --user disable --now feishu-meeting.service
systemctl --user show feishu-meeting.service -p ActiveState
```

新服务显示 `inactive` 或已停止的 `failed` 后，若旧服务原本是 `enabled`，执行以下命令。若原本没有启用开机自启，将第一行改为 `sudo systemctl start feishu-booking-meeting.service`。

```bash
sudo systemctl enable --now feishu-booking-meeting.service
sudo systemctl status feishu-booking-meeting.service --no-pager
```

旧服务需要自己的有效用户授权。回滚不会撤销新服务已创建的日程、已发送的邀请或已上传的表格记录。

**日常更新**　在新项目 `Code` 目录先运行 `git -C feishumeeting_tool status -sb` 核对分支和本地改动，记录当前提交号。待预约对话结束并确认维护窗口后，停止新服务，执行 `git -C feishumeeting_tool pull --ff-only origin integrated-meetings`。用 `.venv/bin/python -m pip install -r feishumeeting_tool/requirements.txt` 更新依赖并运行离线测试与第 5.2 节预检。若服务文件有改动，核对并更新已安装的单元再运行 `systemctl --user daemon-reload`。预检通过后启动新服务。仅更新代码无需重新迁移配置或执行 `setup`。

## 11. 组件开发索引

| 文件 | 职责 |
| --- | --- |
| [main.py](main.py) | 命令路由，加载组件环境变量 |
| [feishu.py](feishu.py) | CLI 封装、妙记标识解析和本地逐字稿查重 |
| [auth_manager.py](auth_manager.py) | 用户身份验证、保活、提醒去重与重试 |
| [booking/__init__.py](booking/__init__.py) | 预约命令、B 企业长连接和保活线程 |
| [booking/dialogue.py](booking/dialogue.py) | 多轮对话、Dify 调用、时间检查和补发邀请 |
| [booking/enterprise.py](booking/enterprise.py) | B 通讯录和消息、A 关联组织搜索、日程和邀请 |
| [meeting_events.py](meeting_events.py) | 企业会议结束事件联调 |
| [meeting_summary.py](meeting_summary.py) · [提示词](meeting_summary_prompts.md) | 分段整理、合并、段落改写、待办、项目分类及短标题 |
| [meeting_pdf.py](meeting_pdf.py) · [upload_bitable.py](upload_bitable.py) | 纪要排版、查重及上传 |
| [prepare_ubuntu.sh](prepare_ubuntu.sh) · [import_booking_env.py](import_booking_env.py) · [feishu-meeting.service](feishu-meeting.service) | 预检、依赖安装、旧配置迁移和用户级服务模板 |
| [test_booking.py](test_booking.py) · [test_auth_manager.py](test_auth_manager.py) · [test_upload_bitable.py](test_upload_bitable.py) · [test_import_booking_env.py](test_import_booking_env.py) | 离线回归测试，不发送真实消息或邀请 |

`data/feishu/.auth-health.sqlite3` 保存保活状态和提醒记录，OAuth 凭证由 CLI 管理。逐字稿、Markdown、事件及本地索引位于 `data/feishu/`。迁移和备份时分别处理业务资料与凭证，避免将敏感内容随源码分发。
