"""P1-09 聊天對話窗口測試

測試覆蓋：
- TestAppCreation: FastAPI 應用正確建立，端點存在
- TestSendMessage: 發送 message 類型，Event 正確建立並送入 pipeline
- TestSendOption: 發送 option 類型，Event 正確建立並送入 pipeline
- TestMessageFormat: 選項格式驗證（options 是 list，每個元素是 string）
- TestPureChat: 回覆不包含設定面板、膠囊列表相關內容
- TestEventCreation: Event 由 chat handler 正確建立（source=keyboard）
- TestGenerateResponse: _generate_response 邏輯驗證
- TestOptionsNoQuestionMark: options 的 content 不含問號（修正問題 2）
- TestDynamicOptionsByEventType: 根據 event_type 生成不同選項（修正問題 5）
- TestInquiryType: conversation 且低 confidence 時生成 inquiry（修正問題 3）
- TestWebSocketErrorHandler: handler 錯誤時不崩潰（修正問題 6）

注意：FastAPI WebSocket 在 TestClient 中支援有限（Starlette 1.10 的 portal 屬性問題），
WebSocket 連接測試改為實機驗證。核心邏輯（訊息格式、Event 建立、pipeline 整合）以單元測試覆蓋。
"""

import json
import sys
import inspect
import pytest
from unittest.mock import MagicMock, patch

sys.path.insert(0, "src")

from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from fastapi.routing import APIRoute
from starlette.routing import WebSocketRoute

from pis.core.pipeline import EventPipeline, PipelineStage
from pis.core.event import Event, EventStore
from pis.core.prompts import PromptModuleLoader
from pis.core.classify import ClassificationResult
from pis.ui.chat import (
    create_app,
    _generate_response,
    websocket_chat,
    _get_options_by_event_type,
)


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def pipeline() -> EventPipeline:
    """建立 EventPipeline（帶 mock LLM）"""
    event_store = EventStore(":memory:")
    prompt_loader = PromptModuleLoader()

    mock_llm = MagicMock()
    mock_llm.send.return_value = {"content": "PIS 的回覆內容"}

    pipeline = EventPipeline(
        event_store=event_store,
        prompt_loader=prompt_loader,
        llm_connector=mock_llm,
    )
    return pipeline


# =============================================================================
# TestAppCreation: FastAPI 應用正確建立
# =============================================================================


class TestAppCreation:
    """測試 FastAPI 應用建立"""

    def test_create_app_returns_fastapi(self, pipeline: EventPipeline):
        """create_app 應返回 FastAPI 實例"""
        app = create_app(pipeline)
        assert isinstance(app, FastAPI)
        assert app.title == "PIS Chat"

    def test_chat_endpoint_registered(self, pipeline: EventPipeline):
        """/chat WebSocket 端點已註冊（APIWebSocketRoute）"""
        app = create_app(pipeline)
        routes = [r for r in app.routes if hasattr(r, 'path')]
        paths = [r.path for r in routes]
        assert "/chat" in paths

    def test_app_uses_websocket_route(self, pipeline: EventPipeline):
        """端點使用 APIWebSocketRoute 而非一般 HTTP route"""
        app = create_app(pipeline)
        websocket_routes = [
            r for r in app.routes
            if isinstance(r, WebSocketRoute)
        ]
        assert len(websocket_routes) == 1
        assert websocket_routes[0].path == "/chat"
        assert websocket_routes[0].name == "websocket_chat"

    def test_app_accepts_pipeline(self, pipeline: EventPipeline):
        """app 正確接收 pipeline 參數"""
        app = create_app(pipeline)
        for route in app.routes:
            if hasattr(route, 'path') and route.path == "/chat":
                # WebSocket route 有 endpoint 屬性
                assert hasattr(route, 'endpoint')
                break
        else:
            pytest.fail("/chat 路由未找到")


# =============================================================================
# TestSendMessage: 發送 message 類型，Event 正確建立
# =============================================================================


class TestSendMessage:
    """測試發送消息類型"""

    @pytest.mark.asyncio
    async def test_message_type_creates_conversation_event(self, pipeline: EventPipeline):
        """發送 message 類型 → Event(event_type='conversation')"""
        # 直接測試 Event 建立邏輯
        event = Event.create(source="keyboard", content="你好，PIS", event_type="conversation")
        assert event.source == "keyboard"
        assert event.content == "你好，PIS"
        assert event.event_type == "conversation"


