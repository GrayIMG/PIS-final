"""持久待辦、通知送達與不可偽造的決策執行測試。"""

import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, "src")

from pis.core.event import Event, EventStore
from pis.core.interaction import (
    ActionResult,
    DecisionError,
    DecisionService,
    DecisionStore,
)
from pis.core.pipeline import EventPipeline
from pis.core.prompts import PromptModuleLoader
from pis.services.pusher import NotificationService
from pis.ui.chat import create_app, websocket_chat


def make_pipeline(path: str, llm=None) -> EventPipeline:
    loader = PromptModuleLoader()
    loader.load_all()
    return EventPipeline(EventStore(path), loader, llm_connector=llm)


def close_pipeline(pipeline: EventPipeline) -> None:
    pipeline.pending_store.close()
    pipeline.capsule_store.close()
    pipeline.event_store.close()


def daily_event(content="走到客廳") -> Event:
    return Event.create("gps", content, event_type="daily")


def decision_stage(pipeline: EventPipeline, content="點珍珠奶茶"):
    return pipeline.process_event(Event.create("keyboard", content, event_type="delivery"))


def test_daily_pending_survives_reopen(tmp_path):
    path = str(tmp_path / "interaction.db")
    first = make_pipeline(path)
    event = daily_event()
    assert first.process_event(event).error == "deferred"
    assert first.pending_store.count() == 1
    close_pipeline(first)

    second = make_pipeline(path)
    try:
        assert [item.id for item in second.get_pending_events()] == [event.id]
        stage = second.process_pending(event.id)
        assert stage.capsule is not None
        assert second.pending_store.count() == 0
        assert second.capsule_store.count() == 1
        assert second.process_all_pending() == []
        assert second.capsule_store.count() == 1
    finally:
        close_pipeline(second)


def test_failed_pending_processing_keeps_event_and_error(tmp_path):
    path = str(tmp_path / "interaction.db")
    pipeline = make_pipeline(path)
    event = daily_event()
    pipeline.process_event(event)
    pipeline.capsule_store.add = MagicMock(side_effect=RuntimeError("測試寫入失敗"))
    stage = pipeline.process_pending(event.id)
    assert "capsule_error" in stage.error
    assert pipeline.pending_store.count() == 1
    row = pipeline.pending_store.conn.execute(
        "SELECT attempts, last_error FROM pending_events WHERE event_id = ?", (event.id,)
    ).fetchone()
    assert row[0] == 1
    assert "測試寫入失敗" in row[1]
    close_pipeline(pipeline)


def test_resting_and_held_notifications_survive_reopen(tmp_path):
    path = str(tmp_path / "interaction.db")
    store = DecisionStore(path)
    service = NotificationService(store)
    store.set_resting(True)
    store.close()
    restored = DecisionStore(path)
    assert restored.is_resting()

    pipeline = make_pipeline(path)
    stage = pipeline.process_event(Event.create("calendar", "明天上午十點會議", event_type="schedule"))
    service = NotificationService(restored)
    sent = []
    record = service.process(stage, sender=sent.append)
    assert record.status == "held"
    assert sent == []
    assert record.delivered_at is None
    assert service.end_rest() == 1
    service.flush(sent.append)
    assert len(sent) == 1
    delivered = restored.get_notification(record.notification_id)
    assert delivered.status == "delivered"
    assert delivered.delivered_at is not None
    restored.close()
    close_pipeline(pipeline)


def test_delivery_success_failure_and_no_redelivery(tmp_path):
    store = DecisionStore(str(tmp_path / "interaction.db"))
    pipeline = make_pipeline(store.db_path)
    stage = decision_stage(pipeline)
    service = NotificationService(store)

    def fail_sender(record):
        raise RuntimeError("接收端離線")

    failed = service.process(stage, sender=fail_sender)
    assert failed.status == "pending"
    assert failed.delivered_at is None
    assert "接收端離線" in failed.delivery_error

    sent = []
    delivered = service.process(stage, sender=sent.append)
    assert delivered.status == "delivered"
    assert delivered.delivery_error is None
    first_delivery_time = delivered.delivered_at
    assert len(sent) == 1
    service.process(stage, sender=sent.append)
    service.flush(sent.append)
    assert len(sent) == 1
    assert store.get_notification(delivered.notification_id).delivered_at == first_delivery_time
    store.close()
    close_pipeline(pipeline)


