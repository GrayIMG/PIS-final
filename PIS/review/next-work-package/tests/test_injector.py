"""P1-11 模擬事件注入器測試

測試覆蓋：
- TestCreateMockEvent: 各事件類型建立正確的事件（source、event_type）
- TestInjectCollision: 碰撞事件注入，驗證 pipeline 結果
- TestInjectConversation: 對話事件注入
- TestInjectPurchase: 消費事件注入
- TestInjectSchedule: 行程事件注入
- TestInjectDaily: 日常事件注入（deferred）
- TestInjectTravel: 出行事件注入
- TestInjectLog: 注入日誌記錄與回查
- TestInjectDeferredNotPushed: 延後事件不生成膠囊
"""

import pytest
import sys
from datetime import datetime, timezone

sys.path.insert(0, "src")

from pis.core.event import Event, EventStore
from pis.core.dedup import DedupEngine, DedupConfig
from pis.core.classify import EventClassifier
from pis.core.prompts import (
    PromptModule,
    PromptModuleLoader,
    AIPermission,
)
from pis.core.pipeline import EventPipeline, PipelineStage, LLMConnector
from pis.core.capsule import Capsule
from pis.services.injector import EventInjector


# =============================================================================
# 輔助函式
# =============================================================================


def make_prompt_loader() -> PromptModuleLoader:
    """建立含所有模組的 PromptModuleLoader"""
    loader = PromptModuleLoader()
    modules = [
        PromptModule(
            name="collision_response", service="collision",
            event_type="collision", context="撞擊事件",
            required_data=["recent_events"],
            thinking_direction="1. 評估撞擊強度",
            ai_permission=AIPermission.REQUIRES_USER_CONFIRMATION,
        ),
        PromptModule(
            name="purchase_analysis", service="spending_tracker",
            event_type="purchase", context="消費行為",
            required_data=["recent_events"],
            thinking_direction="1. 識別消費類別",
            ai_permission=AIPermission.AUTONOMOUS,
        ),
        PromptModule(
            name="conversation_interpret", service="conversation_analyzer",
            event_type="conversation", context="對話分析",
            required_data=["recent_events"],
            thinking_direction="1. 提取意圖",
            ai_permission=AIPermission.REQUIRES_USER_CONFIRMATION,
        ),
        PromptModule(
            name="delivery_order", service="delivery",
            event_type="delivery", context="外送下單",
            required_data=["user_preference"],
            thinking_direction="1. 分析偏好",
            ai_permission=AIPermission.REQUIRES_USER_CONFIRMATION,
        ),
        PromptModule(
            name="schedule_coordination", service="schedule",
            event_type="schedule", context="行程協調",
            required_data=["recent_events"],
            thinking_direction="1. 檢查行程衝突",
            ai_permission=AIPermission.AUTONOMOUS,
        ),
        PromptModule(
            name="travel_management", service="travel",
            event_type="travel", context="出行規劃",
            required_data=["travel_type"],
            thinking_direction="1. 解析出行需求",
            ai_permission=AIPermission.REQUIRES_USER_CONFIRMATION,
        ),
        PromptModule(
            name="daily_summary", service="daily",
            event_type="daily", context="日常總結",
            required_data=["recent_events"],
            thinking_direction="1. 總結活動",
            ai_permission=AIPermission.AUTONOMOUS,
        ),
    ]
    for m in modules:
        loader.register_module(m)
    return loader


def make_injector(with_modules: list | None = None) -> EventInjector:
    """建立含 PromptLoader 的 EventInjector"""
    store = EventStore(":memory:")
    loader = make_prompt_loader()
    pipeline = EventPipeline(event_store=store, prompt_loader=loader)
    return EventInjector(pipeline)


# =============================================================================
# TestCreateMockEvent: 各事件類型建立正確的事件
# =============================================================================