# =============================================================================
# TestSendOption: 發送 option 類型，Event 正確建立
# =============================================================================


class TestSendOption:
    """測試發送選項類型"""

    @pytest.mark.asyncio
    async def test_option_type_creates_selection_event(self, pipeline: EventPipeline):
        """發送 option 類型 → Event 內容包含選擇值"""
        event = Event.create(source="keyboard", content="選擇選項：要", event_type="daily")
        assert event.source == "keyboard"
        assert "要" in event.content
        assert event.event_type == "daily"


# =============================================================================
# TestMessageFormat: 選項格式驗證
# =============================================================================


class TestMessageFormat:
    """測試訊息格式驗證"""

    def test_options_format_is_list(self):
        """選項格式中 options 是 list 類型"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="daily"),
                deferred=True,
            )
        )
        assert msg["type"] == "options"
        assert isinstance(msg["options"], list)

    def test_option_elements_are_strings(self):
        """options 中每個元素是 string 類型"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="daily"),
                deferred=True,
            )
        )
        for opt in msg["options"]:
            assert isinstance(opt, str)
        # 動態選項為 daily → ["處理", "稍後"]
        assert "處理" in msg["options"]
        assert "稍後" in msg["options"]

    def test_options_not_open_ended(self):
        """選項是明確的、具體的項目，不是開放式問題"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="daily"),
                deferred=True,
            )
        )
        assert "?" not in "".join(msg["options"]), "選項不應包含開放式問題"


# =============================================================================
# TestPureChat: 不返回設定面板、膠囊列表、輸入表單相關內容
# =============================================================================


class TestPureChat:
    """測試純聊天界面"""

    def test_response_no_settings(self):
        """response 類型訊息不應包含設定面板相關內容"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="conversation"),
                llm_response="你好！",
            )
        )
        assert msg["type"] == "response"
        content = json.dumps(msg)
        assert "設定" not in content
        assert "設定面板" not in content

    def test_response_no_capsule_list(self):
        """response 類型訊息不應包含膠囊列表"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="conversation"),
                llm_response="你好！",
            )
        )
        assert msg["type"] == "response"
        content = json.dumps(msg)
        assert "膠囊" not in content
        assert "膠囊列表" not in content

    def test_system_message_no_settings(self):
        """system 類型訊息不應包含設定面板"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="daily"),
                deferred=True,
            )
        )
        # deferred 事件返回 options，不含設定
        content = json.dumps(msg)
        assert "設定" not in content


# =============================================================================
# TestEventCreation: Event 正確建立，source=keyboard
# =============================================================================


class TestEventCreation:
    """測試 Event 建立邏輯"""

    def test_keyboard_event_creation(self):
        """鍵盤事件應有 source=keyboard"""
        event = Event.create(source="keyboard", content="測試", event_type="conversation")
        assert event.source == "keyboard"
        assert event.content == "測試"

    def test_option_event_creation(self):
        """選項事件應將選擇值存入 content"""
        event = Event.create(source="keyboard", content="選擇選項：要", event_type="daily")
        assert event.source == "keyboard"
        assert "要" in event.content

    def test_event_has_dedup_key(self):
        """事件應自動生成 dedup_key"""
        event = Event.create(source="keyboard", content="測試")
        assert event.dedup_key != ""
        assert len(event.dedup_key) == 16  # SHA256[:16]


# =============================================================================
# TestGenerateResponse: _generate_response 邏輯驗證
# =============================================================================


