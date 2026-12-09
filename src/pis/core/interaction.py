"""通知送達、休息狀態與使用者決策的持久化。

這裡不提供任何假的外部執行器。外部動作必須由正式入口註冊真實
executor，並回報 Action Result；未註冊時只能進入 unavailable。
"""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from uuid import uuid4


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class NotificationRecord:
    notification_id: str
    event_id: str
    event_type: str
    title: str
    message: str
    priority: str
    category: str
    needs_response: bool
    response_options: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    decision_id: Optional[str] = None
    reminder_id: Optional[str] = None
    status: str = "pending"  # pending / held / delivered
    created_at: str = field(default_factory=_now)
    delivered_at: Optional[str] = None
    delivery_error: Optional[str] = None

    def to_message(self) -> dict:
        message = {
            "type": "options" if self.needs_response else "response",
            "title": self.title,
            "content": self.message,
            "category": self.category,
            "priority": self.priority,
            "notification_id": self.notification_id,
            "decision_id": self.decision_id,
            "evidence": list(self.evidence),
        }
        if self.needs_response:
            message["options"] = list(self.response_options)
        if self.reminder_id:
            message["reminder_id"] = self.reminder_id
        return message


@dataclass
class Decision:
    id: str
    event_id: str
    event_type: str
    status: str = "awaiting_confirmation"
    response: str = ""
    action_type: str = ""
    execution_detail: str = ""
    external_reference: str = ""
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)


@dataclass
class ActionResult:
    """真實執行器必須明確回報成功與可查的外部憑證。"""

    success: bool
    detail: str
    external_reference: str = ""


@dataclass
class DecisionResult:
    decision: Decision
    message: str
    executed: bool

    def to_message(self) -> dict:
        return {
            "type": "response",
            "content": self.message,
            "decision_id": self.decision.id,
            "decision_status": self.decision.status,
            "executed": self.executed,
            "external_reference": self.decision.external_reference,
        }


class DecisionError(ValueError):
    """決策不存在、已處理或回覆不是允許的選項。"""


