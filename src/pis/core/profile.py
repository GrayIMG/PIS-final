"""首次使用引導與本機使用者資料；不經 LLM、不上傳個人資料。"""

from __future__ import annotations

import re
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


@dataclass
class UserProfile:
    assistant_name: str = "PIS"
    basic_info: str = ""
    onboarding_step: str = "not_started"
    created_at: str = ""
    updated_at: str = ""

    @property
    def onboarding_completed(self) -> bool:
        return self.onboarding_step == "completed"

    def public_dict(self) -> dict[str, Any]:
        """只提供桌面顯示與喚醒需要的欄位，不回傳基本資料內容。"""
        return {
            "assistant_name": self.assistant_name,
            "onboarding_completed": self.onboarding_completed,
            "onboarding_step": self.onboarding_step,
        }


class ProfileStore:
    """以同一個 PIS SQLite 檔保存首次使用進度，重啟可續接。"""

    def __init__(self, db_path: str):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30.0)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_profile (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                assistant_name TEXT NOT NULL DEFAULT 'PIS',
                basic_info TEXT NOT NULL DEFAULT '',
                onboarding_step TEXT NOT NULL DEFAULT 'not_started',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        self.conn.commit()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def get(self) -> UserProfile:
        with self._lock:
            row = self.conn.execute(
                "SELECT assistant_name, basic_info, onboarding_step, created_at, updated_at "
                "FROM user_profile WHERE id = 1"
            ).fetchone()
        if row is None:
            return UserProfile()
        return UserProfile(*row)

    def _save(self, profile: UserProfile) -> UserProfile:
        now = self._now()
        if not profile.created_at:
            profile.created_at = now
        profile.updated_at = now
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO user_profile(
                    id, assistant_name, basic_info, onboarding_step, created_at, updated_at
                ) VALUES (1, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    assistant_name = excluded.assistant_name,
                    basic_info = excluded.basic_info,
                    onboarding_step = excluded.onboarding_step,
                    updated_at = excluded.updated_at
                """
                , (
                    profile.assistant_name,
                    profile.basic_info,
                    profile.onboarding_step,
                    profile.created_at,
                    profile.updated_at,
                ),
            )
            self.conn.commit()
        return profile

    def begin(self) -> UserProfile:
        profile = self.get()
        if profile.onboarding_step == "not_started":
            profile.onboarding_step = "naming"
            self._save(profile)
        return profile

    @staticmethod
    def _is_skip(text: str) -> bool:
        return text.strip().lower() in {"跳過", "略過", "不用", "不用了", "skip"}

    @staticmethod
    def normalize_assistant_name(text: str) -> str:
        name = text.strip()
        name = re.sub(r"^(?:我想要叫你|我想叫你|你就叫|你叫|叫你|名字是|叫)\s*", "", name)
        return name.strip().strip("。！!，,；; ")

    def _message(
        self,
        profile: UserProfile,
        content: str,
        options: Optional[list[str]] = None,
        error: Optional[str] = None,
    ) -> dict[str, Any]:
        message = {
            "type": "onboarding",
            "step": profile.onboarding_step,
            "content": content,
            "options": options or [],
            "onboarding_completed": profile.onboarding_completed,
            "profile": profile.public_dict(),
        }
        if error:
            message["error"] = error
        return message

    def current_message(self) -> dict[str, Any]:
        profile = self.begin()
        if profile.onboarding_step == "naming":
            return self._message(
                profile,
                "我是 PIS，您的私人陪伴系統。先幫我取個名字吧；以後您就能用這個名字喚醒我。也可以說「跳過」，先用 PIS。",
                ["跳過"],
            )
        if profile.onboarding_step == "basic_info":
            return self._message(
                profile,
                f"以後我叫「{profile.assistant_name}」。也想認識您：可以告訴我稱呼、年齡與日常作息；不想提供的話，直接說「跳過」即可。",
                ["跳過"],
            )
        return self._message(
            profile,
            f"「{profile.assistant_name}」已就緒。",
        )

    def handle(self, text: str) -> dict[str, Any]:
        profile = self.begin()
        value = text.strip()
        if profile.onboarding_completed:
            return self.current_message()
        if not value:
            return self._message(
                profile,
                "我還在等您的回覆；也可以選擇「跳過」。",
                ["跳過"],
                error="empty_response",
            )

        if profile.onboarding_step == "naming":
            name = "PIS" if self._is_skip(value) else self.normalize_assistant_name(value)
            if not name or len(name) > 20 or any(ord(char) < 32 for char in name):
                return self._message(
                    profile,
                    "這個名字不太合適。請用 20 字以內的名稱，或選擇「跳過」。",
                    ["跳過"],
                    error="invalid_assistant_name",
                )
            profile.assistant_name = name
            profile.onboarding_step = "basic_info"
            self._save(profile)
            return self.current_message()

        if profile.onboarding_step == "basic_info":
            if len(value) > 500:
                return self._message(
                    profile,
                    "這段資料超過 500 字，請縮短後再傳一次；也可以選擇「跳過」。",
                    ["跳過"],
                    error="basic_info_too_long",
                )
            profile.basic_info = "" if self._is_skip(value) else value
            profile.onboarding_step = "completed"
            self._save(profile)
            return self._message(
                profile,
                f"設定完成了。我是「{profile.assistant_name}」，資料只保存在這台電腦。以後喊我的名字就能喚醒我。",
            )

        return self.current_message()

    def close(self) -> None:
        with self._lock:
            self.conn.close()
