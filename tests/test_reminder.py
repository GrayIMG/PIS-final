"""本機提醒的時間解析、持久化、原子觸發與真實送達測試。"""

import asyncio
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import WebSocketDisconnect

sys.path.insert(0, "src")

from pis.core.event import EventStore
from pis.core.interaction import DecisionStore
from pis.core.pipeline import EventPipeline
from pis.core.prompts import PromptModuleLoader
from pis.core.reminder import (
    ReminderRequestError,
    ReminderScheduler,
    ReminderService,
    ReminderStore,
    format_reminder_time,
)
from pis.services.pusher import NotificationService
from pis.ui.chat import websocket_chat


NOW = datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)  # 台北 10:00


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "reminders.db")


@pytest.fixture
def services(db_path):
    decision_store = DecisionStore(db_path)
    reminder_store = ReminderStore(db_path)
    notifications = NotificationService(decision_store)
    reminders = ReminderService(reminder_store, notifications, clock=lambda: NOW)
    yield reminders, notifications
    reminder_store.close()
    decision_store.close()


def test_create_tomorrow_uses_explicit_taipei_timezone(services):
    reminders, _ = services
    result = reminders.handle_text("明天上午 10 點提醒我開會")
    assert result is not None and result.executed
    reminder = reminders.store.get(result.reminder_id)
    assert reminder.content == "開會"
    assert reminder.timezone == "Asia/Taipei"
    assert reminder.due_at == "2026-12-09T02:00:00+00:00"
    assert format_reminder_time(reminder) == "2026-12-09 10:00 Asia/Taipei"
    assert result.to_message()["due_at"] == "2026-12-09T10:00:00+08:00"
    assert result.to_message()["reminder_status"] == "scheduled"


def test_create_supports_date_time_and_relative_seconds(services):
    reminders, _ = services
    absolute = reminders.create_from_text("2026-12-09 18:30 提醒我準備晚餐")
    assert absolute.due_at == "2026-12-09T10:30:00+00:00"
    relative = reminders.create_from_text("30 秒後提醒我喝水")
    assert relative.due_at == "2026-12-08T02:00:30+00:00"


def test_ambiguous_or_incomplete_time_is_never_guessed(services):
    reminders, _ = services
    for text in ("提醒我開會", "明天提醒我開會", "明天上午 10 點提醒我"):
        with pytest.raises(ReminderRequestError):
            reminders.handle_text(text)
    assert reminders.store.list() == []
    assert reminders.handle_text("今天過得如何") is None


def test_past_time_is_rejected(services):
    reminders, _ = services
    with pytest.raises(ReminderRequestError, match="已經過去"):
        reminders.create_from_text("2026-12-07 10:00 提醒我開會")


def test_sqlite_reopen_preserves_reminder(db_path):
    first = ReminderService(
        ReminderStore(db_path), NotificationService(DecisionStore(db_path)), clock=lambda: NOW
    )
    created = first.create_from_text("明天上午 10 點提醒我開會")
    first.store.close()
    first.notifications.store.close()

    second = ReminderService(
        ReminderStore(db_path), NotificationService(DecisionStore(db_path)), clock=lambda: NOW
    )
    restored = second.store.get(created.id)
    assert restored is not None
    assert restored.content == "開會"
    assert restored.status == "scheduled"
    assert restored.due_at == created.due_at
    second.store.close()
    second.notifications.store.close()


def test_only_one_service_can_trigger_due_reminder(services, db_path):
    reminders, _ = services
    created = reminders.create("開會", NOW + timedelta(seconds=1))
    other_store = ReminderStore(db_path)
    other_decisions = DecisionStore(db_path)
    other = ReminderService(
        other_store, NotificationService(other_decisions), clock=lambda: NOW
    )
    first = reminders.trigger_due(NOW + timedelta(seconds=2))
    second = other.trigger_due(NOW + timedelta(seconds=2))
    assert [item.id for item in first] == [created.id]
    assert second == []
    assert len(reminders.notifications.store.list_notifications(("pending",))) == 1
    assert reminders.trigger_due(NOW + timedelta(seconds=3)) == []
    other_store.close()
    other_decisions.close()


