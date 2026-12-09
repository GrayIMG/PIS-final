"""PIS 純聊天窗口：一般 LLM 回覆、通知送達與真實決策狀態。"""

import asyncio
import functools
import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Any, Optional

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from starlette.routing import WebSocketRoute

from pis.core.event import Event
from pis.core.interaction import DecisionError, NotificationRecord
from pis.core.pipeline import EventPipeline, PipelineStage
from pis.core.profile import ProfileStore
from pis.core.reminder import ReminderRequestError, ReminderScheduler, ReminderService
from pis.services.pusher import NotificationService

logger = logging.getLogger(__name__)

_DYNAMIC_OPTIONS = {
    "schedule": ["確認行程", "取消行程"],
    "delivery": ["下單", "取消"],
    "emergency": ["聯繫緊急連絡人", "忽略"],
    "purchase": ["確認購買", "取消購買"],
    "travel": ["確認出行", "取消出行"],
    "fall": ["立即求助", "忽略"],
    "daily": ["處理", "稍後"],
    "conversation": ["確認", "取消"],
}
_DEFAULT_OPTIONS = ["處理", "稍後"]


class ChatConnectionHub:
    """序列化同一連線的寫入，讓背景提醒與聊天回覆不會交錯。"""

    def __init__(self) -> None:
        self._locks: dict[WebSocket, asyncio.Lock] = {}

    def register(self, websocket: WebSocket) -> None:
        self._locks[websocket] = asyncio.Lock()

    def unregister(self, websocket: WebSocket) -> None:
        self._locks.pop(websocket, None)

    async def send(self, websocket: WebSocket, message: dict[str, Any]) -> None:
        lock = self._locks.get(websocket)
        if lock is None:
            raise RuntimeError("PIS 對話連線已關閉")
        async with lock:
            if websocket not in self._locks:
                raise RuntimeError("PIS 對話連線已關閉")
            await websocket.send_json(message)

    async def flush_one(
        self, websocket: WebSocket, notifications: NotificationService
    ) -> None:
        lock = self._locks.get(websocket)
        if lock is None:
            return
        async with lock:
            if websocket in self._locks:
                await _flush_notifications(websocket, notifications)

    async def flush(self, notifications: NotificationService) -> None:
        for websocket in list(self._locks):
            await self.flush_one(websocket, notifications)


def _get_options_by_event_type(event_type: str) -> list[str]:
    return _DYNAMIC_OPTIONS.get(event_type, _DEFAULT_OPTIONS)


def _generate_response(stage: PipelineStage) -> dict[str, Any]:
    """保留舊式純對話回覆；有決策的通知另外帶 decision_id。"""
    if stage.error and stage.error != "deferred":
        return {"type": "response", "content": f"⚠️ 系統發生錯誤：{stage.error}"}
    if stage.deferred:
        event_type = stage.classification.event_type if stage.classification else "daily"
        return {
            "type": "options",
            "content": "您輸入的內容已記錄。選擇選項以處理。",
            "options": _get_options_by_event_type(event_type),
        }
    if (
        stage.classification is not None
        and stage.classification.event_type == "conversation"
        and stage.classification.confidence < 0.7
        and not stage.llm_response
    ):
        return {
            "type": "inquiry",
            "content": "我聽懂了部分內容，但不確定您的意思。請確認以下事項：",
            "options": _get_options_by_event_type("conversation"),
        }
    if stage.llm_response:
        return {"type": "response", "content": stage.llm_response}
    if stage.llm_error:
        return {
            "type": "system",
            "content": "PIS 的大腦目前離線中（LLM 無法連接或逾時）。您的訊息已記錄，請稍後再試。",
        }
    return {"type": "response", "content": stage.event.content}


async def _deliver_notification(
    websocket: WebSocket,
    notifications: NotificationService,
    record: NotificationRecord,
) -> bool:
    """await send_json 成功後才標記 delivered；失敗保留 pending。"""
    if record.status != "pending":
        return False
    if notifications.pusher.policy.crisis_mode == "quiet":
        return False
    if notifications.store.is_resting() and record.priority != "critical":
        return False
    claim_token = await asyncio.to_thread(
        notifications.store.claim_notification_delivery, record.notification_id
    )
    if claim_token is None:
        return False
    record = await asyncio.to_thread(
        notifications.store.get_notification, record.notification_id
    )
    if notifications.store.is_resting() and record.priority != "critical":
        await asyncio.to_thread(
            notifications.store.release_delivery_claim,
            record.notification_id,
            claim_token,
        )
        return False
    try:
        await websocket.send_json(record.to_message())
    except Exception as error:
        await asyncio.to_thread(
            notifications.store.mark_delivery_failed,
            record.notification_id,
            str(error),
            claim_token,
        )
        return False
    return await asyncio.to_thread(
        notifications.store.mark_notification_delivered,
        record.notification_id,
        claim_token,
    )