class TestCreateMockEvent:
    """測試各事件類型的 mock event 建立"""

    def test_create_collision(self):
        store = EventStore(":memory:")
        injector = EventInjector(EventPipeline(store, make_prompt_loader()))
        event = injector._create_mock_event("collision", "碰撞")
        assert event.source == "impact_sensor"
        assert event.event_type == "collision"
        assert event.content == "碰撞"
        assert event.dedup_key != ""

    def test_create_conversation(self):
        store = EventStore(":memory:")
        injector = EventInjector(EventPipeline(store, make_prompt_loader()))
        event = injector._create_mock_event("conversation", "今天天氣真好")
        assert event.source == "audio"
        assert event.event_type == "conversation"
        assert event.content == "今天天氣真好"

    def test_create_purchase(self):
        store = EventStore(":memory:")
        injector = EventInjector(EventPipeline(store, make_prompt_loader()))
        event = injector._create_mock_event("purchase", "霸王茶姬 55元")
        assert event.source == "payment"
        assert event.event_type == "purchase"
        assert event.content == "霸王茶姬 55元"

    def test_create_schedule(self):
        store = EventStore(":memory:")
        injector = EventInjector(EventPipeline(store, make_prompt_loader()))
        event = injector._create_mock_event("schedule", "下週三下午三點會議")
        assert event.source == "calendar"
        assert event.event_type == "schedule"
        assert event.content == "下週三下午三點會議"

    def test_create_daily(self):
        store = EventStore(":memory:")
        injector = EventInjector(EventPipeline(store, make_prompt_loader()))
        event = injector._create_mock_event("daily", "今天天氣真好")
        assert event.source == "gps"
        assert event.event_type == "daily"
        assert event.content == "今天天氣真好"

    def test_create_delivery(self):
        store = EventStore(":memory:")
        injector = EventInjector(EventPipeline(store, make_prompt_loader()))
        event = injector._create_mock_event("delivery", "點一杯蜜雪冰城")
        assert event.source == "keyboard"
        assert event.event_type == "delivery"
        assert event.content == "點一杯蜜雪冰城"

    def test_create_travel(self):
        store = EventStore(":memory:")
        injector = EventInjector(EventPipeline(store, make_prompt_loader()))
        event = injector._create_mock_event("travel", "要叫車去機場")
        assert event.source == "keyboard"
        assert event.event_type == "travel"
        assert event.content == "要叫車去機場"

    def test_create_unknown_type_defaults_to_keyboard(self):
        store = EventStore(":memory:")
        injector = EventInjector(EventPipeline(store, make_prompt_loader()))
        event = injector._create_mock_event("unknown_type", "test content")
        assert event.source == "keyboard"


# =============================================================================
# TestInjectCollision: 碰撞事件注入
# =============================================================================


class TestInjectCollision:
    """測試碰撞事件注入"""

    def test_inject_collision_pipeline_result(self):
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_collision()

        assert stage.classification is not None
        # impact_sensor 會觸發 _is_fall → classified as fall
        assert stage.classification.event_type == "fall"
        assert stage.classification.urgency == "immediate"
        assert stage.dedup_result is False

    def test_inject_collision_source(self):
        """碰撞事件的 source 為 impact_sensor"""
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_collision()
        assert stage.event.source == "impact_sensor"

    def test_inject_collision_capsule_generated(self):
        """碰撞事件（immediate urgency）應生成膠囊"""
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_collision()
        assert stage.capsule is not None
        assert stage.capsule.raw_content == "碰撞感測器觸發"


# =============================================================================
# TestInjectConversation: 對話事件注入
# =============================================================================


class TestInjectConversation:
    """測試對話事件注入"""

    def test_inject_conversation_source(self):
        """對話事件的 source 為 audio"""
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_conversation("今天天氣真好")
        assert stage.event.source == "audio"

    def test_inject_conversation_with_custom_content(self):
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_conversation("今天很開心得意")
        assert stage.event.content == "今天很開心得意"


# =============================================================================
# TestInjectPurchase: 消費事件注入
# =============================================================================