class DecisionStore:
    """通知、決策與休息狀態共用的 SQLite 儲存。"""

    def __init__(self, db_path: str = ":memory:"):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(
            self.db_path,
            timeout=30.0,
            check_same_thread=False,
        )
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=5000")
        with self._lock:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS notifications (
                    id TEXT PRIMARY KEY,
                    event_id TEXT NOT NULL,
                    decision_id TEXT UNIQUE,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    delivered_at TEXT,
                    delivery_error TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_notification_status
                ON notifications(status);
                CREATE TABLE IF NOT EXISTS decisions (
                    id TEXT PRIMARY KEY,
                    event_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    response TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    execution_detail TEXT NOT NULL,
                    external_reference TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runtime_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            # 送達認領與通知狀態分開保存；舊資料庫升級不改變已送達記錄。
            columns = {
                row[1]
                for row in self.conn.execute("PRAGMA table_info(notifications)").fetchall()
            }
            for name in ("delivery_owner", "delivery_claimed_at"):
                if name not in columns:
                    self.conn.execute(f"ALTER TABLE notifications ADD COLUMN {name} TEXT")
            self.conn.commit()

    def create_notification(self, record: NotificationRecord) -> None:
        """通知與決策使用固定 ID，跨入口重複建立也不能增加第二筆。"""
        with self._lock:
            if record.decision_id:
                decision = Decision(
                    id=record.decision_id,
                    event_id=record.event_id,
                    event_type=record.event_type,
                )
                self.conn.execute(
                    """
                    INSERT OR IGNORE INTO decisions (
                        id, event_id, event_type, status, response, action_type,
                        execution_detail, external_reference, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, '', '', '', '', ?, ?)
                    """,
                    (
                        decision.id,
                        decision.event_id,
                        decision.event_type,
                        decision.status,
                        decision.created_at,
                        decision.updated_at,
                    ),
                )
            self.conn.execute(
                """
                INSERT OR IGNORE INTO notifications (
                    id, event_id, decision_id, status, payload_json,
                    created_at, delivered_at, delivery_error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.notification_id,
                    record.event_id,
                    record.decision_id,
                    record.status,
                    json.dumps(record.__dict__, ensure_ascii=False),
                    record.created_at,
                    record.delivered_at,
                    record.delivery_error,
                ),
            )
            self.conn.commit()

    def get_notification(self, notification_id: str) -> Optional[NotificationRecord]:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM notifications WHERE id = ?", (notification_id,)
            ).fetchone()
        return self._row_to_notification(row) if row else None

    def get_notification_by_decision(
        self, decision_id: str
    ) -> Optional[NotificationRecord]:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM notifications WHERE decision_id = ?", (decision_id,)
            ).fetchone()
        return self._row_to_notification(row) if row else None

    def find_awaiting_notification(self, response: str) -> Optional[NotificationRecord]:
        """只把明確的「要／不要」或完整選項文字套用到最新已送達決策。"""
        with self._lock:
            row = self.conn.execute(
                """
                SELECT notifications.* FROM notifications
                JOIN decisions ON decisions.id = notifications.decision_id
                WHERE notifications.status = 'delivered'
                  AND decisions.status = 'awaiting_confirmation'
                ORDER BY notifications.delivered_at DESC, notifications.created_at DESC
                LIMIT 1
                """
            ).fetchone()
        if not row:
            return None
        record = self._row_to_notification(row)
        response = response.strip()
        if response in record.response_options or response in ("要", "不要"):
            return record
        return None

    def list_notifications(self, statuses: tuple[str, ...]) -> list[NotificationRecord]:
        if not statuses:
            return []
        placeholders = ",".join("?" for _ in statuses)
        with self._lock:
            rows = self.conn.execute(
                f"SELECT * FROM notifications WHERE status IN ({placeholders}) "
                "ORDER BY created_at ASC",
                statuses,
            ).fetchall()
        return [self._row_to_notification(row) for row in rows]

    def claim_notification_delivery(self, notification_id: str) -> Optional[str]:
        """以 SQLite 原子認領一次送達；其他服務與視窗不得同時呼叫 sender。

        認領期間通知仍是 pending，絕不提前當成 delivered。程序異常中斷時，
        五分鐘後才允許重試；這是防止同時重複送出，不冒充端對端恰好一次保證。
        """
        token = str(uuid4())
        now = datetime.now(timezone.utc)
        stale_before = (now - timedelta(minutes=5)).isoformat()
        with self._lock:
            cursor = self.conn.execute(
                """
                UPDATE notifications
                SET delivery_owner = ?, delivery_claimed_at = ?
                WHERE id = ? AND status = 'pending'
                  AND (
                      delivery_owner IS NULL OR delivery_claimed_at IS NULL
                      OR delivery_claimed_at <= ?
                  )
                """,
                (token, now.isoformat(), notification_id, stale_before),
            )
            self.conn.commit()
            return token if cursor.rowcount == 1 else None

    def release_delivery_claim(
        self, notification_id: str, claim_token: str, error: Optional[str] = None
    ) -> bool:
        """未送出或送出失敗時釋放認領，保留 pending 與真實錯誤。"""
        with self._lock:
            cursor = self.conn.execute(
                """
                UPDATE notifications
                SET delivery_owner = NULL, delivery_claimed_at = NULL,
                    delivery_error = COALESCE(?, delivery_error)
                WHERE id = ? AND status = 'pending' AND delivery_owner = ?
                """,
                (error, notification_id, claim_token),
            )
            self._save_notification_delivery(cursor, notification_id)
            self.conn.commit()
            return cursor.rowcount == 1

    def mark_notification_delivered(
        self, notification_id: str, claim_token: Optional[str] = None
    ) -> bool:
        """只有實際 sender 成功後才呼叫；保留真實送達時間。"""
        delivered_at = _now()
        owner_condition = (
            " AND delivery_owner = ?" if claim_token else " AND delivery_owner IS NULL"
        )
        params = [delivered_at, notification_id]
        if claim_token:
            params.append(claim_token)
        with self._lock:
            cursor = self.conn.execute(
                """
                UPDATE notifications
                SET status = 'delivered', delivered_at = ?, delivery_error = NULL,
                    delivery_owner = NULL, delivery_claimed_at = NULL
                WHERE id = ? AND status = 'pending'
                """ + owner_condition,
                params,
            )
            self._save_notification_delivery(cursor, notification_id)
            self.conn.commit()
            return cursor.rowcount == 1

    def mark_delivery_failed(
        self, notification_id: str, error: str, claim_token: Optional[str] = None
    ) -> bool:
        if claim_token:
            return self.release_delivery_claim(notification_id, claim_token, error)
        with self._lock:
            cursor = self.conn.execute(
                """
                UPDATE notifications SET delivery_error = ?
                WHERE id = ? AND status = 'pending' AND delivery_owner IS NULL
                """,
                (error, notification_id),
            )
            self._save_notification_delivery(cursor, notification_id)
            self.conn.commit()
            return cursor.rowcount == 1

    def _save_notification_delivery(self, cursor, notification_id: str) -> None:
        """同步 payload 的送達欄位，避免資料庫欄位與讀回內容不一致。"""
        row = self.conn.execute(
            "SELECT * FROM notifications WHERE id = ?", (notification_id,)
        ).fetchone()
        if not row:
            return
        record = self._row_to_notification(row)
        self.conn.execute(
            "UPDATE notifications SET payload_json = ? WHERE id = ?",
            (json.dumps(record.__dict__, ensure_ascii=False), notification_id),
        )

    def release_held(self) -> int:
        with self._lock:
            cursor = self.conn.execute(
                "UPDATE notifications SET status = 'pending' WHERE status = 'held'"
            )
            for record in self.list_notifications(("pending",)):
                self.conn.execute(
                    "UPDATE notifications SET payload_json = ? WHERE id = ?",
                    (json.dumps(record.__dict__, ensure_ascii=False), record.notification_id),
                )
            self.conn.commit()
            return cursor.rowcount

    def get_decision(self, decision_id: str) -> Optional[Decision]:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM decisions WHERE id = ?", (decision_id,)
            ).fetchone()
        return self._row_to_decision(row) if row else None

    def update_decision(
        self, decision: Decision, expected_status: Optional[str] = None
    ) -> None:
        """以預期狀態原子更新，避免兩個入口重複執行同一項決策。"""
        decision.updated_at = _now()
        condition = " AND status = ?" if expected_status else ""
        params = [
            decision.status,
            decision.response,
            decision.action_type,
            decision.execution_detail,
            decision.external_reference,
            decision.updated_at,
            decision.id,
        ]
        if expected_status:
            params.append(expected_status)
        with self._lock:
            cursor = self.conn.execute(
                """
                UPDATE decisions SET
                    status = ?, response = ?, action_type = ?,
                    execution_detail = ?, external_reference = ?, updated_at = ?
                WHERE id = ?
                """ + condition,
                params,
            )
            self.conn.commit()
            if cursor.rowcount != 1:
                raise DecisionError("決策已被其他操作更新，未重複執行。")

    def is_resting(self) -> bool:
        with self._lock:
            row = self.conn.execute(
                "SELECT value FROM runtime_state WHERE key = 'resting'"
            ).fetchone()
        return bool(row and row[0] == "true")

    def set_resting(self, resting: bool) -> None:
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO runtime_state(key, value) VALUES ('resting', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                ("true" if resting else "false",),
            )
            self.conn.commit()

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    @staticmethod
    def _row_to_notification(row: tuple) -> NotificationRecord:
        # payload 保留完整選項與證據；獨立欄位是實際送達狀態的權威來源。
        payload = json.loads(row[4])
        payload.update(status=row[3], delivered_at=row[6], delivery_error=row[7])
        return NotificationRecord(**payload)

    @staticmethod
    def _row_to_decision(row: tuple) -> Decision:
        return Decision(
            id=row[0],
            event_id=row[1],
            event_type=row[2],
            status=row[3],
            response=row[4],
            action_type=row[5],
            execution_detail=row[6],
            external_reference=row[7],
            created_at=row[8],
            updated_at=row[9],
        )


class DecisionService:
    """處理使用者的一次決策；沒有真實 executor 就不假裝執行。"""

    def __init__(
        self,
        store: DecisionStore,
        executors: Optional[dict[str, Callable[[Decision, str], ActionResult]]] = None,
    ):
        self.store = store
        self._executors = executors or {}

    def respond_to_text(self, response: str) -> Optional[DecisionResult]:
        """自由輸入只有在明確對應現有決策時才介入，其餘仍是一般聊天。"""
        notification = self.store.find_awaiting_notification(response)
        if notification is None or not notification.decision_id:
            return None
        return self.respond(notification.decision_id, response)

    def respond(self, decision_id: str, response: str) -> DecisionResult:
        decision = self.store.get_decision(decision_id)
        if decision is None:
            raise DecisionError("找不到這項決策，未執行任何操作。")
        if decision.status != "awaiting_confirmation":
            raise DecisionError(f"這項決策目前為 {decision.status}，不可重複執行。")

        notification = self.store.get_notification_by_decision(decision_id)
        options = notification.response_options if notification else []
        response = response.strip()
        if response not in options and response not in ("要", "不要"):
            raise DecisionError("回覆不在本決策的允許選項中，未執行任何操作。")
        if response == "要":
            if not options:
                raise DecisionError("這項決策沒有可確認的選項。")
            response = options[0]

        if "稍後" in response:
            decision.status = "postponed"
            decision.response = response
            decision.execution_detail = "已保留決策，尚未執行外部操作。"
            self.store.update_decision(decision, "awaiting_confirmation")
            return DecisionResult(decision, decision.execution_detail, False)
        if response == "不要" or any(
            marker in response for marker in ("取消", "拒絕", "忽略")
        ):
            decision.status = "rejected"
            decision.response = response
            decision.execution_detail = "已記錄拒絕，未執行外部操作。"
            self.store.update_decision(decision, "awaiting_confirmation")
            return DecisionResult(decision, decision.execution_detail, False)

        decision.response = response
        decision.action_type = self._required_action(decision.event_type, response)
        if not decision.action_type:
            decision.status = "confirmed"
            decision.execution_detail = "已記錄您的確認；這個選項不需要外部操作。"
            self.store.update_decision(decision, "awaiting_confirmation")
            return DecisionResult(decision, decision.execution_detail, False)

        decision.status = "executing"
        self.store.update_decision(decision, "awaiting_confirmation")
        executor = self._executors.get(decision.action_type)
        if executor is None:
            decision.status = "unavailable"
            decision.execution_detail = (
                f"已記錄您的確認，但{self._action_label(decision.action_type)}"
                "尚未接通，沒有執行任何外部操作。"
            )
            self.store.update_decision(decision, "executing")
            return DecisionResult(decision, decision.execution_detail, False)

        try:
            result = executor(decision, response)
            if not isinstance(result, ActionResult):
                raise TypeError("executor 必須回傳 ActionResult")
            if result.success and (
                not result.detail.strip() or not result.external_reference.strip()
            ):
                raise ValueError("外部操作缺少完成說明或執行憑證，不能標記完成")
            decision.status = "completed" if result.success else "failed"
            decision.execution_detail = result.detail
            decision.external_reference = result.external_reference
            self.store.update_decision(decision, "executing")
            return DecisionResult(decision, result.detail, result.success)
        except Exception as error:
            decision.status = "failed"
            decision.execution_detail = f"外部操作失敗：{error}"
            self.store.update_decision(decision, "executing")
            return DecisionResult(decision, decision.execution_detail, False)

    @staticmethod
    def _required_action(event_type: str, response: str) -> str:
        if event_type == "delivery":
            return "delivery_order"
        if event_type == "travel":
            return "travel_booking"
        if event_type == "schedule" and "修改" in response:
            return "calendar_update"
        if event_type in ("emergency", "fall") and "確認安全" not in response:
            return "emergency_contact"
        return ""

    @staticmethod
    def _action_label(action_type: str) -> str:
        return {
            "delivery_order": "外送平台",
            "travel_booking": "出行預訂服務",
            "calendar_update": "日曆修改功能",
            "emergency_contact": "緊急聯絡通知功能",
        }.get(action_type, "外部服務")