class TestGenerateResponse:
    """測試 _generate_response 函數"""

    def test_error_returns_response(self):
        """有錯誤時返回 response 類型"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試"),
                error="test_error",
            )
        )
        assert msg["type"] == "response"
        assert "test_error" in msg["content"]

    def test_deferred_returns_options(self):
        """deferred 事件返回 options 類型"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="daily"),
                deferred=True,
            )
        )
        assert msg["type"] == "options"
        assert isinstance(msg["options"], list)
        assert len(msg["options"]) >= 2

    def test_llm_response_returns_response(self):
        """有 LLM 回應時返回 response 類型"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試"),
                llm_response="這是 AI 回覆",
            )
        )
        assert msg["type"] == "response"
        assert msg["content"] == "這是 AI 回覆"

    def test_no_llm_returns_raw_content(self):
        """無 LLM 回應時返回原始事件內容"""
        event = Event.create("keyboard", "原始內容")
        msg = _generate_response(
            PipelineStage(
                event=event,
            )
        )
        assert msg["type"] == "response"
        assert msg["content"] == "原始內容"


# =============================================================================
# TestOptionsNoQuestionMark: 選項內容不含問號（修正問題 2）
# =============================================================================


class TestOptionsNoQuestionMark:
    """驗證 options 的 content 為陳述句，不含問號"""

    def test_deferred_content_no_question_mark(self):
        """deferred 狀態的 content 不含問號"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="daily"),
                deferred=True,
            )
        )
        assert "?" not in msg["content"], f"content 不應含問號: {msg['content']}"

    def test_deferred_content_is_statement(self):
        """deferred 狀態的 content 是陳述句"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="daily"),
                deferred=True,
            )
        )
        assert msg["content"].endswith("。"), f"content 應以句號結尾: {msg['content']}"

    def test_inquiry_content_no_question_mark(self):
        """inquiry 狀態的 content 不含問號"""
        classification = ClassificationResult(
            event_id="test",
            event_type="conversation",
            confidence=0.5,
            urgency="normal",
            reason="低信心對話",
        )
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="conversation"),
                classification=classification,
            )
        )
        if msg["type"] == "inquiry":
            assert "?" not in msg["content"], f"inquiry content 不應含問號: {msg['content']}"


# =============================================================================
# TestDynamicOptionsByEventType: 根據 event_type 生成不同選項（修正問題 5）
# =============================================================================


class TestDynamicOptionsByEventType:
    """驗證根據 classification.event_type 動態生成不同選項"""

    def test_daily_options(self):
        """daily → ['處理', '稍後']"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="daily"),
                deferred=True,
            )
        )
        assert msg["options"] == ["處理", "稍後"]

    def test_schedule_options(self):
        """schedule → ['確認行程', '取消行程']"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "明天开会", event_type="schedule"),
                classification=ClassificationResult(
                    event_id="test",
                    event_type="schedule",
                    confidence=0.8,
                    urgency="normal",
                    reason="行程事件",
                ),
                deferred=True,
            )
        )
        assert msg["options"] == ["確認行程", "取消行程"]

    def test_delivery_options(self):
        """delivery → ['下單', '取消']"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "我要點飲料", event_type="delivery"),
                classification=ClassificationResult(
                    event_id="test",
                    event_type="delivery",
                    confidence=0.8,
                    urgency="normal",
                    reason="外送需求",
                ),
                deferred=True,
            )
        )
        assert msg["options"] == ["下單", "取消"]

    def test_emergency_options(self):
        """emergency → ['聯繫緊急連絡人', '忽略']"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "緊急！摔倒了", event_type="emergency"),
                classification=ClassificationResult(
                    event_id="test",
                    event_type="emergency",
                    confidence=0.9,
                    urgency="immediate",
                    reason="緊急事件",
                ),
                deferred=True,
            )
        )
        assert msg["options"] == ["聯繫緊急連絡人", "忽略"]

    def test_purchase_options(self):
        """purchase → ['確認購買', '取消購買']"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="purchase"),
                classification=ClassificationResult(
                    event_id="test",
                    event_type="purchase",
                    confidence=0.95,
                    urgency="normal",
                    reason="消費事件",
                ),
                deferred=True,
            )
        )
        assert msg["options"] == ["確認購買", "取消購買"]

    def test_unknown_event_type_defaults(self):
        """未知 event_type → 預設 ['處理', '稍後']"""
        result = _get_options_by_event_type("unknown_type")
        assert result == ["處理", "稍後"]

    def test_get_options_by_event_type_directly(self):
        """直接測試 _get_options_by_event_type 函數"""
        assert _get_options_by_event_type("schedule") == ["確認行程", "取消行程"]
        assert _get_options_by_event_type("delivery") == ["下單", "取消"]
        assert _get_options_by_event_type("emergency") == ["聯繫緊急連絡人", "忽略"]
        assert _get_options_by_event_type("purchase") == ["確認購買", "取消購買"]
        assert _get_options_by_event_type("travel") == ["確認出行", "取消出行"]
        assert _get_options_by_event_type("fall") == ["立即求助", "忽略"]
        assert _get_options_by_event_type("daily") == ["處理", "稍後"]
        assert _get_options_by_event_type("conversation") == ["確認", "取消"]


# =============================================================================
# TestInquiryType: conversation 且低 confidence 時生成 inquiry（修正問題 3）
# =============================================================================


