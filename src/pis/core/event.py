"""PIS 事件模型 + SQLite 儲存

事件數據模型：
- id (UUIDv7): 事件唯一標識
- timestamp: 事件發生時間
- received_at: 系統接收時間
- source: 事件來源（audio, payment, gps, calendar, keyboard）
- content: 事件原始內容
- auth_scope: 認證範圍（public, private, confidential）
- dedup_key: SHA256(source + content)，用於去重
- event_type: 事件類型（emergency, conversation, purchase, schedule, daily）
- related_ids: 關聯事件 ID 列表

與架構書的對應：
- §4.1 事件接收與儲存：所有事件存入資料庫，按時間順序排列
- §4.1 事件去重：dedup_key = SHA256(source + content)
"""

import hashlib
import logging
import os
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from typing import Optional

logger = logging.getLogger(__name__)


def get_default_db_path() -> str:
    """回傳正式資料庫位置；測試與實機驗證可用 PIS_DB_PATH 隔離。"""
    configured = os.environ.get("PIS_DB_PATH")
    if configured:
        return configured
    project_root = Path(__file__).resolve().parents[3]
    return str(project_root / "data" / "pis.db")


@dataclass
class Event:
    """事件數據模型"""

    # 基本欄位
    id: str
    timestamp: str
    received_at: str
    source: str
    content: str
    auth_scope: str = "private"
    dedup_key: str = ""
    event_type: str = "daily"
    related_ids: list = field(default_factory=list)

    @classmethod
    def create(
        cls,
        source: str,
        content: str,
        timestamp: str | None = None,
        event_type: str = "daily",
        related_ids: list | None = None,
    ) -> "Event":
        """創建事件實例，自動計算 dedup_key

        Args:
            source: 事件來源（audio, payment, gps, calendar, keyboard）
            content: 事件原始內容
            timestamp: 事件發生時間（ISO 8601），預設現在
            event_type: 事件類型（emergency, conversation, purchase, schedule, daily）
            related_ids: 關聯事件 ID 列表

        Returns:
            Event 實例
        """
        ts = timestamp or datetime.now(timezone.utc).isoformat()
        return cls(
            id=str(uuid4()),
            timestamp=ts,
            received_at=datetime.now(timezone.utc).isoformat(),
            source=source,
            content=content,
            event_type=event_type,
            related_ids=related_ids or [],
            dedup_key=cls._compute_dedup_key(source, content),
        )

    @staticmethod
    def _compute_dedup_key(source: str, content: str) -> str:
        """計算去重 key：SHA256(source + content)"""
        return hashlib.sha256(f"{source}:{content}".encode("utf-8")).hexdigest()[:16]


