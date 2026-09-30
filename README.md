# 飞书 user_access_token 跨关联组织日程验证项目

这个项目先验证最关键的一件事：

> A 企业固定真实用户通过 `user_access_token` 操作自己的主日历时，
> 是否可以像 `lark-cli --as user` 一样，把关联组织 B 的用户加入日程。

## 项目结构

```text
feishu_user_access_calendar/
├── auth/
│   ├── token_store.py
│   └── user_auth.py
├── services/
│   ├── feishu_http.py
│   └── calendar_service.py
├── data/
├── .env.example
├── config.py
├── main.py
└── requirements.txt
```

## 身份模型

旧方案：

```text
APP_ID + APP_SECRET
→ tenant_access_token
→ 应用身份
→ 应用日历
```

本项目：

```text
A 企业固定真实用户
→ OAuth
→ user_access_token
→ A 用户主日历
→ 创建 Event + 原生 VC
→ 添加关联组织 B 用户
```

## 安装

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env .env
```

填写 `.env`：

```env
FEISHU_APP_ID=cli_xxx
FEISHU_APP_SECRET=xxx
B_RELATED_USER_ID=ou_xxx
```

首次授权：

```bash
python main.py auth
```

验证当前身份：

```bash
python main.py whoami
```

创建测试日程：

```bash
python main.py create ^
  --title "AB跨企业会议测试" ^
  --start "2026-09-30 14:00" ^
  --end "2026-09-30 15:00"
```

也可以临时指定参与人：

```bash
python main.py create ^
  --start "2026-09-30 14:00" ^
  --end "2026-09-30 15:00" ^
  --attendee-id "ou_xxx"
```

首次验证时，`B_RELATED_USER_ID` 请使用你已经通过
`lark-cli --as user` 成功添加关联组织联系人时实际使用的那个 ID，
不要直接拿 B 应用自己获得的 open_id 来替代。

成功标准：

```text
1. Event 由 A 真实用户创建
2. B 关联组织用户成功成为 attendee
3. B 用户日历能看到同一个 Event
4. A 创建者不入会时，B attendee 能否凭 allow_attendees_start=True 发起会议
```