def test_concurrent_services_do_not_duplicate_trigger_or_notification(services, db_path):
    reminders, _ = services
    created = reminders.create("開會", NOW + timedelta(seconds=1))
    other_store = ReminderStore(db_path)
    other_decisions = DecisionStore(db_path)
    other = ReminderService(
        other_store, NotificationService(other_decisions), clock=lambda: NOW
    )
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(
            lambda service: service.trigger_due(NOW + timedelta(seconds=2)),
            (reminders, other),
        ))
    assert sum(len(result) for result in results) == 1
    assert sum(result[0].id == created.id for result in results if result) == 1
    assert len(reminders.notifications.store.list_notifications(("pending",))) == 1
    other_store.close()
    other_decisions.close()


def test_triggered_offline_is_pending_then_reconnect_delivers_once(services):
    reminders, notifications = services
    created = reminders.create("喝水", NOW + timedelta(seconds=1))
    triggered = reminders.trigger_due(NOW + timedelta(seconds=2))
    assert triggered[0].status == "triggered"
    assert triggered[0].triggered_at is not None
    notification_id = triggered[0].notification_id
    pending = notifications.store.get_notification(notification_id)
    assert pending is not None and pending.status == "pending"
    assert pending.delivered_at is None

    deliveries = []
    notifications.flush(deliveries.append)
    notifications.flush(deliveries.append)
    delivered = notifications.store.get_notification(notification_id)
    assert len(deliveries) == 1
    assert delivered.status == "delivered"
    assert delivered.to_message()["reminder_id"] == created.id
    assert "Asia/Taipei" in delivered.message
    assert "未連接外部日曆" in delivered.message


def test_delivery_failure_is_not_reported_as_delivered(services):
    reminders, notifications = services
    reminders.create("喝水", NOW + timedelta(seconds=1))
    triggered = reminders.trigger_due(NOW + timedelta(seconds=2))[0]
    notifications.flush(lambda _: False)
    record = notifications.store.get_notification(triggered.notification_id)
    assert reminders.store.get(record.reminder_id).status == "triggered"
    assert record.status == "pending"
    assert record.delivered_at is None
    assert "拒絕" in record.delivery_error


def test_notification_failure_releases_trigger_for_retry(services, monkeypatch):
    reminders, notifications = services
    created = reminders.create("開會", NOW + timedelta(seconds=1))

    def fail(_):
        raise RuntimeError("隔離測試：通知儲存失敗")

    monkeypatch.setattr(notifications.store, "create_notification", fail)
    with pytest.raises(RuntimeError, match="通知儲存失敗"):
        reminders.trigger_due(NOW + timedelta(seconds=2))
    reminder = reminders.store.get(created.id)
    assert reminder.status == "scheduled"
    assert reminder.notification_id is None
    assert "通知儲存失敗" in reminder.last_error
    monkeypatch.undo()
    assert len(reminders.trigger_due(NOW + timedelta(seconds=2))) == 1
    assert len(notifications.store.list_notifications(("pending",))) == 1


def test_recovery_after_notification_write_does_not_duplicate(services, monkeypatch):
    reminders, notifications = services
    created = reminders.create("開會", NOW + timedelta(seconds=1))

    def interrupted(*_):
        raise RuntimeError("隔離測試：通知寫入後程序中斷")

    monkeypatch.setattr(reminders.store, "complete_trigger", interrupted)
    with pytest.raises(RuntimeError, match="程序中斷"):
        reminders.trigger_due(NOW + timedelta(seconds=2))
    pending = notifications.store.list_notifications(("pending",))
    assert len(pending) == 1
    original_notification_id = pending[0].notification_id
    assert reminders.store.get(created.id).status == "scheduled"
    monkeypatch.undo()

    recovered = reminders.trigger_due(NOW + timedelta(seconds=2))
    assert len(recovered) == 1
    assert recovered[0].notification_id == original_notification_id
    assert len(notifications.store.list_notifications(("pending",))) == 1


