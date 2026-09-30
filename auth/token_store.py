import json
import time
from pathlib import Path


class TokenStore:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self):
        if not self.path.exists():
            return None
        with self.path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def save(self, token_data: dict):
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(token_data, f, ensure_ascii=False, indent=2)
        tmp.replace(self.path)

    def clear(self):
        if self.path.exists():
            self.path.unlink()

    @staticmethod
    def is_access_token_valid(token_data: dict, safety_seconds: int = 120) -> bool:
        if not token_data:
            return False
        expires_at = int(token_data.get("expires_at", 0))
        return bool(token_data.get("access_token")) and time.time() < expires_at - safety_seconds

    @staticmethod
    def is_refresh_token_valid(token_data: dict, safety_seconds: int = 120) -> bool:
        if not token_data:
            return False
        refresh_expires_at = int(token_data.get("refresh_expires_at", 0))
        return bool(token_data.get("refresh_token")) and time.time() < refresh_expires_at - safety_seconds