def test_start_rest_processes_pending_and_end_releases(tmp_path):
    path = str(tmp_path / "interaction.db")
    pipeline = make_pipeline(path)
    event = daily_event()
    pipeline.process_event(event)
    store = DecisionStore(path)
    service = NotificationService(store)
    # 讓待整理事件在實際管道中成為可追溯的行程資訊。
    pipeline.classifier.classify = MagicMock(return_value=MagicMock(
        event_type="schedule", urgency="deferred", confidence=0.9, reason="測試"
    ))
    records = service.start_rest(pipeline)
    assert store.is_resting()
    assert pipeline.pending_store.count() == 0
    assert [record.status for record in records] == ["held"]
    sent = []
    service.flush(sent.append)
    assert sent == []
    service.end_rest()
    service.flush(sent.append)
    assert len(sent) == 1
    store.close()
    close_pipeline(pipeline)


def test_confirmation_without_executor_is_unavailable(tmp_path):
    store = DecisionStore(str(tmp_path / "interaction.db"))
    pipeline = make_pipeline(store.db_path)
    service = NotificationService(store)
    record = service.process(decision_stage(pipeline))
    result = service.decisions.respond(record.decision_id, "要")
    assert result.decision.status == "unavailable"
    assert result.executed is False
    assert "尚未接通" in result.message
    assert "已下單" not in result.message
    with pytest.raises(DecisionError):
        service.decisions.respond(record.decision_id, "要")
    store.close()
    close_pipeline(pipeline)


def test_only_real_success_completes_and_saves_reference(tmp_path):
    store = DecisionStore(str(tmp_path / "interaction.db"))
    pipeline = make_pipeline(store.db_path)
    service = NotificationService(store, decisions=DecisionService(store, {
        "delivery_order": lambda decision, response: ActionResult(
            True, "外送平台已接受訂單", "order-123"
        )
    }))
    record = service.process(decision_stage(pipeline))
    result = service.decisions.respond(record.decision_id, "確認外送")
    assert result.decision.status == "completed"
    assert result.executed
    assert result.decision.external_reference == "order-123"
    store.close()
    close_pipeline(pipeline)


@pytest.mark.parametrize("outcome", ["failed", "exception", "wrong_type", "missing_reference"])
def test_failed_executor_never_reports_completed(tmp_path, outcome):
    store = DecisionStore(str(tmp_path / "interaction.db"))
    pipeline = make_pipeline(store.db_path)

    def executor(decision, response):
        if outcome == "failed":
            return ActionResult(False, "平台拒絕訂單")
        if outcome == "exception":
            raise RuntimeError("平台離線")
        if outcome == "missing_reference":
            return ActionResult(True, "平台聲稱完成，但沒有憑證")
        return {"success": True}

    service = NotificationService(store, decisions=DecisionService(store, {
        "delivery_order": executor
    }))
    record = service.process(decision_stage(pipeline))
    result = service.decisions.respond(record.decision_id, "要")
    assert result.decision.status == "failed"
    assert not result.executed
    store.close()
    close_pipeline(pipeline)


@pytest.mark.parametrize("response,status", [
    ("取消外送", "rejected"),
    ("稍後確認", "postponed"),
])
def test_reject_and_postpone_do_not_execute(tmp_path, response, status):
    store = DecisionStore(str(tmp_path / "interaction.db"))
    pipeline = make_pipeline(store.db_path)
    executor = MagicMock()
    service = NotificationService(store, decisions=DecisionService(store, {
        "delivery_order": executor
    }))
    record = service.process(decision_stage(pipeline))
    result = service.decisions.respond(record.decision_id, response)
    assert result.decision.status == status
    assert not result.executed
    executor.assert_not_called()
    store.close()
    close_pipeline(pipeline)


def test_two_services_cannot_execute_same_decision_twice(tmp_path):
    path = str(tmp_path / "interaction.db")
    setup_store = DecisionStore(path)
    pipeline = make_pipeline(path)
    record = NotificationService(setup_store).process(decision_stage(pipeline))
    setup_store.close()
    calls = []

    def executor(decision, response):
        calls.append(decision.id)
        time.sleep(0.05)
        return ActionResult(True, "真實執行一次", "only-once")

    first = DecisionService(DecisionStore(path), {"delivery_order": executor})
    second = DecisionService(DecisionStore(path), {"delivery_order": executor})
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(service.respond, record.decision_id, "要") for service in (first, second)]
        results = []
        for future in futures:
            try:
                results.append(future.result().decision.status)
            except DecisionError as error:
                results.append(str(error))
    assert results.count("completed") == 1
    assert len(calls) == 1
    first.store.close()
    second.store.close()
    close_pipeline(pipeline)


