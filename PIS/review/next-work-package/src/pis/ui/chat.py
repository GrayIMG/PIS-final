"""PIS 純聊天窗口：一般 LLM 回覆、通知送達與真實決策狀態。"""

import asyncio
import functools
import json
import logging
from typing import Any, Optional

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from starlette.routing import WebSocketRoute

from pis.core.event import Event
from pis.core.interaction import DecisionError, NotificationRecord
from pis.core.pipeline import EventPipeline, PipelineStage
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
) -> None:
    await websocket.accept()
    await websocket.send_json({
        "type": "system",
        "content": "👋 PIS 已就緒。輸入您的消息或從選項中選擇。",
    })
    if notifications is not None:
        await _flush_notifications(websocket, notifications)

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
                await websocket.send_json({
                    "type": "response", "content": "無法解析您的消息，請重新輸入。"
                })
                continue
            if not isinstance(msg, dict):
                await websocket.send_json({
                    "type": "response", "content": "訊息格式需為 JSON 物件。"
                })
                continue
            msg_type = msg.get("type", "")
            content = msg.get("content", "")
            value = msg.get("value", "")

            if notifications is not None:
                # 使用者活動代表結束休息；只有實際送出的暫存通知才算 delivered。
                await asyncio.to_thread(notifications.end_rest)
                await _flush_notifications(websocket, notifications)

            if msg_type == "option" and notifications is not None and msg.get("decision_id"):
                try:
                    result = await asyncio.to_thread(
                        notifications.decisions.respond,
                        msg["decision_id"],
                        str(value or content),
                    )
                    await websocket.send_json(result.to_message())
                except DecisionError as error:
                    await websocket.send_json({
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
                        await websocket.send_json(result.to_message())
                        continue
                except DecisionError as error:
                    await websocket.send_json({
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
                event = Event.create(
                    source="keyboard", content=content, event_type="conversation"
                )
            else:
                await websocket.send_json({
                    "type": "response",
                    "content": "未知訊息類型。請使用 'message'（發送消息）或 'option'（從選項中選擇）。",
                })
                continue

            stage = await asyncio.to_thread(
                pipeline.process_event, event, _suppress_deferred=True
            )
            await websocket.send_json(_generate_response(stage))
            if notifications is not None:
                record = await asyncio.to_thread(notifications.process, stage)
                if record is not None:
                    await _deliver_notification(websocket, notifications, record)

    except Exception as error:
        logger.error(f"[Chat] WebSocket handler 發生未預期錯誤: {error}")
        try:
            await websocket.send_json({
                "type": "response", "content": f"⚠️ 系統發生錯誤：{error}"
            })
        except Exception:
            pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


def create_app(
    pipeline: EventPipeline,
    notifications: Optional[NotificationService] = None,
) -> FastAPI:
    handler = functools.partial(
        websocket_chat, pipeline=pipeline, notifications=notifications
    )
    return FastAPI(
        title="PIS Chat",
        version="0.1.0",
        routes=[WebSocketRoute("/chat", handler, name="websocket_chat")],
    )


def main() -> None:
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
    notifications = NotificationService(DecisionStore(db_path))
    uvicorn.run(
        create_app(pipeline, notifications),
        host="0.0.0.0",
        port=8765,
        log_level="info",
    )


if __name__ == "__main__":
    main()
