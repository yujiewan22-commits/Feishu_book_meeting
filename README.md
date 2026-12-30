# 飞书跨企业会议预约与妙记归档组件

本组件把原预约项目的 B 企业机器人接入当前项目，由 A 企业固定用户创建日程。预约、妙记管理和多维表格上传共用 A 企业的飞书 CLI 配置。

```text
B 企业用户 → B 机器人 → 固定格式解析或 Dify 多轮对话
         → B 通讯录查预约人 → A 关联组织搜索 → A 主日历创建日程和原生视频会议
         → 邀请预约人 → 机器人回复日程链接

搜索本人拥有的会议妙记 → 授予应用可管理权限 → 导出 TXT → DeepSeek 整理纪要并分类
         → 保存 Markdown、PDF → 两个项目的纪要按分类上传 PDF 和妙记链接
```

**部署范围**　Ubuntu 的 `booking run` 常驻运行预约机器人和授权保活。同机独立运行[归档服务](#ubuntu-自动归档服务)，每 10 分钟搜索一次新妙记。原有 `listen` 仍只验证企业会议结束事件。

**维护现有服务器**　直接查看[服务器目录结构](#服务器目录结构)、[日常更新代码](#日常更新代码)和[更新后验收](#更新后验收)。首次从旧版迁移时，按第 1～5 节执行。

[安装](#1-安装) · [首次授权](#2-a-企业首次用户授权) · [关联组织搜索](#3-先测试关联组织搜索) · [机器人](#4-b-企业机器人配置) · [上线验收](#5-启动完整预约流程) · [会后归档](#7-会后妙记与归档) · [常用命令](#8-常用命令) · [排错](#9-常见问题) · [回滚](#10-回滚与日常更新) · [源码索引](#11-组件开发索引)

## 首次部署记录

2026 年 12 月 30 日，Ubuntu 从 [`integrated-meetings` 分支](https://github.com/yujiewan22-commits/Feishu_book_meeting/tree/integrated-meetings)部署了 [`4a1fe00`](https://github.com/yujiewan22-commits/Feishu_book_meeting/commit/4a1fe00f64406f436e683493677cf5dedf4c0ba1)。以下记录反映当次切换的结果。查询当前版本请执行第 10 节的验收命令。

| 顺序 | 实际操作与结果 |
| --- | --- |
| 1. 确认目标 | 从 Mac 复用 SSH 连接，核对 Ubuntu 主机名、用户和旧服务工作目录。旧版在 `dify_version` 分支的 `1e57edd`，切换前持续运行。 |
| 2. 独立部署 | 在新目录克隆组件，依次执行 `prepare_ubuntu.sh --check` 和 `--prepare`。创建虚拟环境、安装依赖并校验 CLI 安装包，25 项离线测试通过。 |
| 3. 迁移配置 | 从旧项目的 `.env` 读取 A、B 企业凭证和原 Dify 地址、密钥。另将生产管控平台和阿城的子表链接填入新配置。原 Dify 参数接口返回 HTTP 200，未运行预约工作流。 |
| 4. 重新授权 | 在 Ubuntu 执行 `setup`，由 A 企业日历用户完成飞书设备授权。在 systemd 用户环境中通过保活检查，并只读验证两张表的必需字段与记录读取权限。未复制 Mac 登录凭证。 |
| 5. 切换监听 | 管理员停止并禁用旧系统服务。确认旧进程退出后，安装并校验用户级服务单元，重载 systemd，启动 `feishu-meeting.service`，为 `bobo` 开启 Linger，再启用新服务自启。 |
| 6. 核对状态 | 服务器当地时间 11:21:25 启动。检查时新版为 `active/running`、`enabled`，重启次数为 0，有一条已建立的网络连接。旧版为 `inactive/disabled`，`Linger=yes`。 |

当次未实测机器人消息往返、真实预约邀请、提醒送达、写入表格或整机重启恢复。业务验收方法见第 5.4 节。正常运行只需要一份 `booking run`，其中已包含授权保活线程。

## 服务器目录结构

以下路径以 `bobo` 的主目录为起点。业务数据目录中的文件会按功能使用情况创建。

```text
/home/bobo/
├── projects/
│   ├── feishu_booking_meeting_app/        旧项目，停用后保留用于回滚
│   │   └── .env                           原企业与 Dify 配置
│   └── feishu_meeting/
│       └── Code/                          systemd 工作目录，执行 Python 命令的位置
│           ├── .venv/bin/python           Ubuntu 独立解释器
│           ├── .tools/lark-cli            Linux 版飞书 CLI
│           ├── data/feishu/               保活状态、逐字稿、纪要与查重索引
│           │   ├── .auth-health.sqlite3
│           │   ├── .archive.sqlite3       轮询进度和任务去重
│           │   ├── transcripts/
│           │   └── meeting_minutes/
│           └── feishumeeting_tool/        Git 仓库根目录
│               ├── .git/
│               ├── .env                   A 企业、CLI 路径、两个项目表链接
│               ├── .env.deepseek          仅配置在生成纪要的机器上
│               ├── .lark-cli/             服务器专用 CLI 配置与授权目录
│               ├── booking/
│               │   └── .env               B 企业、Dify、入会策略
│               ├── main.py                服务入口
│               ├── requirements.txt
│               ├── prepare_ubuntu.sh
│               ├── import_booking_env.py
│               ├── feishu-archive.service
│               └── feishu-meeting.service 仓库内的服务模板
└── .config/systemd/user/
    ├── feishu-archive.service
    └── feishu-meeting.service             systemd 实际加载的副本
```

两份新 `.env` 的权限为 `600`，`.lark-cli/` 为 `700`。三者都在仓库目录内，已由 Git 忽略。不要用 `git clean -fdx` 清理线上目录，也不要删除整个组件再克隆。更新服务模板后需单独同步已安装的副本。

## 1. 安装

### 1.1 部署约定

| 项目 | 首次上线配置 |
| --- | --- |
| Ubuntu 主机与运行用户 | `bobo-ThinkPad-E14-Gen-6`，用户 `bobo` |
| 旧项目目录 | `/home/bobo/projects/feishu_booking_meeting_app` |
| 旧服务（系统级） | `feishu-booking-meeting.service`，使用 `sudo systemctl` |
| 新项目工作目录 | `/home/bobo/projects/feishu_meeting/Code` |
| 新服务（用户级） | `feishu-meeting.service`，使用 `systemctl --user` |
| 操作系统与工具 | Ubuntu 26.04.1 LTS，x86_64，Python 3.14.4，Git 2.53.0，飞书 CLI 1.0.100 |

下文除注明 Mac 外，均以 Ubuntu 的 `bobo` 用户执行。不要用 `sudo` 运行项目、管理新版用户服务或登录飞书 CLI。若变更部署路径，请同步核对预部署脚本、迁移工具和服务单元中的路径。

### 1.2 准备服务器

日常维护可从 Mac 直接登录。输入 Ubuntu 当前的局域网地址。

```bash
read -r -p "Ubuntu 地址 " server
ssh "bobo@$server"
```

首次部署时使用了后台 SSH 连接。需要复用连接时，在 Mac 终端用下列方式登录。第一条 SSH 命令中的 `-fN` 让连接留在后台，提示符继续显示 Mac 主机名。若已建立连接，直接执行最后一行，避免重复创建同名连接。

```bash
read -r -p "Ubuntu 地址 " server
ssh -M -S ~/.ssh/feishu-deploy.sock -o ControlPersist=60m -fN "bobo@$server"
ssh -S ~/.ssh/feishu-deploy.sock "bobo@$server"
```

在 Ubuntu 上确认主机、用户、旧服务路径与启用状态。记录输出，回滚时按原状态恢复。此处不停止服务。

```bash
hostname
whoami
systemctl show feishu-booking-meeting.service -p WorkingDirectory -p User -p ActiveState -p UnitFileState
python3 --version
dpkg --print-architecture
mkdir -p "$HOME/projects"
```

首次部署时系统依赖已具备。新主机缺少依赖时再执行 `sudo apt-get update` 和 `sudo apt-get install -y python3 python3-venv ca-certificates curl git tzdata`。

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

### 1.5 预约与飞书配置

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
| `FEISHU_PDF_FONT` | 默认使用随附中文字体。DeepSeek 密钥和模型单独配置，见第 7 节 |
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

从 Ubuntu 的 `Code` 目录执行。确认 A 企业自建应用已发布所需权限，并已在组件 `.env` 填好应用凭证。两项凭证留空会进入创建新应用流程。

```bash
cd "$HOME/projects/feishu_meeting/Code"
.venv/bin/python feishumeeting_tool/main.py setup
.venv/bin/python feishumeeting_tool/main.py status
```

**预约与归档共用账号**　首次上线采用设备授权，以下命令使用相同的 13 项权限，在终端等待用户确认。用 A 企业持有日历的固定用户打开飞书授权链接。不要将授权链接、设备码或登录令牌写进文档和日志。

```bash
export LARKSUITE_CLI_CONFIG_DIR="$PWD/feishumeeting_tool/.lark-cli"
scopes="calendar:calendar calendar:calendar:read contact:user:search offline_access"
scopes="$scopes base:app:read base:table:read base:field:read base:record:read base:record:create"
scopes="$scopes docs:document.media:upload drive:file:upload wiki:node:retrieve wiki:node:read"
.tools/lark-cli auth login --scope "$scopes"
.venv/bin/python feishumeeting_tool/main.py booking whoami
.venv/bin/python feishumeeting_tool/main.py booking status
```

**仅使用预约功能**　全新环境可改用 `.venv/bin/python feishumeeting_tool/main.py booking auth`。该命令在当前可读权限上追加日历、关联组织搜索和离线访问权限。若已有账号还承担其他业务，重新授权前先核对现有权限，保留仍需使用的范围。

`status` 检查 CLI 和应用身份。`booking status` 查询当前用户，核对预约权限、B 企业配置及入会设置。Dify 的连通性和 B 企业消息收发需单独验证。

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

### 5.1 核对服务模板

在新项目的 `Code` 目录执行。此处校验[服务模板](feishu-meeting.service)，不启动监听。单元以 `booking run` 前台运行，失败后等待 60 秒重试，600 秒内最多启动 5 次。详见 [Ubuntu systemd.service 手册](https://manpages.ubuntu.com/manpages/noble/man5/systemd.service.5.html)。

```bash
cd "$HOME/projects/feishu_meeting/Code"
systemd-analyze --user verify "$PWD/feishumeeting_tool/feishu-meeting.service"
```

### 5.2 在 systemd 环境验证授权

下面的临时任务只检查用户身份，禁用消息发送。这样可在停旧服务前发现 CLI 路径、凭证存储和运行用户不一致的问题。[Ubuntu systemd-run 手册](https://manpages.ubuntu.com/manpages/noble/man1/systemd-run.1.html)

```bash
cd "$HOME/projects/feishu_meeting/Code"
systemd-run --user --wait --pipe --collect --working-directory="$PWD" \
  "$PWD/.venv/bin/python" "$PWD/feishumeeting_tool/main.py" auth-keepalive --force --no-notify
```

**切换前检查**　单元校验无错误、临时任务返回成功、A 日历账号正确、B 关联组织搜索通过。若任一项不符合预期，保留旧服务运行，按第 9 节排查。

### 5.3 切换旧服务

首次迁移时先确认维护窗口，等待已有预约对话结束。由管理员停止并禁用旧系统服务。已完成切换的服务器跳过本节。

```bash
sudo systemctl stop feishu-booking-meeting.service
sudo systemctl disable feishu-booking-meeting.service
systemctl show feishu-booking-meeting.service -p ActiveState -p UnitFileState -p MainPID
```

确认旧服务为 `inactive`、`disabled` 且 `MainPID=0`，没有其他终端或 PyCharm 实例监听同一机器人。以 `bobo` 安装用户级服务。已有单元文件与仓库模板不一致时，下面的命令会在 `cmp` 处停止，先核对差异。

```bash
(
  set -eu
  cd "$HOME/projects/feishu_meeting/Code"
  test "$(systemctl show feishu-booking-meeting.service -p ActiveState --value)" = inactive
  unit=feishu-meeting.service
  target="$HOME/.config/systemd/user"
  mkdir -p "$target"
  if [ ! -e "$target/$unit" ]; then
    install -m 600 "feishumeeting_tool/$unit" "$target/$unit"
  fi
  cmp "feishumeeting_tool/$unit" "$target/$unit"
  systemd-analyze --user verify "$target/$unit"
  systemctl --user daemon-reload
  systemctl --user start "$unit"
  systemctl --user status "$unit" --no-pager
  journalctl --user -u "$unit" -n 50 --no-pager
)
```

日志应先显示用户接口验证通过，随后启动 B 企业预约机器人。检查失败时先查看日志，必要时按第 10 节回滚。

### 5.4 验收与开机自启

确认启动成功后，允许用户服务在无人登录时运行并启用开机自启。首次上线时 `bobo` 可直接开启 Linger。若系统要求管理员授权，由管理员执行 `sudo loginctl enable-linger bobo`。详见 [Ubuntu loginctl 手册](https://manpages.ubuntu.com/manpages/noble/man1/loginctl.1.html)。

```bash
loginctl enable-linger bobo
loginctl show-user bobo -p Linger
systemctl --user enable feishu-meeting.service
systemctl --user is-enabled feishu-meeting.service
systemctl --user is-active feishu-meeting.service
```

预期依次看到 `Linger=yes`、`enabled`、`active`。在下次计划重启后再次核对新旧服务状态。进程在线只证明服务已启动，还需验证消息收发。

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

验收时创建的测试日程可由 A 用户在日历中清理。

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

### 独立配置 DeepSeek

Ubuntu 上的预约服务继续使用原 Dify 工作流。生成纪要的机器需要另外配置 DeepSeek。在 `Code` 目录执行以下命令。已有配置时直接编辑文件。

```bash
if [ ! -e feishumeeting_tool/.env.deepseek ]; then
  install -m 600 feishumeeting_tool/.env.deepseek.example feishumeeting_tool/.env.deepseek
fi
nano feishumeeting_tool/.env.deepseek
```

在 [配置模板](.env.deepseek.example) 的本地副本填写 `DEEPSEEK_API_KEY`。默认 `DEEPSEEK_MODEL=deepseek-flash`。单独保管每台机器的密钥，Git 忽略 `.env.deepseek`。只运行 `booking run`、下载逐字稿、渲染 PDF 或上传已有 Markdown 时无需此密钥。

**数据范围**　执行 `summarize` 或自动生成新纪要会把会议标题、转写片段及各阶段的整理结果发给 [DeepSeek 官方接口](https://api-docs.deepseek.com/zh-cn/)，按账号 API 用量计费。模型按 [JSON Output](https://api-docs.deepseek.com/zh-cn/guides/json_mode/) 返回，依次提取、合并、改写、补全待办并分类。程序仅检查返回结构，不替换模型给出的业务内容。失败时不会切换到其他模型服务。

### Ubuntu 自动归档服务

预约与归档共用本机 A 企业 CLI 登录。先核对下节的用户权限和应用权限、两个项目表链接、DeepSeek 配置及 `Linger=yes`。可用 `systemctl --user status feishu-meeting.service` 检查预约保活服务。

**迁移已有进度**　确认原机器没有正在处理的任务，停止原轮询。通过 SSH 安全传送 `data/feishu/.archive.sqlite3` 的 SQLite 备份到新机相同相对路径，权限设为 600。仅在目标库不存在、两端应用与用户一致、筛选及上传参数一致时直接接续。该库只记录任务和进度，历史 TXT、Markdown、PDF 仍留在原机。不要同时运行两台机器的归档任务。首次全新部署没有进度库时从启动时刻开始。

在 Ubuntu 以部署用户执行，首次安装前确认目标单元文件不存在。启动后会实际授予权限、调用模型并向对应项目表写入记录。

```bash
(
  set -eu
  cd "$HOME/projects/feishu_meeting/Code"
  unit=feishu-archive.service
  dest="$HOME/.config/systemd/user/$unit"
  test ! -e "$dest"
  systemd-analyze --user verify "$PWD/feishumeeting_tool/$unit"
  install -Dm600 "feishumeeting_tool/$unit" "$dest"
  systemctl --user daemon-reload
  systemctl --user enable --now "$unit"
  systemctl --user status "$unit" --no-pager
)
journalctl --user -u feishu-archive.service -n 30 --no-pager
```

核对日志中的搜索起点和「本轮搜索完成」。已有任务应显示「重复妙记，已跳过」。若需暂停归档，执行 `systemctl --user disable --now feishu-archive.service`，预约服务可继续运行。恢复时执行 `systemctl --user enable --now feishu-archive.service`。切回 Mac 前先同步最新进度，保留两边的原始备份。

### Mac 测试妙记自动归档

Ubuntu 接管后请勿在 Mac 同时启动正式归档。

**默认轮询范围**　程序启动后立即通过[飞书 CLI 妙记搜索](https://github.com/larksuite/cli/blob/main/skills/lark-meeting/references/lark-minutes-search.md)查询一次，随后每 10 分钟查询一次。只处理登录用户拥有、来源为会议的妙记。默认不限标题、不限运行时长。仅参会且不拥有的妙记、上传的音视频和其他录音均跳过。无需订阅事件。

1. 在 Mac 用 A 企业日历用户登录。核对用户权限 `minutes:minutes.search:read`、`minutes:minutes.basic:read`、`docs:permission.member:retrieve` 和 `docs:permission.member:create`，并保留项目表权限。升级已有协作者还需 `docs:permission.member:update` 或等效权限。首次部署预约服务时申请的 13 项权限不包含上述妙记及协作者权限。
2. 当前用户需要有权管理目标妙记的协作者。A 应用需具备应用身份的 `minutes:minutes.transcript:export`。确认已配置独立的 DeepSeek 密钥。
3. 在 Mac 的 `Code` 目录执行以下命令。**会给应用授予匹配妙记的可管理权限，将逐字稿发往 DeepSeek，并向命中分类的正式项目表写入 PDF 和原始链接。** 其他会议只保留本地文件。去掉 `--upload` 仍会处理权限并调用模型。

```bash
.venv/bin/python -u feishumeeting_tool/main.py archive --all-meetings --grant-manager --upload
```

**历史补漏**　全新范围从第一次启动时间开始，可在首次命令末尾附加 `--since 2026-12-30T15:16:46+08:00` 指定包含时区的起点。已有范围沿用原进度。程序在 SQLite 保存首次起点。整轮分页查询成功且所有发现的任务已持久化后才推进扫描进度。下一轮最早回看上次成功扫描前 24 小时，同时保留首次起点下限。中断数天后重启，会从保存的进度继续查找停机期间生成的妙记，并复用队列查重。尚未入队、且在 24 小时重叠窗口过后才被飞书索引的妙记可能需要手动补录。

**本机运行记录**　首次全量轮询的起点为 2026-12-30 15:16:46（北京时间），当次补录 1 份，随后重启复查命中去重。测试期间使用 Mac 登录会话内的 launchd 任务，退出登录后需重新启动。保持项目磁盘已挂载，不要同时开启第二个归档进程。以下命令在本机 `Code` 目录执行，运行描述文件与日志均保存在 Git 仓库外。

```bash
# 查看状态和日志
launchctl print "gui/$(id -u)/local.feishumeeting.minutes-archive"
tail -n 30 data/feishu/archive.log
```

```bash
# 需要维护时先等待本轮归档完成，再停止
launchctl bootout "gui/$(id -u)/local.feishumeeting.minutes-archive"
```

```bash
# 重新登录或维护完成后，确认任务未运行再启动
launchctl bootstrap "gui/$(id -u)" "$PWD/data/feishu/local.feishumeeting.minutes-archive.plist"
```

单次限定测试可用 `--match "测试会议" --seconds 1800` 代替 `--all-meetings`。该命令在第 0、10、20、30 分钟查询，之后等待已入队任务结束。保留 `--poll` 兼容旧命令。生成结果位于 `data/feishu/transcripts/` 和 `data/feishu/meeting_minutes/`。

**可选事件模式**　仅显式传入 `--events` 才会使用 [飞书 CLI 的妙记生成事件](https://github.com/larksuite/cli/blob/main/skills/lark-event/references/lark-event-minutes.md) `minutes.minute.generated_v1`。本机 CLI 列出了这个用户身份事件和控制台前置条件，但当前应用后台尚未确认有对应选项。长连接就绪只说明客户端已连接。收到带 `minute_token` 的真实推送后才能确认该应用能接收事件。事件模式根据推送的会议来源和标题筛选，与仅搜索本人所有的轮询范围不同。

程序用当前应用的 `appid` 回查协作者，缺失时[新增](https://open.feishu.cn/document/server-docs/docs/permission/permission-member/create.md)，权限较低时[升级](https://open.feishu.cn/document/server-docs/docs/permission/permission-member/update.md)，确认 `full_access` 后才以应用身份[导出转写](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/minutes-v1/minute-transcript/get.md)。生成事件和转写可下载可能存在时间差，飞书错误码 `2091003` 表示尚未就绪。暂时失败时依次等待 5、15、30、60、120、240 秒重试。监听窗口结束后等待已接收任务完成。

任务记录保存在 `data/feishu/.archive.sqlite3`，按应用、用户、筛选条件和上传模式隔离，以妙记标识去重。下次用相同参数启动会重试失败或未完成的任务。已完成的本地任务不会因为改加 `--upload` 自动补传，补传单份纪要见第 7.3 节。请勿在 Mac 和 Ubuntu 同时启动同一 A 应用的长连接测试。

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

`summarize` 使用第 7 节的 DeepSeek 专用密钥。手动生成和自动归档共用相同的模型与提示词。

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

### 回滚到旧预约服务

先停止新监听并取消新服务自启。确认没有前台或 PyCharm 实例后，再恢复旧系统服务。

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

### 日常更新代码

**第一步，在 Mac 提交并推送。** 在 PyCharm 的 `Code` 目录打开终端。下例只提交开发文档，发布代码时将 `README.md` 换成实际改动的文件，核对暂存内容后再提交。

```bash
cd feishumeeting_tool
git status -sb
git branch --show-current
git add -- README.md
git diff --cached --stat
git diff --cached --check
git commit -m "更新 Ubuntu 部署与维护文档"
git push origin integrated-meetings
git log -1 --oneline
```

**第二步，在 Ubuntu 拉取。** 用 `bobo` 登录，在 `Code` 工作目录执行。先记录更新前的版本，确认当前分支与本地改动。以下命令在分支不对、工作区有改动或无法快进时停止。遇到异常先排查，不要强制覆盖。

```bash
(
  set -eu
  cd "$HOME/projects/feishu_meeting/Code"
  git -C feishumeeting_tool status -sb
  test "$(git -C feishumeeting_tool branch --show-current)" = integrated-meetings
  test -z "$(git -C feishumeeting_tool status --porcelain)"
  before=$(git -C feishumeeting_tool rev-parse HEAD)
  echo "更新前 $before"
  git -C feishumeeting_tool pull --ff-only origin integrated-meetings
  git -C feishumeeting_tool log -1 --oneline
  git -C feishumeeting_tool diff --name-status "$before" HEAD
)
```

确认服务器提交号与 Mac 一致。**只更新文档时到此结束，无需重启。** 修改运行代码或依赖时，先等现有预约对话结束，安排维护窗口。普通更新保留两份 `.env`、CLI 授权和业务数据，不需重新执行 `--prepare`、`setup` 或用户授权。

**第三步，更新依赖并检查。** 从本节开始均在 Ubuntu 执行。检查失败时不要重启，先核对报错和当前服务状态。

```bash
(
  set -eu
  cd "$HOME/projects/feishu_meeting/Code"
  .venv/bin/python -m pip install -r feishumeeting_tool/requirements.txt
  .venv/bin/python -m pip check
  .venv/bin/python -m unittest discover -s feishumeeting_tool
  .venv/bin/python feishumeeting_tool/main.py booking status
  .venv/bin/python feishumeeting_tool/main.py auth-keepalive --force --no-notify
)
```

**仅当服务模板变更时**，先用 `diff` 比对本机副本，确认无需保留本机专用改动后再安装。若存在本机定制，应手动合并后校验。普通 Python 代码更新跳过这个步骤。

```bash
cd "$HOME/projects/feishu_meeting/Code"
diff -u "$HOME/.config/systemd/user/feishu-meeting.service" feishumeeting_tool/feishu-meeting.service
```

```bash
(
  set -eu
  cd "$HOME/projects/feishu_meeting/Code"
  systemd-analyze --user verify "$PWD/feishumeeting_tool/feishu-meeting.service"
  install -m 600 feishumeeting_tool/feishu-meeting.service "$HOME/.config/systemd/user/feishu-meeting.service"
  systemctl --user daemon-reload
)
```

**第四步，重启新版。** 确认上述检查通过、旧系统服务仍然停止后执行。重启会清空未完成的内存会话。

```bash
test "$(systemctl show feishu-booking-meeting.service -p ActiveState --value)" = inactive && \
  systemctl --user restart feishu-meeting.service
```

归档代码更新后，等待当前任务完成，再执行 `systemctl --user restart feishu-archive.service`。若仅更新归档，无需重启预约服务。若归档模板也变更，先按上文比对、校验和安装模板的步骤将单元名替换为 `feishu-archive.service`。

### 更新后验收

```bash
cd "$HOME/projects/feishu_meeting/Code"
git -C feishumeeting_tool log -1 --oneline
systemctl --user show feishu-meeting.service feishu-archive.service -p ActiveState -p SubState -p UnitFileState -p NRestarts
systemctl show feishu-booking-meeting.service -p ActiveState -p UnitFileState
loginctl show-user bobo -p Linger
journalctl --user -u feishu-meeting.service -n 50 --no-pager
journalctl --user -u feishu-archive.service -n 30 --no-pager
```

核对新服务为 `active/running`、`enabled`，重启次数没有持续增长，旧服务为 `inactive/disabled`，并且 `Linger=yes`。检查最新启动日志，再按第 5.4 节用「预约会议」和「取消」验证消息往返。若更新导致预约不可用，保留更新前后的提交号和错误日志，再按[回滚到旧预约服务](#回滚到旧预约服务)恢复。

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
| [auto_archive.py](auto_archive.py) · [test_auto_archive.py](test_auto_archive.py) | 妙记定时搜索、生成事件、应用管理权限、导出与归档队列和离线测试 |
| [meeting_summary.py](meeting_summary.py) · [DeepSeek 测试](test_deepseek.py) · [提示词](meeting_summary_prompts.md) | 分段整理、合并、段落改写、待办、项目分类及短标题 |
| [meeting_pdf.py](meeting_pdf.py) · [upload_bitable.py](upload_bitable.py) | 纪要排版、查重及上传 |
| [prepare_ubuntu.sh](prepare_ubuntu.sh) · [import_booking_env.py](import_booking_env.py) · [feishu-meeting.service](feishu-meeting.service) | 预检、依赖安装、旧配置迁移和用户级服务模板 |
| [test_booking.py](test_booking.py) · [test_auth_manager.py](test_auth_manager.py) · [test_upload_bitable.py](test_upload_bitable.py) · [test_import_booking_env.py](test_import_booking_env.py) | 离线回归测试，不发送真实消息或邀请 |

`data/feishu/.auth-health.sqlite3` 保存保活状态和提醒记录，OAuth 凭证由 CLI 管理。逐字稿、Markdown、事件及本地索引位于 `data/feishu/`。迁移和备份时分别处理业务资料与凭证，避免将敏感内容随源码分发。