class EventStore:
    """SQLite 事件儲存

    特性：
    - WAL 模式啟用（併發寫入需求）
    - 按 timestamp 索引
    - dedup_key 唯一索引（防止重複）
    """

    def __init__(self, db_path: str = ":memory:"):
        import threading

        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False 僅允許跨執行緒使用；所有操作仍由 _lock 串行保護。
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(
            self.db_path,
            timeout=30.0,
            check_same_thread=False,
        )
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self._init_db()

    def _init_db(self):
        """初始化資料庫表結構"""
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                received_at TEXT NOT NULL,
                source TEXT NOT NULL,
                content TEXT NOT NULL,
                auth_scope TEXT DEFAULT 'private',
                dedup_key TEXT UNIQUE,
                event_type TEXT DEFAULT 'daily',
                related_ids TEXT DEFAULT '[]'
            )
        """)
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_timestamp ON events(timestamp)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_source ON events(source)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_dedup ON events(dedup_key)")
        self.conn.commit()

    def insert(self, event: Event) -> bool:
        """插入事件到資料庫

        Args:
            event: Event 實例

        Returns:
            True 如果插入成功，False 如果去重 key 已存在
        """
        import json

        try:
            with self._lock:
                # 必須用一般 INSERT：OR IGNORE 會吞掉唯一鍵衝突（不拋 IntegrityError），
                # 使去重分支永遠不觸發、重複事件一律回傳 True。
                # 重複插入（id 或 dedup_key 衝突）由下方 except IntegrityError 捕捉，回傳 False。
                self.conn.execute("""
                    INSERT INTO events
                    (id, timestamp, received_at, source, content, auth_scope, dedup_key, event_type, related_ids)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    event.id,
                    event.timestamp,
                    event.received_at,
                    event.source,
                    event.content,
                    event.auth_scope,
                    event.dedup_key,
                    event.event_type,
                    json.dumps(event.related_ids),
                ))
                self.conn.commit()
            logger.info(f"[EventStore] 插入成功: {event.id} ({event.dedup_key})")
            return True

        except sqlite3.IntegrityError:
            logger.info(f"[EventStore] 去重：key={event.dedup_key} 已存在")
            return False

    def query_by_time(self, start: str | None = None, end: str | None = None, limit: int = 100) -> list[Event]:
        """按時間範圍查詢事件，結果按 timestamp 排序

        Args:
            start: 開始時間（ISO 8601），預設不過濾
            end: 結束時間（ISO 8601），預設不過濾
            limit: 最大返回數量，預設 100

        Returns:
            Event 列表（按時間降序排列）
        """
        query = "SELECT * FROM events WHERE 1=1"
        params: list = []

        if start:
            query += " AND timestamp >= ?"
            params.append(start)
        if end:
            query += " AND timestamp <= ?"
            params.append(end)

        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        with self._lock:
            cursor = self.conn.execute(query, params)
            rows = cursor.fetchall()

        return [self._row_to_event(row) for row in rows]

    def query_by_source(self, source: str, limit: int = 100) -> list[Event]:
        """按來源查詢事件

        Args:
            source: 事件來源（audio, payment, gps, calendar, keyboard）
            limit: 最大返回數量

        Returns:
            Event 列表（按時間降序排列）
        """
        with self._lock:
            cursor = self.conn.execute(
                "SELECT * FROM events WHERE source = ? ORDER BY timestamp DESC LIMIT ?",
                (source, limit),
            )
            rows = cursor.fetchall()

        return [self._row_to_event(row) for row in rows]

    def query_by_dedup_key(self, dedup_key: str) -> Optional[Event]:
        """按去重 key 查詢事件

        Args:
            dedup_key: 去重 key

        Returns:
            Event 實例（如果存在），否則 None
        """
        with self._lock:
            cursor = self.conn.execute(
                "SELECT * FROM events WHERE dedup_key = ?",
                (dedup_key,),
            )
            row = cursor.fetchone()

        if row:
            return self._row_to_event(row)
        return None

    def check_dedup(self, dedup_key: str) -> bool:
        """檢查去重 key 是否存在

        Args:
            dedup_key: 去重 key

        Returns:
            True 如果已存在（需要去重），否則 False
        """
        event = self.query_by_dedup_key(dedup_key)
        return event is not None

    def count(self) -> int:
        """返回資料庫中的事件總數"""
        with self._lock:
            cursor = self.conn.execute("SELECT COUNT(*) FROM events")
            return cursor.fetchone()[0]

    def clear(self):
        """清空所有事件（用於測試）"""
        with self._lock:
            self.conn.execute("DELETE FROM events")
            self.conn.commit()

    def close(self):
        """關閉共享連線；正式程序結束或重啟驗證時使用。"""
        with self._lock:
            self.conn.close()

    @staticmethod
    def _row_to_event(row: tuple) -> Event:
        """將資料庫行轉換為 Event 實例"""
        import json

        return Event(
            id=row[0],
            timestamp=row[1],
            received_at=row[2],
            source=row[3],
            content=row[4],
            auth_scope=row[5],
            dedup_key=row[6],
            event_type=row[7],
            related_ids=json.loads(row[8]) if row[8] else [],
        )
