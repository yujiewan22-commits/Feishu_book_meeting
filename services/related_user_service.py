from config import B_TENANT_ID
from services.feishu_user_http import FeishuUserHttp


class RelatedUserService:
    def __init__(self):
        self.http = FeishuUserHttp()

    def search(self, query: str) -> list[dict]:
        data = self.http.request(
            "POST",
            "/open-apis/contact/v3/users/search",
            params={"user_id_type": "open_id"},
            json={"query": query, "page_size": 20},
        )
        items = data.get("data", {}).get("items", [])
        return [self._normalize_item(item) for item in items]

    def resolve(self, booker: dict) -> dict:
        queries = []
        for key in ("enterprise_email", "email", "mobile", "name"):
            value = (booker.get(key) or "").strip()
            if value and value not in queries:
                queries.append(value)

        if not queries:
            raise RuntimeError(
                "B 侧没有取得可用于关联组织搜索的姓名、邮箱或手机号。"
            )

        all_candidates = []

        for query in queries:
            candidates = [
                item for item in self.search(query)
                if item["is_cross_tenant"]
            ]

            if B_TENANT_ID:
                candidates = [
                    item for item in candidates
                    if item["tenant_id"] == B_TENANT_ID
                ]

            if not candidates:
                continue

            all_candidates = candidates

            name = (booker.get("name") or "").strip()
            exact_name = [
                item for item in candidates
                if name and item["name"] == name
            ]

            if len(exact_name) == 1:
                return exact_name[0]

            if len(candidates) == 1:
                return candidates[0]

        if not all_candidates:
            raise RuntimeError(
                "A 用户通讯录中没有找到对应的 B 关联组织用户。"
            )

        preview = [
            {
                "name": item["name"],
                "open_id": item["open_id"],
                "tenant_id": item["tenant_id"],
            }
            for item in all_candidates
        ]
        raise RuntimeError(
            f"关联组织搜索结果不唯一，程序拒绝自动猜测：{preview}"
        )

    @staticmethod
    def _normalize_item(item: dict) -> dict:
        meta = item.get("meta_data") or {}
        i18n = meta.get("i18n_names") or {}
        name = (
            i18n.get("zh_cn")
            or i18n.get("zh_tw")
            or i18n.get("en_us")
            or ""
        )
        return {
            "open_id": item.get("id") or "",
            "name": name,
            "display_info": item.get("display_info") or "",
            "is_cross_tenant": bool(meta.get("is_cross_tenant")),
            "is_registered": bool(meta.get("is_registered")),
            "tenant_id": str(meta.get("tenant_id") or ""),
            "email": meta.get("mail_address") or "",
            "enterprise_email": meta.get("enterprise_mail_address") or "",
        }
