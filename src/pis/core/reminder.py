"""可持久化的 PIS 本機提醒。

提醒只在本機建立與觸發，不冒充外部日曆或鬧鐘服務。SQLite 的觸發認領
與通知送達認領分開保存；程序重啟後可以恢復，但不宣稱網路恰好一次送達。
"""

from __future__ import annotations

import asyncio
import logging
import re
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Awaitable, Callable, Optional
from uuid import NAMESPACE_URL, uuid4, uuid5
from zoneinfo import ZoneInfo

from pis.core.interaction import NotificationRecord
from pis.services.pusher import NotificationService

logger = logging.getLogger(__name__)

TAIPEI_TIMEZONE = "Asia/Taipei"
_CLAIM_TIMEOUT = timedelta(minutes=5)
_FULLWIDTH = str.maketrans("０１２３４５６７８９：", "0123456789:")
_CLOCK_PATTERN = r"""
    (?P<hour>\d{1,2})\s*(?:
        (?:點|時)\s*(?:(?P<minute>\d{1,2})\s*分?|(?P<half>半))?
        |:\s*(?P<clock_minute>\d{1,2})
    )
"""
_DAY_TIME = re.compile(
    r"(?P<day>今天|今日|明天|明日|後天)\s*"
    r"(?:(?P<period>凌晨|上午|早上|清晨|中午|下午|傍晚|晚上|夜間)\s*)?"
    + _CLOCK_PATTERN,
    re.VERBOSE,
)
_DATE_TIME = re.compile(
    r"(?P<year>\d{4})(?:年|[-/])(?P<month>\d{1,2})(?:月|[-/])"
    r"(?P<date>\d{1,2})日?\s*"
    r"(?:(?P<period>凌晨|上午|早上|清晨|中午|下午|傍晚|晚上|夜間)\s*)?"
    + _CLOCK_PATTERN,
    re.VERBOSE,
)
_RELATIVE_TIME = re.compile(
    r"(?P<amount>\d{1,4})\s*(?P<unit>秒鐘?|分鐘|分|小時|天)後"
)


def _local_timezone():
    try:
        return ZoneInfo(TAIPEI_TIMEZONE)
    except Exception:
        # Windows 若沒有 IANA 資料庫，台北目前仍是固定 UTC+8；名稱另行保存。
        return timezone(timedelta(hours=8), TAIPEI_TIMEZONE)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("時間必須包含明確時區")
    return value.astimezone(timezone.utc)


def _iso_utc(value: datetime) -> str:
    return _as_utc(value).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Reminder:
    id: str
    content: str
    due_at: str
    timezone: str = TAIPEI_TIMEZONE
    status: str = "scheduled"  # scheduled / triggered / cancelled
    created_at: str = ""
    triggered_at: Optional[str] = None
    notification_id: Optional[str] = None
    last_error: Optional[str] = None

    @property
    def due_datetime(self) -> datetime:
        return datetime.fromisoformat(self.due_at)

    @property
    def local_due_at(self) -> str:
        return self.due_datetime.astimezone(_local_timezone()).isoformat(timespec="seconds")


@dataclass(frozen=True)
class ReminderRequest:
    content: str
    due_at: datetime


@dataclass(frozen=True)
class ReminderCommandResult:
    message: str
    reminder: Reminder
    executed: bool

    @property
    def reminder_id(self) -> str:
        return self.reminder.id

    def to_message(self) -> dict:
        return {
            "type": "response",
            "content": self.message,
            "executed": self.executed,
            "reminder_id": self.reminder.id,
            "reminder_status": self.reminder.status,
            "due_at": self.reminder.local_due_at,
        }


class ReminderRequestError(ValueError):
    """提醒時間、內容、指定項目或目前狀態不允許操作。"""