async def _flush_notifications(websocket: WebSocket, notifications: NotificationService) -> None:
    pending = await asyncio.to_thread(
        notifications.store.list_notifications, ("pending",)
    )
    for record in pending:
        await _deliver_notification(websocket, notifications, record)


async def websocket_chat(
    websocket: WebSocket,
    pipeline: EventPipeline,
    notifications: Optional[NotificationService] = None,
    profiles: Optional[ProfileStore] = None,
    reminders: Optional[ReminderService] = None,
    reminder_scheduler: Optional[ReminderScheduler] = None,
    hub: Optional[ChatConnectionHub] = None,
) -> None:
    hub = hub or ChatConnectionHub()
    await websocket.accept()
    hub.register(websocket)
    send = functools.partial(hub.send, websocket)
    await send({
        "type": "system",
        "content": "👋 PIS 已就緒。輸入您的消息或從選項中選擇。",
    })
    if notifications is not None:
        await hub.flush_one(websocket, notifications)
    if profiles is not None:
        await send({
            "type": "profile",
            "profile": profiles.get().public_dict(),
        })
        if not profiles.get().onboarding_completed:
            await send(await asyncio.to_thread(profiles.current_message))

    try:
        while True:
            try:
                data = await websocket.receive_text()
            except WebSocketDisconnect:
                logger.info("[Chat] WebSocket 斷開連接")
                break
            try:
                msg = json.loads(data)
            except json.JSONDecodeError:
                await send({
                    "type": "response", "content": "無法解析您的消息，請重新輸入。"
                })
                continue
            if not isinstance(msg, dict):
                await send({
                    "type": "response", "content": "訊息格式需為 JSON 物件。"
                })
                continue
            msg_type = msg.get("type", "")
            content = msg.get("content", "")
            value = msg.get("value", "")

            if notifications is not None:
                # 使用者活動代表結束休息；只有實際送出的暫存通知才算 delivered。
                await asyncio.to_thread(notifications.end_rest)
                await hub.flush_one(websocket, notifications)

            if (
                profiles is not None
                and not profiles.get().onboarding_completed
                and msg_type in ("message", "option")
            ):
                result = await asyncio.to_thread(
                    profiles.handle, str(value or content)
                )
                await send(result)
                continue

            logger.info(f"[Chat] 收到訊息: type={msg_type}, content={content[:50]}")

            if msg_type == "message" and reminders is not None:
                logger.info("[Chat] 呼叫 reminders.handle_text...")
                try:
                    result = await asyncio.to_thread(reminders.handle_text, str(content))
                    logger.info(f"[Chat] reminders.handle_text returned: {result}")
                except ReminderRequestError as error:
                    await send({
                        "type": "response", "content": str(error), "executed": False,
                    })
                    continue
                if result is not None:
                    await send(result.to_message())
                    if reminder_scheduler is not None:
                        await reminder_scheduler.notify_changed()
                    continue

            if msg_type == "option" and notifications is not None and msg.get("decision_id"):
                try:
                    result = await asyncio.to_thread(
                        notifications.decisions.respond,
                        msg["decision_id"],
                        str(value or content),
                    )
                    await send(result.to_message())
                except DecisionError as error:
                    await send({
                        "type": "response",
                        "content": str(error),
                        "decision_id": msg["decision_id"],
                        "executed": False,
                    })
                continue

            if msg_type == "message" and notifications is not None:
                try:
                    result = await asyncio.to_thread(
                        notifications.decisions.respond_to_text, str(content)
                    )
                    if result is not None:
                        await send(result.to_message())
                        continue
                except DecisionError as error:
                    await send({
                        "type": "response",
                        "content": str(error),
                        "executed": False,
                    })
                    continue

            if msg_type == "option":
                event = Event.create(
                    source="keyboard", content=f"選擇選項：{value}", event_type="daily"
                )
            elif msg_type == "message":
                logger.info(f"[Chat] 創建 Event: content={content[:50]}")
                event = Event.create(
                    source="keyboard", content=content, event_type="conversation"
                )
                logger.info(f"[Chat] Event created: type={event.event_type}")
            else:
                await send({
                    "type": "response",
                    "content": "未知訊息類型。請使用 'message'（發送消息）或 'option'（從選項中選擇）。",
                })
                continue

            stage = await asyncio.to_thread(
                pipeline.process_event, event, _suppress_deferred=True
            )
            logger.info(f"[Chat] Pipeline done: error={stage.error}, deferred={stage.deferred}")
            await send(_generate_response(stage))
            if notifications is not None:
                record = await asyncio.to_thread(notifications.process, stage)
                if record is not None:
                    await hub.flush_one(websocket, notifications)

    except Exception as error:
        logger.error(f"[Chat] WebSocket handler 發生未預期錯誤: {error}")
        try:
            await send({
                "type": "response", "content": f"⚠️ 系統發生錯誤：{error}"
            })
        except Exception:
            pass
    finally:
        hub.unregister(websocket)
        try:
            await websocket.close()
        except Exception:
            pass