def test_cancel_prevents_trigger_and_terminal_states_are_explicit(services):
    reminders, _ = services
    created = reminders.create("開會", NOW + timedelta(seconds=1))
    cancelled = reminders.cancel(created.id[:8])
    assert cancelled.status == "cancelled"
    assert reminders.trigger_due(NOW + timedelta(seconds=2)) == []
    with pytest.raises(ReminderRequestError, match="已取消"):
        reminders.cancel(created.id)
    with pytest.raises(ReminderRequestError, match="找不到"):
        reminders.cancel(str(uuid4()))

    another = reminders.create("喝水", NOW + timedelta(seconds=1))
    reminders.trigger_due(NOW + timedelta(seconds=2))
    with pytest.raises(ReminderRequestError, match="已觸發"):
        reminders.cancel(another.id)


def test_cancel_text_without_id_only_acts_when_unambiguous(services):
    reminders, _ = services
    first = reminders.create("開會", NOW + timedelta(hours=1))
    reminders.create("喝水", NOW + timedelta(hours=2))
    with pytest.raises(ReminderRequestError, match="多項"):
        reminders.handle_text("取消提醒")
    result = reminders.handle_text(f"取消提醒 {first.id[:8]}")
    assert result.executed and result.to_message()["reminder_status"] == "cancelled"


def test_scheduler_wakes_for_new_reminder_and_stops_cleanly(services):
    reminders, _ = services
    created = reminders.create("開會", NOW + timedelta(seconds=1))
    reminders.clock = lambda: NOW + timedelta(seconds=2)
    flush_count = 0

    async def scenario():
        nonlocal flush_count

        async def flush():
            nonlocal flush_count
            flush_count += 1

        scheduler = ReminderScheduler(reminders, on_notification=flush, poll_interval=60)
        await scheduler.start()
        await scheduler.notify_changed()
        await asyncio.sleep(0.05)
        assert flush_count == 1
        await scheduler.stop()
        assert scheduler._task is None or scheduler._task.done()

    asyncio.run(scenario())
    assert reminders.store.get(created.id).status == "triggered"


class FakeWebSocket:
    def __init__(self, text):
        self.text = text
        self.sent = []
        self.accepted = False
        self.closed = False

    async def accept(self):
        self.accepted = True

    async def send_json(self, message):
        self.sent.append(message)

    async def receive_text(self):
        if self.text is None:
            raise WebSocketDisconnect()
        text, self.text = self.text, None
        return text

    async def close(self):
        self.closed = True


@pytest.mark.asyncio
async def test_chat_creates_local_reminder_without_calling_llm(services):
    reminders, notifications = services
    llm = MagicMock()
    pipeline = EventPipeline(EventStore(":memory:"), PromptModuleLoader(), llm_connector=llm)
    websocket = FakeWebSocket(json.dumps({
        "type": "message", "content": "明天上午 10 點提醒我開會",
    }))
    await websocket_chat(websocket, pipeline, notifications, reminders=reminders)
    response = next(message for message in websocket.sent if "reminder_id" in message)
    assert response["executed"] is True
    assert response["reminder_status"] == "scheduled"
    llm.send.assert_not_called()


@pytest.mark.asyncio
async def test_chat_reports_invalid_reminder_without_calling_llm(services):
    reminders, notifications = services
    llm = MagicMock()
    pipeline = EventPipeline(EventStore(":memory:"), PromptModuleLoader(), llm_connector=llm)
    websocket = FakeWebSocket(json.dumps({
        "type": "message", "content": "明天提醒我開會",
    }))
    await websocket_chat(websocket, pipeline, notifications, reminders=reminders)
    response = websocket.sent[-1]
    assert response["executed"] is False
    assert "明天上午 10 點提醒我開會" in response["content"]
    llm.send.assert_not_called()