class TestInjectPurchase:
    """測試消費事件注入"""

    def test_inject_purchase_classified(self):
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_purchase("霸王茶姬", 55)
        assert stage.classification is not None
        assert stage.classification.event_type == "purchase"
        assert stage.classification.urgency == "normal"

    def test_inject_purchase_stored(self):
        injector = make_injector()
        injector.inject_purchase("全家", 30)
        assert injector.pipeline.event_store.count() == 1

    def test_inject_purchase_capsule_generated(self):
        """消費事件（normal urgency）應生成膠囊"""
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_purchase("7-11", 25)
        assert stage.capsule is not None
        assert stage.capsule.raw_content == "7-11 25元"
        # 無 LLM 時的降級膠囊保留已知事件分類與原文。
        event_dim = stage.capsule.get_dimension("event")
        assert event_dim is not None
        assert event_dim.score > 0

    def test_inject_purchase_default_merchant(self):
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_purchase()
        assert stage.event.content == "霸王茶姬 55元"


# =============================================================================
# TestInjectSchedule: 行程事件注入
# =============================================================================


class TestInjectSchedule:
    """測試行程事件注入"""

    def test_inject_schedule_classified(self):
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_schedule("下週三下午三點會議")
        assert stage.classification is not None
        assert stage.classification.event_type == "schedule"
        assert stage.classification.urgency == "normal"

    def test_inject_schedule_stored(self):
        injector = make_injector()
        injector.inject_schedule()
        assert injector.pipeline.event_store.count() == 1


# =============================================================================
# TestInjectDaily: 日常事件注入（deferred）
# =============================================================================


class TestInjectDaily:
    """測試日常事件注入"""

    def test_inject_daily_deferred(self):
        """日常事件應被延後（deferred）"""
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_daily("今天天氣真好")
        assert stage.deferred is True

    def test_inject_daily_error_deferred(self):
        """日常事件的 error 應為 deferred"""
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_daily()
        assert stage.error == "deferred"


# =============================================================================
# TestInjectDeferredNotPushed: 延後事件不生成膠囊
# =============================================================================


class TestInjectDeferredNotPushed:
    """測試延後事件不生成膠囊"""

    def test_daily_no_capsule(self):
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_daily()
        # Deferred 事件在 classify 後即返回，不生成 capsule
        assert stage.capsule is None

    def test_daily_no_llm(self):
        store = EventStore(":memory:")
        injector = make_injector()
        stage = injector.inject_daily()
        # Deferred 事件不觸發 LLM
        assert stage.llm_response is None


# =============================================================================
# TestInjectLog: 注入日誌記錄與回查
# =============================================================================


class TestInjectLog:
    """測試注入日誌"""

    def test_log_records_injection(self):
        store = EventStore(":memory:")
        injector = make_injector()
        injector.inject_purchase()
        injector.inject_schedule()
        log = injector.get_injection_log()
        assert len(log) == 2
        assert log[0]["event_type"] == "purchase"
        assert log[1]["event_type"] == "schedule"

    def test_log_result_structure(self):
        store = EventStore(":memory:")
        injector = make_injector()
        injector.inject_purchase()
        log = injector.get_injection_log()
        result = log[0]["result"]
        assert "dedup" in result
        assert "classified" in result
        assert "deferred" in result
        assert "has_capsule" in result

    def test_clear_log(self):
        store = EventStore(":memory:")
        injector = make_injector()
        injector.inject_purchase()
        injector.clear_injection_log()
        assert len(injector.get_injection_log()) == 0


# =============================================================================
# TestInjectDedup: 注入相同事件驗證去重
# =============================================================================


class TestInjectDedup:
    """測試去重邏輯"""

    def test_same_content_deduplicated(self):
        store = EventStore(":memory:")
        injector = make_injector()
        # 注入兩次相同的購買事件
        stage1 = injector.inject_purchase("全家", 30)
        stage2 = injector.inject_purchase("全家", 30)
        # 第一次成功，第二次去重
        assert stage2.dedup_result is True
        assert stage2.error == "deduplicated"
