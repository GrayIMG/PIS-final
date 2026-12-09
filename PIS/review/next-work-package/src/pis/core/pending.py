"""可持久化的延後事件佇列。

日常事件先保存原文與待處理狀態；只有成功完成後才移出佇列，
程式重啟或模型失敗都不會讓待整理事件無聲消失。
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from pis.core.event import Event


class PendingEventStore:
    """以 SQLite 保存待處理事件；與正式事件使用同一個資料庫檔。"""

    def __init__(self, db_path: str = ":memory:"):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(
            self.db_path,
            timeout=30.0,
            check_same_thread=False,
        )
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=5000")
        with self._lock:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pending_events (
                    event_id TEXT PRIMARY KEY,
                    event_json TEXT NOT NULL,
                    queued_at TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT
                )
                """
            )
            self.conn.commit()

    def enqueue(self, event: Event) -> None:
        """加入待處理佇列；同一事件重複觸發不會增加佇列項目。"""
        with self._lock:
            self.conn.execute(
                """
                INSERT OR IGNORE INTO pending_events (
                    event_id, event_json, queued_at, attempts, last_error
                ) VALUES (?, ?, ?, 0, NULL)
                """,
                (
                    event.id,
                    json.dumps(event.__dict__, ensure_ascii=False),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            self.conn.commit()

    def all(self) -> list[Event]:
        """依進入佇列的順序讀回完整事件。"""
        with self._lock:
            rows = self.conn.execute(
                "SELECT event_json FROM pending_events ORDER BY queued_at ASC"
            ).fetchall()
        return [Event(**json.loads(row[0])) for row in rows]

    def complete(self, event_id: str) -> None:
        """只有實際處理成功後，才允許呼叫此方法移除待辦。"""
        with self._lock:
            self.conn.execute(
                "DELETE FROM pending_events WHERE event_id = ?", (event_id,)
            )
            self.conn.commit()

    def record_failure(self, event_id: str, error: str) -> None:
        """記錄失敗原因，但保留事件供稍後或重啟後重試。"""
        with self._lock:
            self.conn.execute(
                """
                UPDATE pending_events
                SET attempts = attempts + 1, last_error = ?
                WHERE event_id = ?
                """,
                (error, event_id),
            )
            self.conn.commit()

    def count(self) -> int:
        with self._lock:
            return self.conn.execute(
                "SELECT COUNT(*) FROM pending_events"
            ).fetchone()[0]

    def close(self) -> None:
        with self._lock:
            self.conn.close()