def create_app(
    pipeline: EventPipeline,
    notifications: Optional[NotificationService] = None,
    profiles: Optional[ProfileStore] = None,
    reminders: Optional[ReminderService] = None,
) -> FastAPI:
    hub = ChatConnectionHub()
    scheduler = (
        ReminderScheduler(
            reminders,
            poll_interval=float(os.environ.get("PIS_REMINDER_POLL_INTERVAL", "0.25")),
        )
        if reminders is not None else None
    )

    async def flush_active_connections() -> None:
        if notifications is not None:
            await hub.flush(notifications)

    if scheduler is not None:
        scheduler.on_notification = flush_active_connections

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if scheduler is not None:
            await scheduler.start()
        try:
            yield
        finally:
            if scheduler is not None:
                await scheduler.stop()

    handler = functools.partial(
        websocket_chat,
        pipeline=pipeline,
        notifications=notifications,
        profiles=profiles,
        reminders=reminders,
        reminder_scheduler=scheduler,
        hub=hub,
    )
    app = FastAPI(
        title="PIS Chat",
        version="0.2.0",
        routes=[WebSocketRoute("/chat", handler, name="websocket_chat")],
        lifespan=lifespan,
    )
    app.state.reminders = reminders
    app.state.reminder_scheduler = scheduler

    @app.get("/health")
    async def health() -> dict[str, Any]:
        """桌面程序使用的本機就緒檢查；不回傳事件或個人內容。"""
        connector = pipeline.llm_connector
        adapter = connector.adapter if connector is not None else None
        available = (
            await asyncio.to_thread(adapter.is_available) if adapter is not None else False
        )
        return {
            "service": "pis",
            "status": "ok",
            "version": app.version,
            "database": {"ready": pipeline.event_store.count() >= 0},
            "llm": {
                "base_url": adapter.base_url if adapter is not None else None,
                "model": adapter.model if adapter is not None else None,
                "available": available,
            },
            "onboarding_completed": (
                profiles.get().onboarding_completed if profiles is not None else None
            ),
            "pending_notifications": (
                len(notifications.store.list_notifications(("pending",)))
                if notifications is not None else 0
            ),
        }

    return app


def main(port: int | None = None) -> None:
    """正式入口同時使用直連 LLM 與持久化通知；不注入 HERMES 提示詞。"""
    from pis.core.event import EventStore, get_default_db_path
    from pis.core.interaction import DecisionStore
    from pis.core.pipeline import LLMConnector
    from pis.core.prompts import PromptModuleLoader

    db_path = get_default_db_path()
    prompt_loader = PromptModuleLoader()
    prompt_loader.load_all()
    llm_connector = LLMConnector()
    if not llm_connector.is_available():
        logger.warning("[Chat] LLM 目前離線，訊息將以離線降級回覆")
    logger.info(f"[Chat] LLM 狀態：{llm_connector.adapter.status()}")
    pipeline = EventPipeline(
        EventStore(db_path), prompt_loader, llm_connector=llm_connector
    )
    from pis.core.reminder import ReminderStore

    notifications = NotificationService(DecisionStore(db_path))
    reminders = ReminderService(ReminderStore(db_path), notifications)
    profiles = ProfileStore(db_path)
    uvicorn.run(
        create_app(pipeline, notifications, profiles, reminders),
        host=os.environ.get("PIS_HOST", "127.0.0.1"),
        port=port or int(os.environ.get("PIS_PORT", "8765")),
        log_level=os.environ.get("PIS_LOG_LEVEL", "info"),
    )


if __name__ == "__main__":
    main()
