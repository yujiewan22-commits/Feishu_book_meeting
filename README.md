# 飞书跨关联组织会议预约 v0.9.0

最终架构：

```text
B 企业用户
→ B 企业机器人
→ 状态机
→ B app 根据 sender.open_id 读取预约人资料
→ A 企业固定用户 user_access_token
→ contact/v3/users/search
→ 找到 B 关联组织用户 external open_id
→ A 用户 primary calendar
→ 创建唯一 Event + 原生 VC
→ 添加 B external attendee
```

不再使用 Event A + Event B，也不再使用 third_party meeting_url 转接。

## 1. 安装

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

填写 `.env`：

```env
APP_ID_A=cli_xxx
APP_SECRET_A=xxx

APP_ID_B=cli_xxx
APP_SECRET_B=xxx

B_TENANT_ID=7669xxxxxxxxxxxxxxx

TIMEZONE=Asia/Shanghai
OAUTH_SCOPES=calendar:calendar calendar:calendar:read contact:user:search
JOIN_MEETING_PERMISSION=only_event_attendees
ALLOW_ATTENDEES_START=true
```

`B_TENANT_ID` 建议填写。它来自 A 用户搜索 B 关联组织成员时的：

```json
"meta_data": {
  "tenant_id": "..."
}
```

用于降低同名误匹配风险。

## 2. A 企业首次用户授权

```powershell
python main.py auth
```

必须使用 A 企业负责创建会议的固定真实用户完成授权。

确认：

```powershell
python main.py whoami
```

## 3. 先测试关联组织搜索

```powershell
python main.py search "万宇杰的测试机器人"
```

应看到：

```json
{
  "open_id": "ou_xxx",
  "name": "万宇杰的测试机器人",
  "is_cross_tenant": true,
  "tenant_id": "..."
}
```

## 4. B 企业机器人配置

B 企业应用开启机器人、长连接事件订阅，并订阅：

```text
im.message.receive_v1
```

B 应用还需要：
- 接收消息
- 机器人发送消息
- 根据本企业用户 open_id 查询用户资料

具体 scope 以 API 返回的 required privilege 为准。

## 5. 启动完整流程

```powershell
python main.py run
```

然后 B 用户给机器人发送：

```text
预约会议
```

状态机顺序：

```text
会议主题
→ 开始时间
→ 结束时间
→ 自动身份解析
→ 创建 A Event
→ 添加 B external attendee
→ 返回预约成功
```

示例：

```text
用户：预约会议
机器人：请输入会议主题。

用户：设备管理讨论会
机器人：请输入开始时间，格式：YYYY-MM-DD HH:MM

用户：2026-10-01 14:00
机器人：请输入结束时间，格式：YYYY-MM-DD HH:MM

用户：2026-10-01 15:00
机器人：正在识别身份并创建会议……
机器人：✅ 会议预约成功
```

## 6. 身份解析原则

B 机器人收到的：

```text
sender.open_id
```

只属于 B 应用上下文，不能直接用于 A Calendar。

正式链路是：

```text
B sender.open_id
→ B app 查姓名/邮箱/手机号
→ A user_access_token 按这些信息重新搜索
→ A 应用上下文 external open_id
→ A Calendar attendee
```

`related_user_service.py` 搜索优先级：

```text
enterprise_email
→ email
→ mobile
→ name
```

并要求：

```text
is_cross_tenant = true
```

如果配置了 `B_TENANT_ID`，还必须 tenant_id 一致。

如果仍出现多个候选人，程序会拒绝自动猜测。

## 7. 当前会议设置

创建原生 VC 时：

```python
"meeting_settings": {
    "join_meeting_permission": "only_event_attendees",
    "allow_attendees_start": True,
}
```

现在 B 用户已经是真正的 Event attendee。

下一步业务验证重点：

```text
A 创建人不进入会议
→ B external attendee 点击会议
→ 验证能否直接发起会议
```

如需临时放宽加入范围，可修改：

```env
JOIN_MEETING_PERMISSION=anyone_can_join
```

## 8. 常用命令

```powershell
python main.py auth
python main.py whoami
python main.py search "姓名"
python main.py run
python main.py logout-local
```