class ReminderStore:
    """獨立 SQLite 連線；認領交易可跨執行緒與程序防止重複觸發。"""

    def __init__(self, db_path: str = ":memory:"):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.db_path, timeout=30, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=5000")
        with self._lock:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    timezone TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    triggered_at TEXT,
                    notification_id TEXT,
                    last_error TEXT,
                    trigger_owner TEXT,
                    trigger_claimed_at TEXT
                )
                """
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_reminder_due ON reminders(status, due_at)"
            )
            self.conn.commit()

    _COLUMNS = (
        "id, content, due_at, timezone, status, created_at, "
        "triggered_at, notification_id, last_error"
    )

    @staticmethod
    def _row(row: tuple) -> Reminder:
        return Reminder(*row)

    def create(self, reminder: Reminder) -> None:
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO reminders (
                    id, content, due_at, timezone, status, created_at,
                    triggered_at, notification_id, last_error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reminder.id, reminder.content, reminder.due_at, reminder.timezone,
                    reminder.status, reminder.created_at or _iso_utc(_utcnow()),
                    reminder.triggered_at, reminder.notification_id, reminder.last_error,
                ),
            )
            self.conn.commit()

    def get(self, reminder_id: str) -> Optional[Reminder]:
        with self._lock:
            row = self.conn.execute(
                f"SELECT {self._COLUMNS} FROM reminders WHERE id = ?", (reminder_id,)
            ).fetchone()
        return self._row(row) if row else None

    def get_by_reference(self, reference: str) -> Reminder:
        reference = reference.strip()
        if not re.fullmatch(r"[0-9a-fA-F-]{8,36}", reference):
            raise ReminderRequestError("提醒編號需為完整編號或至少前 8 碼。")
        with self._lock:
            rows = self.conn.execute(
                f"SELECT {self._COLUMNS} FROM reminders WHERE id = ? OR id LIKE ? LIMIT 2",
                (reference, f"{reference}%"),
            ).fetchall()
        if not rows:
            raise ReminderRequestError("找不到這項提醒，未執行任何操作。")
        if len(rows) > 1:
            raise ReminderRequestError("這個編號對應多項提醒，請提供更完整的編號。")
        return self._row(rows[0])

    def list(self, status: Optional[str] = None) -> list[Reminder]:
        with self._lock:
            if status is None:
                rows = self.conn.execute(
                    f"SELECT {self._COLUMNS} FROM reminders ORDER BY due_at"
                ).fetchall()
            else:
                rows = self.conn.execute(
                    f"SELECT {self._COLUMNS} FROM reminders WHERE status = ? ORDER BY due_at",
                    (status,),
                ).fetchall()
        return [self._row(row) for row in rows]

    def claim_due(self, now: datetime, owner: str) -> list[Reminder]:
        now_text = _iso_utc(now)
        stale_before = _iso_utc(_as_utc(now) - _CLAIM_TIMEOUT)
        with self._lock:
            try:
                # BEGIN IMMEDIATE：交易開始即取得寫入鎖，後來者由 busy handler 正常等待。
                # 不可改回 deferred BEGIN：「先讀後寫」的鎖升級在 WAL 模式下被 SQLite 視為
                # 死鎖升級，會立即回傳 BUSY 且不啟動 busy handler（busy_timeout 無效），
                # 兩個服務併發認領時必有一方直接失敗（database is locked）。
                self.conn.execute("BEGIN IMMEDIATE")
                rows = self.conn.execute(
                    f"""
                    SELECT {self._COLUMNS} FROM reminders
                    WHERE status = 'scheduled' AND due_at <= ?
                      AND (trigger_owner IS NULL OR trigger_claimed_at IS NULL
                           OR trigger_claimed_at <= ?)
                    ORDER BY due_at LIMIT 100
                    """,
                    (now_text, stale_before),
                ).fetchall()
                claimed = []
                for row in rows:
                    cursor = self.conn.execute(
                        """
                        UPDATE reminders SET trigger_owner = ?, trigger_claimed_at = ?
                        WHERE id = ? AND status = 'scheduled'
                          AND (trigger_owner IS NULL OR trigger_claimed_at IS NULL
                               OR trigger_claimed_at <= ?)
                        """,
                        (owner, now_text, row[0], stale_before),
                    )
                    if cursor.rowcount == 1:
                        claimed.append(self._row(row))
                self.conn.commit()
                return claimed
            except Exception:
                self.conn.rollback()
                raise

    def complete_trigger(
        self, reminder_id: str, owner: str, notification_id: str, triggered_at: datetime
    ) -> bool:
        with self._lock:
            cursor = self.conn.execute(
                """
                UPDATE reminders SET status = 'triggered', triggered_at = ?,
                    notification_id = ?, last_error = NULL,
                    trigger_owner = NULL, trigger_claimed_at = NULL
                WHERE id = ? AND status = 'scheduled' AND trigger_owner = ?
                """,
                (_iso_utc(triggered_at), notification_id, reminder_id, owner),
            )
            self.conn.commit()
            return cursor.rowcount == 1

    def release_trigger(self, reminder_id: str, owner: str, error: str) -> bool:
        with self._lock:
            cursor = self.conn.execute(
                """
                UPDATE reminders SET last_error = ?,
                    trigger_owner = NULL, trigger_claimed_at = NULL
                WHERE id = ? AND status = 'scheduled' AND trigger_owner = ?
                """,
                (error, reminder_id, owner),
            )
            self.conn.commit()
            return cursor.rowcount == 1

    def cancel(self, reminder_id: str, now: datetime) -> Reminder:
        now_text = _iso_utc(now)
        stale_before = _iso_utc(_as_utc(now) - _CLAIM_TIMEOUT)
        with self._lock:
            cursor = self.conn.execute(
                """
                UPDATE reminders SET status = 'cancelled',
                    trigger_owner = NULL, trigger_claimed_at = NULL
                WHERE id = ? AND status = 'scheduled'
                  AND (trigger_owner IS NULL OR trigger_claimed_at IS NULL
                       OR trigger_claimed_at <= ?)
                """,
                (reminder_id, stale_before),
            )
            self.conn.commit()
            if cursor.rowcount == 1:
                return self.get(reminder_id)
        current = self.get(reminder_id)
        if current is None:
            raise ReminderRequestError("找不到這項提醒，未執行任何操作。")
        if current.status == "triggered":
            raise ReminderRequestError("這項提醒已觸發，不能取消。")
        if current.status == "cancelled":
            raise ReminderRequestError("這項提醒已取消，不可重複取消。")
        raise ReminderRequestError("這項提醒正在觸發，請稍後查看實際狀態。")

    def next_due_at(self) -> Optional[datetime]:
        with self._lock:
            row = self.conn.execute(
                "SELECT due_at FROM reminders WHERE status = 'scheduled' ORDER BY due_at LIMIT 1"
            ).fetchone()
        return datetime.fromisoformat(row[0]) if row else None

    def close(self) -> None:
        with self._lock:
            self.conn.close()


def _normalized(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(_FULLWIDTH)).strip()


def is_reminder_request(text: str) -> bool:
    normalized = _normalized(text)
    return "提醒我" in normalized or bool(re.match(r"^請?提醒", normalized))


def _adjusted_hour(hour: int, period: Optional[str]) -> int:
    if period in ("下午", "傍晚", "晚上", "夜間") and hour < 12:
        hour += 12
    elif period == "中午" and 1 <= hour <= 5:
        hour += 12
    elif period == "凌晨" and hour == 12:
        hour = 0
    elif period in ("上午", "早上", "清晨") and hour == 12:
        raise ReminderRequestError("上午 12 點不明確，請改用凌晨 0 點或中午 12 點。")
    if hour > 23:
        raise ReminderRequestError("小時需介於 0 到 23，未建立提醒。")
    return hour


def _match_time(match: re.Match, now: datetime) -> datetime:
    values = match.groupdict()
    minute_text = values.get("minute") or values.get("clock_minute")
    minute = 30 if values.get("half") else int(minute_text or 0)
    if minute > 59:
        raise ReminderRequestError("分鐘需介於 0 到 59，未建立提醒。")
    hour = _adjusted_hour(int(values["hour"]), values.get("period"))
    if values.get("year"):
        year, month, date = int(values["year"]), int(values["month"]), int(values["date"])
    else:
        days = {"今天": 0, "今日": 0, "明天": 1, "明日": 1, "後天": 2}[values["day"]]
        local_date = now.astimezone(_local_timezone()).date() + timedelta(days=days)
        year, month, date = local_date.year, local_date.month, local_date.day
    try:
        return datetime(year, month, date, hour, minute, tzinfo=_local_timezone())
    except ValueError as error:
        raise ReminderRequestError("這個日期或時間不存在，未建立提醒。") from error


def parse_reminder_request(text: str, now: Optional[datetime] = None) -> ReminderRequest:
    """只解析有明確時間與內容的本機提醒，其他話語不攔截。"""
    now = _as_utc(now or _utcnow())
    normalized = _normalized(text)
    marker = re.search(r"提醒我[，,：:\s]*", normalized)
    if marker is None:
        raise ReminderRequestError("請提供明確的提醒時間與內容。")
    prefix = normalized[:marker.start()]
    content = normalized[marker.end():].strip(" ，,。：:")
    if not content:
        raise ReminderRequestError(
            "還缺少提醒內容。例如「明天上午 10 點提醒我開會」。"
        )
    if len(content) > 500:
        raise ReminderRequestError("提醒內容請控制在 500 字以內。")

    matches = []
    for pattern in (_DAY_TIME, _DATE_TIME):
        matches.extend((match.start(), match) for match in pattern.finditer(prefix))
    matches.extend((match.start(), match) for match in _RELATIVE_TIME.finditer(prefix))
    if not matches:
        raise ReminderRequestError(
            "還缺少明確時間。例如「明天上午 10 點提醒我開會」或「30 分鐘後提醒我喝水」。"
        )
    if len(matches) > 1:
        raise ReminderRequestError("一次提醒只能指定一個時間，未建立提醒。")

    match = sorted(matches, key=lambda item: item[0])[0][1]
    if match.re is _RELATIVE_TIME:
        amount = int(match.group("amount"))
        if amount <= 0:
            raise ReminderRequestError("相對時間必須大於零，未建立提醒。")
        unit = match.group("unit")
        if unit in ("分", "分鐘"):
            delta = timedelta(minutes=amount)
        elif unit == "小時":
            delta = timedelta(hours=amount)
        elif unit == "天":
            delta = timedelta(days=amount)
        else:
            delta = timedelta(seconds=amount)
        due_at = now + delta
    else:
        due_at = _match_time(match, now)
    if _as_utc(due_at) <= now:
        raise ReminderRequestError("這個時間已經過去，請提供未來時間。")
    return ReminderRequest(content=content, due_at=due_at)


def format_reminder_time(reminder: Reminder) -> str:
    local = reminder.due_datetime.astimezone(_local_timezone())
    return f"{local:%Y-%m-%d %H:%M} {TAIPEI_TIMEZONE}"


class ReminderService:
    """建立、取消與原子觸發本機提醒；通知送達由 NotificationService 負責。"""

    def __init__(
        self,
        store: ReminderStore,
        notifications: NotificationService,
        clock: Optional[Callable[[], datetime]] = None,
    ):
        self.store = store
        self.notifications = notifications
        self.clock = clock or _utcnow

    def now(self) -> datetime:
        return _as_utc(self.clock())

    def create(self, content: str, due_at: datetime) -> Reminder:
        content = content.strip()
        if not content:
            raise ReminderRequestError("提醒內容不可為空。")
        if len(content) > 500:
            raise ReminderRequestError("提醒內容請控制在 500 字以內。")
        due_at = _as_utc(due_at)
        if due_at <= self.now():
            raise ReminderRequestError("這個時間已經過去，請提供未來時間。")
        reminder = Reminder(
            id=str(uuid4()),
            content=content,
            due_at=_iso_utc(due_at),
            created_at=_iso_utc(self.now()),
        )
        self.store.create(reminder)
        return self.store.get(reminder.id)

    def create_from_text(self, text: str) -> Reminder:
        request = parse_reminder_request(text, self.now())
        return self.create(request.content, request.due_at)

    def handle_text(self, text: str) -> Optional[ReminderCommandResult]:
        normalized = _normalized(text)
        cancel_match = re.match(r"^(?:請)?(?:取消|刪除)(?:本機)?提醒\s*(.*)$", normalized)
        if cancel_match:
            reminder = self.cancel(cancel_match.group(1).strip() or None)
            return ReminderCommandResult(
                f"已取消本機提醒：{reminder.content}\n"
                f"原時間：{format_reminder_time(reminder)}。提醒不會觸發。",
                reminder,
                True,
            )
        if not is_reminder_request(normalized):
            return None
        reminder = self.create_from_text(normalized)
        return ReminderCommandResult(
            f"已建立本機提醒：{reminder.content}\n"
            f"時間：{format_reminder_time(reminder)}。\n"
            f"提醒編號：{reminder.id[:8]}。\n"
            "到點後會送到 PIS 對話泡泡；離線時會保存，重連後補送。",
            reminder,
            True,
        )

    def cancel(self, reference: Optional[str] = None) -> Reminder:
        if reference:
            reminder = self.store.get_by_reference(reference)
        else:
            scheduled = self.store.list("scheduled")
            if not scheduled:
                raise ReminderRequestError("沒有待觸發的提醒，未執行任何操作。")
            if len(scheduled) > 1:
                choices = "\n".join(
                    f"{item.id[:8]}：{format_reminder_time(item)} {item.content}"
                    for item in scheduled
                )
                raise ReminderRequestError(
                    "有多項待觸發提醒，請使用「取消提醒 編號前 8 碼」指定：\n" + choices
                )
            reminder = scheduled[0]
        return self.store.cancel(reminder.id, self.now())

    @staticmethod
    def _notification(reminder: Reminder) -> NotificationRecord:
        notification_id = str(uuid5(NAMESPACE_URL, f"pis:reminder:{reminder.id}"))
        local_time = format_reminder_time(reminder)
        return NotificationRecord(
            notification_id=notification_id,
            event_id=f"reminder:{reminder.id}",
            event_type="reminder",
            title="⏰ 本機提醒",
            message=(
                f"設定的時間到了。\n內容：{reminder.content}\n時間：{local_time}\n"
                "這是 PIS 本機提醒，未連接外部日曆。"
            ),
            priority="normal",
            category="important_info",
            needs_response=False,
            evidence=[reminder.content, local_time, reminder.id],
            reminder_id=reminder.id,
        )

    def trigger_due(self, now: Optional[datetime] = None) -> list[Reminder]:
        now = _as_utc(now or self.now())
        owner = str(uuid4())
        claimed = self.store.claim_due(now, owner)
        triggered = []
        for index, reminder in enumerate(claimed):
            notification = self._notification(reminder)
            try:
                # 固定通知 ID 讓程序在建立後、標記前崩潰時也能安全恢復。
                self.notifications.store.create_notification(notification)
                if self.store.complete_trigger(
                    reminder.id, owner, notification.notification_id, now
                ):
                    triggered.append(self.store.get(reminder.id))
            except Exception as error:
                self.store.release_trigger(reminder.id, owner, str(error))
                for remaining in claimed[index + 1:]:
                    self.store.release_trigger(remaining.id, owner, "前一項提醒觸發失敗，尚未處理")
                raise
        return triggered


class ReminderScheduler:
    """後端生命週期內的輕量排程器；新增提醒時可立即喚醒。"""

    def __init__(
        self,
        reminders: ReminderService,
        on_notification: Optional[Callable[[], Awaitable[None]]] = None,
        poll_interval: float = 0.25,
    ):
        self.reminders = reminders
        self.on_notification = on_notification
        self.poll_interval = max(0.05, poll_interval)
        self._task: Optional[asyncio.Task] = None
        self._wake: Optional[asyncio.Event] = None

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._wake = asyncio.Event()
        self._task = asyncio.create_task(self._run(), name="pis-reminder-scheduler")

    async def notify_changed(self) -> None:
        if self._wake is not None:
            self._wake.set()

    async def _run(self) -> None:
        assert self._wake is not None
        while True:
            try:
                triggered = await asyncio.to_thread(self.reminders.trigger_due)
                if triggered and self.on_notification is not None:
                    await self.on_notification()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("[Reminder] 提醒觸發失敗；將保留並重試")
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=self.poll_interval)
                self._wake.clear()
            except TimeoutError:
                pass

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self._wake = None