def test_chat_decision_reports_unavailable_and_marks_only_sent(tmp_path):
    path = str(tmp_path / "interaction.db")
    pipeline = make_pipeline(path)
    store = DecisionStore(path)
    service = NotificationService(store)
    client = TestClient(create_app(pipeline, service))
    with client.websocket_connect("/chat") as websocket:
        assert websocket.receive_json()["type"] == "system"
        websocket.send_json({"type": "message", "content": "點珍珠奶茶"})
        assert websocket.receive_json()["type"] == "response"
        notification = websocket.receive_json()
        assert notification["type"] == "options"
        assert notification["decision_id"]
        # 接收端取得訊息與背景執行緒完成 SQLite 寫入之間有極短時間差。
        deadline = time.monotonic() + 2
        record = store.get_notification(notification["notification_id"])
        while record.status != "delivered" and time.monotonic() < deadline:
            time.sleep(0.01)
            record = store.get_notification(notification["notification_id"])
        assert record.status == "delivered"
        assert record.delivered_at
        websocket.send_json({
            "type": "option",
            "decision_id": notification["decision_id"],
            "value": "要",
        })
        answer = websocket.receive_json()
        assert answer["decision_status"] == "unavailable"
        assert answer["executed"] is False
        assert "已下單" not in answer["content"]
        websocket.send_json({
            "type": "option",
            "decision_id": notification["decision_id"],
            "value": "要",
        })
        duplicate = websocket.receive_json()
        assert "不可重複執行" in duplicate["content"]
    store.close()
    close_pipeline(pipeline)


@pytest.mark.asyncio
async def test_chat_send_failure_leaves_notification_pending(tmp_path):
    store = DecisionStore(str(tmp_path / "interaction.db"))
    pipeline = make_pipeline(store.db_path)
    service = NotificationService(store)
    record = service.process(decision_stage(pipeline))
    websocket = MagicMock()

    async def disconnected(message):
        raise RuntimeError("連線中斷")

    websocket.send_json = disconnected
    from pis.ui.chat import _deliver_notification
    assert not await _deliver_notification(websocket, service, record)
    saved = store.get_notification(record.notification_id)
    assert saved.status == "pending"
    assert "連線中斷" in saved.delivery_error
    store.close()
    close_pipeline(pipeline)



