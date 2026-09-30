import base64
import time
import webbrowser

import requests

from config import (
    APP_ID,
    APP_SECRET,
    OAUTH_SCOPES,
    TOKEN_FILE,
    OPEN_BASE,
    ACCOUNTS_BASE,
    validate_config,
)
from auth.token_store import TokenStore


DEVICE_AUTH_URL = f"{ACCOUNTS_BASE}/oauth/v1/device_authorization"
TOKEN_URL = f"{OPEN_BASE}/open-apis/authen/v2/oauth/token"
USER_INFO_URL = f"{OPEN_BASE}/open-apis/authen/v1/user_info"


class UserAuth:
    def __init__(self):
        validate_config()
        self.store = TokenStore(TOKEN_FILE)

    def login(self):
        scope = OAUTH_SCOPES.strip()
        if "offline_access" not in scope.split():
            scope = f"{scope} offline_access".strip()

        basic = base64.b64encode(
            f"{APP_ID}:{APP_SECRET}".encode("utf-8")
        ).decode("ascii")

        resp = requests.post(
            DEVICE_AUTH_URL,
            data={"client_id": APP_ID, "scope": scope},
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            timeout=20,
        )
        data = self._json_or_raise(resp, "申请设备授权失败")

        device_code = data["device_code"]
        verify_url = data.get("verification_uri_complete") or data.get("verification_uri")
        interval = max(int(data.get("interval", 5)), 2)
        expires_in = int(data.get("expires_in", 240))

        print("\n请使用 A 企业中负责创建会议的固定用户完成授权：")
        print(verify_url)
        print("\n正在等待授权……")

        try:
            webbrowser.open(verify_url)
        except Exception:
            pass

        deadline = time.time() + expires_in
        while time.time() < deadline:
            time.sleep(interval)

            token_resp = requests.post(
                TOKEN_URL,
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                    "device_code": device_code,
                    "client_id": APP_ID,
                    "client_secret": APP_SECRET,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=20,
            )

            token_data = token_resp.json()

            if token_resp.ok and token_data.get("access_token"):
                saved = self._normalize_and_save(token_data)
                info = self.get_user_info(saved["access_token"])
                print("\n授权成功。")
                print(f"用户：{info.get('name')}")
                print(f"open_id：{info.get('open_id')}")
                print(f"token 已保存：{TOKEN_FILE}")
                return saved

            error = token_data.get("error", "")
            if error == "authorization_pending":
                continue
            if error == "slow_down":
                interval = min(interval + 5, 30)
                continue

            raise RuntimeError(
                f"用户授权失败：{token_data.get('error_description') or error or token_data}"
            )

        raise TimeoutError("等待飞书用户授权超时，请重新执行 python main.py auth")

    def get_access_token(self) -> str:
        token_data = self.store.load()

        if self.store.is_access_token_valid(token_data):
            return token_data["access_token"]

        if self.store.is_refresh_token_valid(token_data):
            return self.refresh(token_data["refresh_token"])["access_token"]

        raise RuntimeError("没有可用的 user_access_token，请先执行：python main.py auth")

    def refresh(self, refresh_token: str):
        resp = requests.post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": APP_ID,
                "client_secret": APP_SECRET,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=20,
        )
        data = self._json_or_raise(resp, "刷新 user_access_token 失败")
        saved = self._normalize_and_save(data)
        print("[Auth] user_access_token 已自动刷新")
        return saved

    def get_user_info(self, access_token: str | None = None):
        access_token = access_token or self.get_access_token()
        resp = requests.get(
            USER_INFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=20,
        )
        data = self._json_or_raise(resp, "获取当前授权用户失败")
        return data.get("data", data)

    def logout_local(self):
        self.store.clear()
        print("本地保存的 user token 已清除。")

    def _normalize_and_save(self, data: dict):
        now = int(time.time())
        expires_in = int(data.get("expires_in", 7200))
        refresh_expires_in = int(
            data.get("refresh_token_expires_in")
            or data.get("refresh_expires_in")
            or 604800
        )

        saved = {
            "access_token": data["access_token"],
            "refresh_token": data.get("refresh_token", ""),
            "expires_in": expires_in,
            "refresh_token_expires_in": refresh_expires_in,
            "expires_at": now + expires_in,
            "refresh_expires_at": now + refresh_expires_in,
            "scope": data.get("scope", ""),
            "token_type": data.get("token_type", "Bearer"),
        }
        self.store.save(saved)
        return saved

    @staticmethod
    def _json_or_raise(resp, prefix: str):
        try:
            data = resp.json()
        except Exception:
            raise RuntimeError(
                f"{prefix}：HTTP {resp.status_code}，返回内容不是 JSON：{resp.text}"
            )

        if not resp.ok:
            raise RuntimeError(f"{prefix}：HTTP {resp.status_code}，{data}")

        if "code" in data and data.get("code") not in (0, None):
            raise RuntimeError(
                f"{prefix}：code={data.get('code')} msg={data.get('msg')}"
            )
        return data
