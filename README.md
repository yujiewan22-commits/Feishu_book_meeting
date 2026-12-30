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

**维护现有服务器**　先看[运行检查](#运行检查)和[归档验收](#归档验收)。发布新版本见[日常更新代码](#日常更新代码)。首次部署按第 1～5 节配置预约，再按第 7 节安装归档服务。

| Ubuntu 用户服务 | 入口 | 主要职责 |
| --- | --- | --- |
| [feishu-meeting.service](feishu-meeting.service) | `main.py booking run` | B 企业消息监听、固定格式或原 Dify 工作流解析、A 企业日程和授权保活 |
| [feishu-archive.service](feishu-archive.service) | `main.py archive --poll --all-meetings --grant-manager --upload` | 搜索 A 企业固定用户拥有的会议妙记、授权应用、导出、生成和按项目上传 |

两个进程独立运行，共用 Ubuntu 上 A 企业的 CLI 授权。Mac 只用于开发，正式轮询已经停用。旧系统服务 `feishu-booking-meeting.service` 保持停用。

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

## 自动归档上线记录

2026 年 12 月 30 日，归档版本 [`4eaa928`](https://github.com/yujiewan22-commits/Feishu_book_meeting/commit/4eaa92809230cf615ed79cae9b45f1c6f9987ab8) 上线。下列时间均为北京时间。

| 环节 | 实际结果 |
| --- | --- |
| 发布 | Mac 经本机代理推送到 `integrated-meetings`。Ubuntu 直连 GitHub 超时，使用 SSH 传送增量 Git bundle 并快进更新。GitHub、Mac 和 Ubuntu 的提交一致。 |
| 配置 | 保留原预约进程、Dify 地址和服务器 CLI 登录。通过 SSH 单独安装 `.env.deepseek`。用户身份和扫描范围与 Mac 一致，无需重新登录。 |
| 预检 | 两端各通过 44 项离线测试。Ubuntu 实测可搜索妙记、查看应用已有的 `full_access`、读取两个项目表的必需字段。在 systemd 环境用模拟发言调用 DeepSeek，成功生成 Markdown 和 PDF。 |
| 交接 | Mac 15:36 完成一轮搜索，确认仅有 1 条已完成任务，停止并卸载登录会话内的归档任务。核对 SQLite 完整性和传输前后的 SHA-256，仅迁移进度库。历史 TXT、Markdown、PDF 留在 Mac。 |
| 运行 | 15:39:56 启动 Ubuntu 归档服务，沿用 15:16:46 起点，首轮跳过 1 份已处理妙记。15:49:57 第二轮完成，新增 0 份。两项用户服务均为 `active/running`、`enabled`，重启计数为 0，`Linger=yes`。 |

此次未向正式表写入测试记录。待下一场属于两个项目之一的新会议完成后，按[归档验收](#归档验收)核对新增权限、逐字稿、分类和实际附件。

## 运行检查

以部署用户登录 Ubuntu，在以下目录执行。这里的命令只读取服务状态、提交和扫描进度，不触发模型或写表。

```bash
cd "$HOME/projects/feishu_meeting/Code"
git -C feishumeeting_tool log -1 --oneline
systemctl --user show feishu-meeting.service feishu-archive.service \
  -p Id -p ActiveState -p SubState -p UnitFileState -p NRestarts
loginctl show-user "$(id -un)" -p Linger
journalctl --user -u feishu-archive.service -n 30 --no-pager
```

归档首次启动后，可只读查询进度库。每行依次显示扫描下限、上次成功扫描的起始时间、任务状态和数量。相同范围内多个状态会分行展示。

```bash
.venv/bin/python -B - <<'PY'
import sqlite3
with sqlite3.connect("file:data/feishu/.archive.sqlite3?mode=ro", uri=True) as db:
    for row in db.execute("""
        SELECT c.scan_from, c.last_success, j.state, count(j.token)
        FROM checkpoints AS c LEFT JOIN jobs AS j ON c.scope = j.scope
        GROUP BY c.scope, j.state ORDER BY c.last_success DESC
    """):
        print(*row)
PY
```

`last_success` 在整轮搜索、分页和入队完成后更新。判断上传是否成功还要查看任务状态和飞书记录。日志可能带有妙记链接和记录 ID，分享排错信息前请脱敏。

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

### 密钥与版本控制

下列路径相对 `feishumeeting_tool/`。实际配置由部署用户保管。更新服务模板后需单独同步已安装的副本。

| 本机文件 | 内容 | Ubuntu 权限 |
| --- | --- | --- |
| `.env` | A 企业应用凭证、CLI 路径和两个项目表链接 | `600` |
| `booking/.env` | B 企业应用凭证、预约参数、Dify 地址和密钥 | `600` |
| `.env.deepseek` | 纪要专用 `DEEPSEEK_API_KEY` 和模型名 | `600` |
| `.lark-cli/` | 飞书 CLI 配置及授权相关数据，由 CLI 管理 | `700` |

Git 只提交三份配置模板，密钥字段留空。发布前在 `Code` 目录核对，第一条命令应列出忽略规则，第二条应无输出。再检查待提交文件列表，避免将真实凭证写进代码或文档。

```bash
git -C feishumeeting_tool check-ignore -v .env booking/.env .env.deepseek .lark-cli/
git -C feishumeeting_tool ls-files -- .env booking/.env .env.deepseek .lark-cli/
git -C feishumeeting_tool diff --cached --name-only
```

本次核对了三个远端分支可达的 6 次提交，未匹配到本机两套飞书 App Secret、Dify API Key 或 DeepSeek API Key。该结论仅覆盖当次核对的版本和密钥。部署时通过 SSH 单独配置密钥，不复制 Mac 的登录凭证。不要用 `git clean -fdx` 清理线上目录，也不要删除整个组件再克隆。

## 1. 安装

### 1.1 部署约定

| 项目 | 首次上线配置 |
| --- | --- |
| Ubuntu 主机与运行用户 | `bobo-ThinkPad-E14-Gen-6`，用户 `bobo` |
| 旧项目目录 | `/home/bobo/projects/feishu_booking_meeting_app` |
| 旧服务（系统级） | `feishu-booking-meeting.service`，使用 `sudo systemctl` |
| 新项目工作目录 | `/home/bobo/projects/feishu_meeting/Code` |
| 用户级服务 | `feishu-meeting.service` 和 `feishu-archive.service`，使用 `systemctl --user` |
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

**预约与归档共用账号**　首次预约部署申请了 13 项权限。以下命令适用于新环境，在原有范围上补充妙记搜索、详情、协作者查询和新增权限。已有登录且功能正常时跳过此步。重新授权前保留账号其他业务所需的权限。用 A 企业持有日历的固定用户打开飞书授权链接。不要将授权链接、设备码或登录令牌写进文档和日志。

```bash
export LARKSUITE_CLI_CONFIG_DIR="$PWD/feishumeeting_tool/.lark-cli"
scopes="calendar:calendar calendar:calendar:read contact:user:search offline_access"
scopes="$scopes base:app:read base:table:read base:field:read base:record:read base:record:create"
scopes="$scopes docs:document.media:upload drive:file:upload wiki:node:retrieve wiki:node:read"
scopes="$scopes minutes:minutes.search:read minutes:minutes.basic:read"
scopes="$scopes docs:permission.member:retrieve docs:permission.member:create"
.tools/lark-cli auth login --scope "$scopes"
.venv/bin/python feishumeeting_tool/main.py booking whoami
.venv/bin/python feishumeeting_tool/main.py booking status
```

**归档权限边界**　A 企业用户还需有权管理目标妙记的协作者、读取项目表并新增记录。应用已有较低权限时，升级需要 `docs:permission.member:update` 或等效权限。按需在上方登录命令前把该权限加入 `scopes`，并确认应用已开通。A 应用另需应用身份的 `minutes:minutes.transcript:export`。本次服务器未单独列出更新协作者权限，实测妙记已有可管理权限，升级较低角色的路径尚未实测。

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

### 归档执行顺序

入口见 [main.py](main.py)，轮询和队列见 [auto_archive.py](auto_archive.py)。正式服务持续运行，启动即查询一次，此后每 10 分钟查询一次。不限标题，按妙记标识识别每次录制，即使复用同一个会议号也能分别归档。

| 阶段 | 执行身份与处理方式 | 结果 |
| --- | --- | --- |
| 发现 | A 企业固定用户使用 `minutes +search --owner-ids me` 分页搜索，再读取详情，核对所有者、来源为会议及创建时间 | 仅参会、非本人拥有、非会议来源的妙记被排除。没有生成妙记的会议无法通过此流程发现 |
| 入队 | 在 SQLite 写入 `pending`，再交给单个后台线程串行执行 | 搜索与生成可同时进行，同一范围内同一 `minute_token` 只入队一次 |
| 授权 | A 用户查协作者，按应用 `appid` 新增或升级，回查确认 `full_access` | 已具备可管理权限时直接跳过授权写入 |
| 导出 | A 应用使用 `--as bot` 导出含发言人和时间的 TXT，已有非空逐字稿优先复用 | `data/feishu/transcripts/`，首行保存妙记链接，不下载音视频 |
| 生成 | 新纪要通过 DeepSeek 整理，已有同名 Markdown 直接复用。核对文内妙记标识后渲染 PDF | `data/feishu/meeting_minutes/<minute_token>.md` 和同名 PDF |
| 分发 | A 用户按 Markdown 的「项目分类」选择项目表并按原始链接查重 | 生产管控平台与阿城项目分别写入对应表。其他会议留在 Ubuntu。已有记录跳过 |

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

预约与归档共用本机 A 企业 CLI 登录。先核对[第 2 节](#2-a-企业首次用户授权)的用户权限和应用权限、两个项目表链接、DeepSeek 配置及 `Linger=yes`。可用 `systemctl --user status feishu-meeting.service` 检查预约保活服务。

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

### 归档验收

优先利用下一场真实项目会议验证，正式环境会修改妙记权限、调用付费接口并写入项目表。用 `journalctl --user -u feishu-archive.service -f` 跟踪处理过程。

1. 在飞书确认固定用户拥有这份妙记，且转写已生成。记录链接中的 `minute_token`，用它核对各阶段产物。
2. 查找「发现新的会议妙记，已加入本地队列」「已核实应用可管理权限」「已取得 TXT」。等待纪要生成。10 分钟是搜索间隔，实际耗时还包括飞书索引、排队、转写就绪和模型调用。
3. 打开服务器上的 Markdown 与 PDF，核对原始链接、会议主题、议题目录、成段正文和核心待办。正文应保留业务日期，去掉发言时间戳。核对分类和「多维表格主题」。
4. 对项目会议，核对「已上传 PDF」和「归档完成」，到对应表确认原始链接唯一、短标题正确、PDF 能打开。对其他会议，预期出现「其他会议未配置目标表，已跳过」，两个项目表均无新增。
5. 按[运行检查](#运行检查)查看进度。下轮可能显示新增 0 份，进程内已见过的妙记会提前过滤。重启后再次搜索到已入库妙记时才可能打印「重复妙记，已跳过」。

### 进度与故障恢复

`data/feishu/.archive.sqlite3` 中的 `checkpoints` 保存扫描下限和上次成功搜索时间，`jobs` 以范围和妙记标识作为联合主键。范围区分应用、用户、标题条件、上传开关和轮询模式。本机通过 `.archive.lock` 防止重复启动，跨机器没有共用锁。

| 任务状态 | 含义 | 恢复操作 |
| --- | --- | --- |
| `pending` | 已入队、正在执行，或上次中断 | 先看日志。中断后按原参数启动会继续处理 |
| `failed` | 重试耗尽，或遇到应先修复的权限、配置错误 | 修复后等其他任务完成，执行 `systemctl --user restart feishu-archive.service`。同一范围的失败任务会重新入队 |
| `done` | 已完成当前模式的处理，包括其他会议留存和已有记录跳过 | 要补录被删除的表格记录时，按第 7.3 节单独上传 Markdown |
| `skipped` | 执行时复核发现已不在选定范围内 | 核对所有者、来源和标题条件 |

普通暂时性处理错误会按 5、15、30、60、120、240 秒间隔重试，最多执行 7 次。DeepSeek 配置错误及部分飞书权限错误会直接记为失败。下一轮搜索不会自动重跑同一条失败任务。归档进程异常退出时，systemd 等待 120 秒再启动。进程正常运行但单条任务失败时，需根据日志处理。授权保活提醒只覆盖授权健康状况。

**历史补漏**　全新范围从第一次启动时间开始，可在首次命令末尾附加 `--since 2026-12-30T15:16:46+08:00` 指定含时区的过去时间。已有范围沿用数据库进度，再传 `--since` 不会改写起点。每轮成功后扫描下限取原下限与本轮开始前 24 小时两者中的较晚时间。断电后从保留的下限继续扫描。超过重叠窗口才被飞书索引的妙记可能漏检，可按第 7.1～7.3 节补录。不要删除进度库来触发重跑。

### Mac 测试妙记自动归档

Ubuntu 正式运行时保持 Mac 轮询关闭。下列命令只用于独立测试环境或完成停机交接后的接管。

默认使用[飞书 CLI 妙记搜索](https://github.com/larksuite/cli/blob/main/skills/lark-meeting/references/lark-minutes-search.md)，无需订阅事件。

1. 在 Mac 用 A 企业日历用户登录。核对用户权限 `minutes:minutes.search:read`、`minutes:minutes.basic:read`、`docs:permission.member:retrieve` 和 `docs:permission.member:create`，并保留项目表权限。升级已有协作者还需 `docs:permission.member:update` 或等效权限。首次部署预约服务时申请的 13 项权限不包含上述妙记及协作者权限。
2. 当前用户需要有权管理目标妙记的协作者。A 应用需具备应用身份的 `minutes:minutes.transcript:export`。确认已配置独立的 DeepSeek 密钥。
3. 在 Mac 的 `Code` 目录执行以下命令。**会给应用授予匹配妙记的可管理权限，将逐字稿发往 DeepSeek，并向命中分类的正式项目表写入 PDF 和原始链接。** 其他会议只保留本地文件。去掉 `--upload` 仍会处理权限并调用模型。

```bash
.venv/bin/python -u feishumeeting_tool/main.py archive --all-meetings --grant-manager --upload
```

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
# 仅在 Ubuntu 已停止归档且最新进度已迁回 Mac 后执行
launchctl bootstrap "gui/$(id -u)" "$PWD/data/feishu/local.feishumeeting.minutes-archive.plist"
```

单次限定测试可用 `--match "测试会议" --seconds 1800` 代替 `--all-meetings`。该命令在第 0、10、20、30 分钟查询，之后等待已入队任务结束。保留 `--poll` 兼容旧命令。生成结果位于 `data/feishu/transcripts/` 和 `data/feishu/meeting_minutes/`。

**可选事件模式**　仅显式传入 `--events` 才会使用 [飞书 CLI 的妙记生成事件](https://github.com/larksuite/cli/blob/main/skills/lark-event/references/lark-event-minutes.md) `minutes.minute.generated_v1`。本机 CLI 列出了这个用户身份事件和控制台前置条件，但当前应用后台尚未确认有对应选项。长连接就绪只说明客户端已连接。收到带 `minute_token` 的真实推送后才能确认该应用能接收事件。事件模式根据推送的会议来源和标题筛选，与仅搜索本人所有的轮询范围不同。

程序用当前应用的 `appid` 回查协作者，缺失时[新增](https://open.feishu.cn/document/server-docs/docs/permission/permission-member/create.md)，权限较低时[升级](https://open.feishu.cn/document/server-docs/docs/permission/permission-member/update.md)，确认 `full_access` 后才以应用身份[导出转写](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/minutes-v1/minute-transcript/get.md)。生成事件和转写可下载可能存在时间差，飞书错误码 `2091003` 表示尚未就绪。暂时失败时依次等待 5、15、30、60、120、240 秒重试。监听窗口结束后等待已接收任务完成。

切换 `--upload` 会产生独立的扫描范围。要补传已有本地纪要，使用第 7.3 节的单份上传命令。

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

生成逻辑见 [meeting_summary.py](meeting_summary.py)，逐阶段提示词见[提示词汇总](meeting_summary_prompts.md)。每次请求带系统提示词、当次任务和 JSON 结构要求。

| 阶段 | 传入材料与处理规则 |
| --- | --- |
| 分段提取 | 每段最多 12,000 个字符，优先从后半段的空行、换行处分割。第二段起优先携带最近的概览、议题要点与待办，前文草稿上限 6,500 个字符，空间不足时改用简纲 |
| 合并 | 多段时每组最多 5 段，按要点和待办编号归并，同一议题合并，多组继续合并。单段跳过此步 |
| 改写 | 按议题编号将事实改写为连贯段落，议题目录与正文同序 |
| 待办 | 结合概览、正文和任务填写负责方及完成时间。目标为 3～5 项，不足时据实记录。提示词要求区分跟踪日期与交付期限，缺失字段留空。程序不替模型纠正业务判断 |
| 分类与标题 | 结合原名、概览、正文，一次输出「项目分类」和「多维表格主题」。上传时直接读取 Markdown，无需再次调用模型 |

Markdown 默认输出在 `data/feishu/meeting_minutes/`。程序从 `data/feishu/妙记清单.md` 匹配原名、时间和所有者。自动归档还会从妙记详情补充标题和时长。清单缺失时，会议开始时间可能为空，程序不会用妙记创建时间替代。独立 `pdf` 命令用于本地预览，上传命令会自行生成附件。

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

| Markdown「项目分类」 | A 企业配置中的子表地址 | 上传行为 |
| --- | --- | --- |
| 生产管控平台项目 | `FEISHU_BITABLE_PRODUCTION_URL` | 写入生产项目子表 |
| 阿城污水治理数据智能治理平台 | `FEISHU_BITABLE_ACHENG_URL` | 写入阿城项目子表 |
| 其他会议 | 无 | 保留在本地，不写表 |

缺失或无法识别的分类会报错。目标子表必须有「会议主题」文本列、「会议原始链接」文本或超链接列、「会议纪要（视频/文档）」附件列。主题优先使用「多维表格主题」，缺失时回退到妙记原名。「其他会议」只保留在本地。按目标表中原始链接的 `minute_token` 查重，已有记录一律跳过，不改标题、不补附件。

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
| 跟踪归档日志 | `journalctl --user -u feishu-archive.service -f` |
| 临时停止或恢复归档 | `systemctl --user stop feishu-archive.service` 或 `systemctl --user start feishu-archive.service` |
| 实时查看预约日志 | `journalctl --user -u feishu-meeting.service -f` |
| 重启预约服务 | `systemctl --user restart feishu-meeting.service` |
| 临时停止预约服务 | `systemctl --user stop feishu-meeting.service` |
| 查看旧系统服务 | `systemctl status feishu-booking-meeting.service --no-pager` |

## 9. 常见问题

| 现象 | 排查顺序 |
| --- | --- |
| 终端正常，systemd 无法读取授权 | 确认运行用户是 `bobo`、`LARK_CLI=.tools/lark-cli`、组件配置目录一致，再运行第 5.2 节预检。不要用 root 重新授权 |
| 需要频繁登录 | 检查 `offline_access`、应用刷新设置、服务器时间、保活日志及刷新期限。终端出现 `needs_refresh` 时先运行强制只读检查 |
| 授权过期 | 以原 Ubuntu 用户按第 2 节恢复同一 A 企业账号，保留归档和项目表权限。运行 `auth-keepalive --force --no-notify`，核对预约和归档日志后再恢复受影响的服务 |
| 运行正常却没发现新会议 | 检查飞书是否已生成妙记、所有者是否为授权用户、来源是否为会议、创建时间是否在扫描范围内。看 `last_success` 是否推进 |
| 找到妙记但没有 TXT | 依次核对协作者管理权限、应用的 `full_access`、应用导出权限及转写就绪状态。发现已有低权限角色时，检查更新协作者权限 |
| 有 TXT 但没有纪要 | 查归档日志的 DeepSeek HTTP 状态、余额、密钥文件权限和模型名。修复后按[进度与故障恢复](#进度与故障恢复)重试 |
| 有 PDF 但项目表没有记录 | 检查 Markdown 项目分类、是否开启上传、表格链接及必需列，再按妙记原始链接查重。其他会议只在本地保存 |
| 预约机器人无回复或对话断续 | 检查 B 机器人凭证、事件订阅、应用可用范围及旧服务、PyCharm 是否仍在监听 |
| 固定格式成功，自然语言失败 | 检查 Ubuntu 上的 Dify 地址、工作流密钥和输入输出字段。若 Dify 运行在容器里，核对宿主机端口 |
| 提醒未收到 | 核对 A 机器人发送权限、接收人所属应用、可用范围及服务日志，使用「测试授权提醒」验证 |
| 预约服务反复退出 | 先看最近 100 行日志、CLI 路径、A 用户授权和配置文件读权限。修复后再解除重启限制 |

以下命令仅用于修复后恢复预约服务。归档任务的恢复方法见[进度与故障恢复](#进度与故障恢复)。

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

旧服务需要自己的有效用户授权。回滚不会撤销新服务已创建的日程、已发送的邀请或已上传的表格记录。若继续保留新归档服务，需按第 2.2 节为新项目单独启用授权保活定时器，旧预约服务使用的是另一套凭证。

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

**第二步，在 Ubuntu 拉取。** 如服务器连接 GitHub 超时，改用[通过 SSH 传送 Git 提交](#通过-ssh-传送-git-提交)，完成后继续第三步。 用 `bobo` 登录，在 `Code` 工作目录执行。先记录更新前的版本，确认当前分支与本地改动。以下命令在分支不对、工作区有改动或无法快进时停止。遇到异常先排查，不要强制覆盖。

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

确认服务器提交号与 Mac 一致。**只更新文档时到此结束，无需重启。** 修改运行代码或依赖时，先等现有预约对话结束，安排维护窗口。普通更新保留 `.env`、`booking/.env`、`.env.deepseek`、CLI 授权和业务数据，不需重新执行 `--prepare`、`setup` 或用户授权。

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

**第四步，只重启受影响的服务。** 预约代码或共用模块有变动时，确认上述检查通过、旧系统服务仍然停止后执行下列命令。预约重启会清空未完成的内存会话。

```bash
test "$(systemctl show feishu-booking-meeting.service -p ActiveState --value)" = inactive && \
  systemctl --user restart feishu-meeting.service
```

归档代码更新后，等待当前任务完成，再执行 `systemctl --user restart feishu-archive.service`。若仅更新归档，无需重启预约服务。若归档模板也变更，先按上文比对、校验和安装模板的步骤将单元名替换为 `feishu-archive.service`。

### 通过 SSH 传送 Git 提交

适用于 Ubuntu 无法直连 GitHub、Mac 已推送且可连接服务器的情况。仅限同一仓库、同一分支的快进升级。先在 Ubuntu 的 `Code` 目录执行 `git -C feishumeeting_tool rev-parse HEAD`，复制完整提交号。以下命令在 Mac 的 `Code` 目录执行，输入上一步的提交号和已核对的 SSH 目标。只传送两个版本之间的 Git 对象。

```bash
(
  set -eu
  cd feishumeeting_tool
  read -r -p "Ubuntu 当前完整提交号 " before
  read -r -p "SSH 目标（用户@主机） " server
  test "$(git branch --show-current)" = integrated-meetings
  test -z "$(git status --porcelain)"
  git fetch --no-tags origin refs/heads/integrated-meetings:refs/remotes/origin/integrated-meetings
  target=$(git rev-parse HEAD)
  test "$target" = "$(git rev-parse origin/integrated-meetings)"
  test "$before" = "$(git rev-parse --verify "$before^{commit}")"
  test "$target" != "$before"
  git merge-base --is-ancestor "$before" "$target"
  tmp=$(mktemp -d)
  trap 'rm -f "$tmp/update.bundle" && rmdir "$tmp"' EXIT
  git bundle create "$tmp/update.bundle" "$before..refs/heads/integrated-meetings"
  ssh "$server" 'umask 077 && set -C && cat > "$HOME/feishu-update.bundle"' < "$tmp/update.bundle"
  echo "目标提交号 $target"
)
```

如果目标文件已存在，先核实上一次操作，避免覆盖。回到 Ubuntu，输入 Mac 打印的目标提交号。只有校验成功且工作区无改动时才快进。请保留版本号用于验收。

```bash
(
  set -eu
  cd "$HOME/projects/feishu_meeting/Code/feishumeeting_tool"
  read -r -p "Mac 确认的目标提交号 " target
  bundle="$HOME/feishu-update.bundle"
  test "$(git branch --show-current)" = integrated-meetings
  test "$(git remote get-url origin)" = https://github.com/yujiewan22-commits/Feishu_book_meeting.git
  test -z "$(git status --porcelain)"
  before=$(git rev-parse HEAD)
  git bundle verify "$bundle"
  git fetch --no-tags "$bundle" refs/heads/integrated-meetings
  test "$(git rev-parse FETCH_HEAD)" = "$target"
  git merge-base --is-ancestor "$before" "$target"
  git merge --ff-only "$target"
  test "$(git rev-parse HEAD)" = "$target"
  git diff --name-status "$before" HEAD
  unlink "$bundle"
)
```

这组命令更新本地分支。Ubuntu 的远端跟踪引用可能暂时落后，网络恢复后运行 `git -C feishumeeting_tool fetch origin`。以 GitHub 和 Ubuntu 的完整提交号核对结果。仅更新文档时无需重启。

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

核对预约和归档两项用户服务均为 `active/running`、`enabled`，重启次数没有持续增长，旧服务为 `inactive/disabled`，并且 `Linger=yes`。检查最新启动日志，再按第 5.4 节用「预约会议」和「取消」验证消息往返。若更新导致预约不可用，保留更新前后的提交号和错误日志，再按[回滚到旧预约服务](#回滚到旧预约服务)恢复。

## 11. 组件开发索引

在 Mac 或 Ubuntu 的 `Code` 目录运行离线回归测试。更改归档逻辑时重点检查分页、进度恢复、重复任务和上传条件。更改模型提示词时同步维护 [meeting_summary_prompts.md](meeting_summary_prompts.md)，实际运行的提示词位于 [meeting_summary.py](meeting_summary.py)。

```bash
.venv/bin/python -B -m unittest discover -s feishumeeting_tool
```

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
| [prepare_ubuntu.sh](prepare_ubuntu.sh) · [import_booking_env.py](import_booking_env.py) · [feishu-meeting.service](feishu-meeting.service) · [feishu-archive.service](feishu-archive.service) | 预检、依赖安装、旧配置迁移和用户级服务模板 |
| [test_booking.py](test_booking.py) · [test_auth_manager.py](test_auth_manager.py) · [test_upload_bitable.py](test_upload_bitable.py) · [test_import_booking_env.py](test_import_booking_env.py) | 离线回归测试，不发送真实消息或邀请 |

`data/feishu/.auth-health.sqlite3` 保存保活状态和提醒记录，OAuth 凭证由 CLI 管理。逐字稿、Markdown、事件及本地索引位于 `data/feishu/`。迁移和备份时分别处理业务资料与凭证，避免将敏感内容随源码分发。