def test_two_stores_create_only_one_notification_and_decision(tmp_path):
    path = str(tmp_path / "interaction.db")
    pipeline = make_pipeline(path)
    stage = decision_stage(pipeline)
    first = DecisionStore(path)
    second = DecisionStore(path)
    services = [NotificationService(first), NotificationService(second)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        records = list(pool.map(lambda service: service.process(stage), services))
    assert len({record.notification_id for record in records}) == 1
    assert len({record.decision_id for record in records}) == 1
    assert len(first.list_notifications(("pending", "held", "delivered"))) == 1
    count = first.conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
    assert count == 1
    first.close()
    second.close()
    close_pipeline(pipeline)



def test_concurrent_services_actually_send_only_once(tmp_path):
    """不同 store 同時送同一通知，也只能有一個 sender 取得送達權。"""
    import threading

    path = str(tmp_path / "interaction.db")
    pipeline = make_pipeline(path)
    stage = decision_stage(pipeline)
    services = [NotificationService(DecisionStore(path)) for _ in range(2)]
    first_sender_started = threading.Event()
    release_sender = threading.Event()
    sender_calls = []

    def slow_sender(record):
        sender_calls.append(record.notification_id)
        first_sender_started.set()
        assert release_sender.wait(timeout=2), "測試必須釋放通知 sender"
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(services[0].process, stage, slow_sender)
        assert first_sender_started.wait(timeout=2)
        second = pool.submit(services[1].process, stage, slow_sender)
        time.sleep(0.1)
        release_sender.set()
        records = [first.result(timeout=3), second.result(timeout=3)]

    assert len(sender_calls) == 1, "兩個服務不得同時呼叫 sender 重複送出"
    saved = services[0].store.get_notification(records[0].notification_id)
    assert saved.status == "delivered"
    assert saved.delivered_at is not None
    delivery_claim = services[0].store.conn.execute(
        "SELECT delivery_owner, delivery_claimed_at FROM notifications WHERE id = ?",
        (saved.notification_id,),
    ).fetchone()
    assert delivery_claim == (None, None)
    for service in services:
        service.store.close()
    close_pipeline(pipeline)


def test_existing_pending_is_also_suppressed_when_rest_starts(tmp_path):
    path = str(tmp_path / "interaction.db")
    pipeline = make_pipeline(path)
    stage = pipeline.process_event(
        Event.create("calendar", "明天上午十點會議", event_type="schedule")
    )
    store = DecisionStore(path)
    service = NotificationService(store)
    record = service.process(stage)
    assert record.status == "pending"
    store.set_resting(True)
    sent = []
    suppressed = service.process(stage, sender=sent.append)
    assert sent == []
    assert suppressed.status == "pending"
    assert suppressed.delivered_at is None
    service.end_rest()
    service.flush(sent.append)
    assert len(sent) == 1
    store.close()
    close_pipeline(pipeline)



def test_cli_output_failure_does_not_mark_delivered(tmp_path, monkeypatch):
    from pis.cli import _print_notification

    path = str(tmp_path / "interaction.db")
    pipeline = make_pipeline(path)
    store = DecisionStore(path)
    service = NotificationService(store)
    stage = decision_stage(pipeline)
    record = service.process(stage)
    monkeypatch.setattr("builtins.print", MagicMock(side_effect=OSError("輸出管道中斷")))
    assert _print_notification(record) is False
    saved = service.process(stage, sender=_print_notification)
    assert saved.status == "pending"
    assert saved.delivered_at is None
    assert saved.delivery_error
    store.close()
    close_pipeline(pipeline)


def test_chat_typed_yes_resolves_decision_without_creating_new_event(tmp_path):
    path = str(tmp_path / "interaction.db")
    pipeline = make_pipeline(path)
    store = DecisionStore(path)
    service = NotificationService(store)
    record = service.process(decision_stage(pipeline), sender=lambda item: True)
    assert record.status == "delivered"
    event_count = pipeline.event_store.count()

    client = TestClient(create_app(pipeline, service))
    with client.websocket_connect("/chat") as websocket:
        assert websocket.receive_json()["type"] == "system"
        websocket.send_json({"type": "message", "content": "要"})
        answer = websocket.receive_json()

    assert answer["decision_id"] == record.decision_id
    assert answer["decision_status"] == "unavailable"
    assert answer["executed"] is False
    assert pipeline.event_store.count() == event_count, "確認決策不得再產生日常事件"
    store.close()
    close_pipeline(pipeline)


def test_cli_respond_prints_real_decision_result(tmp_path, monkeypatch, capsys):
    from pis.cli import main

    path = str(tmp_path / "interaction.db")
    pipeline = make_pipeline(path)
    store = DecisionStore(path)
    service = NotificationService(store)
    record = service.process(decision_stage(pipeline), sender=lambda item: True)
    monkeypatch.setenv("PIS_DB_PATH", path)
    monkeypatch.setattr(sys, "argv", [
        "pis", "respond", "--decision-id", record.decision_id, "--response", "要",
    ])

    main()
    output = capsys.readouterr().out
    assert "尚未接通" in output
    assert "決策狀態：unavailable" in output
    assert "外部操作已執行：否" in output
    assert store.get_decision(record.decision_id).status == "unavailable"

    with pytest.raises(SystemExit) as duplicate:
        main()
    assert duplicate.value.code == 1
    assert "不可重複執行" in capsys.readouterr().out
    store.close()
    close_pipeline(pipeline)


def test_every_websocket_reconnection_flushes_pending_notifications(tmp_path):
    """每次全新 WebSocket 連線都會補送 pending，而非只限第一次連線。"""
    path = str(tmp_path / "interaction.db")
    pipeline = make_pipeline(path)
    store = DecisionStore(path)
    service = NotificationService(store)
    client = TestClient(create_app(pipeline, service))

    with client.websocket_connect("/chat") as first:
        assert first.receive_json()["type"] == "system"

    # 關閉首次連線後才留下通知，避免首次連線已把同一通知取走。
    record = service.process(decision_stage(pipeline))
    assert record.status == "pending"
    with client.websocket_connect("/chat") as reconnected:
        assert reconnected.receive_json()["type"] == "system"
        notification = reconnected.receive_json()
        assert notification["type"] == "options"
        assert notification["notification_id"] == record.notification_id
        assert notification["decision_id"] == record.decision_id
        deadline = time.monotonic() + 2
        saved = store.get_notification(record.notification_id)
        while saved.status != "delivered" and time.monotonic() < deadline:
            time.sleep(0.01)
            saved = store.get_notification(record.notification_id)
        assert saved.status == "delivered"
        assert saved.delivered_at is not None

    store.close()
    close_pipeline(pipeline)
