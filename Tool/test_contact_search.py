import sys

from services.feishu_http import FeishuUserHttp


class ContactSearchService:
    def __init__(self):
        self.http = FeishuUserHttp()

    def search_user(self, query: str):
        """
        使用 A 企业固定用户的 user_access_token，
        搜索其当前可见通讯录中的用户。

        目标：
        验证能否搜到 B 企业关联组织成员。
        """

        data = self.http.request(
            "POST",
            "/open-apis/contact/v3/users/search",
            params={
                "user_id_type": "open_id",
            },
            json={
                "query": query,
                "page_size": 20,
            },
        )

        return data


def extract_users(data: dict):
    """
    先兼容几种可能的返回结构，
    方便第一次实验直接观察。
    """
    payload = data.get("data", {})

    users = (
        payload.get("users")
        or payload.get("items")
        or payload.get("user_list")
        or []
    )

    return users


def print_result(data: dict):
    print("\n==============================")
    print("原始返回")
    print("==============================")
    print(data)

    users = extract_users(data)

    print("\n==============================")
    print(f"解析到用户数量：{len(users)}")
    print("==============================")

    for index, user in enumerate(users, start=1):
        print(f"\n[{index}]")
        print(f"name             = {user.get('name')}")
        print(f"localized_name   = {user.get('localized_name')}")
        print(f"open_id          = {user.get('open_id')}")
        print(f"user_id          = {user.get('user_id')}")
        print(f"union_id         = {user.get('union_id')}")
        print(f"department       = {user.get('department')}")
        print(f"is_cross_tenant  = {user.get('is_cross_tenant')}")
        print(f"email            = {user.get('email')}")
        print(f"enterprise_email = {user.get('enterprise_email')}")
        print(f"mobile           = {user.get('mobile')}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(
            '用法：python -m Tool.test_contact_search "用户名 / 邮箱 / 手机号"'
        )
        raise SystemExit(1)

    query = sys.argv[1]

    service = ContactSearchService()

    print(f"\n正在搜索：{query}")

    result = service.search_user(query)

    print_result(result)