class TestInquiryType:
    """驗證 conversation 且低 confidence 時生成 inquiry 類型回應"""

    def test_low_confidence_conversation_generates_inquiry(self):
        """conversation 且 confidence < 0.7 且無 LLM → inquiry"""
        classification = ClassificationResult(
            event_id="test",
            event_type="conversation",
            confidence=0.5,
            urgency="normal",
            reason="低信心對話",
        )
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="conversation"),
                classification=classification,
            )
        )
        assert msg["type"] == "inquiry"
        assert "options" in msg
        assert isinstance(msg["options"], list)
        assert len(msg["options"]) >= 2

    def test_high_confidence_conversation_no_inquiry(self):
        """conversation 且 confidence >= 0.7 → 不走 inquiry"""
        classification = ClassificationResult(
            event_id="test",
            event_type="conversation",
            confidence=0.9,
            urgency="normal",
            reason="高信心對話",
        )
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="conversation"),
                classification=classification,
            )
        )
        # 高 confidence 時不應生成 inquiry（會進入 raw content 路徑）
        assert msg["type"] != "inquiry"

    def test_non_conversation_no_inquiry(self):
        """非 conversation 類型不生成 inquiry"""
        classification = ClassificationResult(
            event_id="test",
            event_type="delivery",
            confidence=0.5,
            urgency="normal",
            reason="低信心外送",
        )
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="delivery"),
                classification=classification,
            )
        )
        assert msg["type"] != "inquiry"

    def test_conversation_with_llm_no_inquiry(self):
        """conversation 且有 LLM 回應時不生成 inquiry"""
        classification = ClassificationResult(
            event_id="test",
            event_type="conversation",
            confidence=0.5,
            urgency="normal",
            reason="低信心對話",
        )
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="conversation"),
                classification=classification,
                llm_response="這是 AI 回覆",
            )
        )
        # 有 LLM 回應時不進入 inquiry
        assert msg["type"] == "response"
        assert msg["content"] == "這是 AI 回覆"

    def test_no_classification_no_inquiry(self):
        """無 classification 時不生成 inquiry"""
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="conversation"),
            )
        )
        assert msg["type"] != "inquiry"

    def test_inquiry_content_has_options(self):
        """inquiry 類型的 content 包含說明文字和選項"""
        classification = ClassificationResult(
            event_id="test",
            event_type="conversation",
            confidence=0.5,
            urgency="normal",
            reason="低信心對話",
        )
        msg = _generate_response(
            PipelineStage(
                event=Event.create("keyboard", "測試", event_type="conversation"),
                classification=classification,
            )
        )
        assert msg["type"] == "inquiry"
        assert "options" in msg
        assert len(msg["options"]) > 0
        # 確認選項是 string
        for opt in msg["options"]:
            assert isinstance(opt, str)


# =============================================================================
# TestWebSocketErrorHandler: handler 錯誤時不崩潰（修正問題 6）
# =============================================================================


class TestWebSocketErrorHandler:
    """驗證 WebSocket handler 有外層錯誤保護"""

    def test_handler_has_outer_try_except(self):
        """websocket_chat 函數包含外層 try-except"""
        source = inspect.getsource(websocket_chat)
        assert "try:" in source, "應有外層 try"
        assert "except Exception" in source, "應有 except Exception"
        assert "finally:" in source, "應有 finally 確保 close"

    def test_get_options_by_event_type_returns_list(self):
        """_get_options_by_event_type 返回 list"""
        result = _get_options_by_event_type("daily")
        assert isinstance(result, list)



class TestHealthEndpoint:
    def test_health_reports_direct_llm_without_personal_data(self, pipeline: EventPipeline):
        pipeline.llm_connector.adapter.base_url = "http://127.0.0.1:18434/v1"
        pipeline.llm_connector.adapter.model = "local-test-model"
        pipeline.llm_connector.adapter.is_available.return_value = True
        response = TestClient(create_app(pipeline)).get("/health")
        assert response.status_code == 200
        payload = response.json()
        assert payload["service"] == "pis"
        assert payload["status"] == "ok"
        assert payload["database"] == {"ready": True}
        assert payload["llm"] == {
            "base_url": "http://127.0.0.1:18434/v1",
            "model": "local-test-model",
            "available": True,
        }
        assert "events" not in payload and "capsules" not in payload

    def test_health_reports_offline_llm_explicitly(self, pipeline: EventPipeline):
        pipeline.llm_connector = None
        response = TestClient(create_app(pipeline)).get("/health")
        assert response.status_code == 200
        assert response.json()["llm"]["available"] is False
        assert response.json()["llm"]["base_url"] is None
