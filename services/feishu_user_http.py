import requests
from auth.user_auth import UserAuth
from config import OPEN_BASE


class FeishuUserHttp:
    def __init__(self):
        self.auth = UserAuth()

    def request(self, method: str, path: str, *, params=None, json=None):
        token = self.auth.get_access_token()
        resp = requests.request(
            method=method,
            url=f"{OPEN_BASE}{path}",
            params=params,
            json=json,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json; charset=utf-8",
            },
            timeout=30,
        )
        try:
            data = resp.json()
        except Exception:
            raise RuntimeError(
                f"飞书 API 返回非 JSON：HTTP {resp.status_code} {resp.text}"
            )
        if not resp.ok:
            raise RuntimeError(
                f"飞书 API HTTP 错误：{resp.status_code} {data}"
            )
        if data.get("code", 0) != 0:
            raise RuntimeError(
                f"飞书 API 错误：code={data.get('code')} "
                f"msg={data.get('msg')} data={data.get('data')}"
            )
        return data
