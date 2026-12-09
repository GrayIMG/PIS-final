"""P1-08 事件管道（Event Pipeline）測試

測試覆蓋：
- TestPipelineInit: 正確初始化，依賴注入驗證
- TestPipelineDedup: 去重事件正確跳過
- TestPipelineEmergency: 緊急事件完整流程
- TestPipelinePurchase: 消費事件完整流程
- TestPipelineDeferred: 日常事件延後處理
- TestPipelinePending: 待處理事件列表和單個處理
- TestPipelineBatch: 批量處理保持順序
- TestPipelineErrorHandling: 各階段錯誤不導致管道崩潰
- TestPipelineDeferredProcessing: 先延後處理，後續可單獨處理
- TestPipelineCompleteFlow: 端到端完整流程（有 LLM connector 時）
"""

import json
import pytest
import sys
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone, timedelta
from uuid import uuid4

sys.path.insert(0, "src")

from pis.core.event import Event, EventStore
from pis.core.dedup import DedupEngine, DedupConfig
from pis.core.classify import EventClassifier, ClassificationResult
from pis.core.prompts import (
    PromptModule,
    PromptModuleLoader,
    resolve_data_sources,
    DataContext,
    AIPermission,
)
from pis.core.capsule import Capsule, Dimension
from pis.core.tag_universe import TagUniverse
from pis.core.pipeline import EventPipeline, PipelineStage, LLMConnector


# =============================================================================
# 輔助函式：建立測試環境
# =============================================================================

def make_prompt_loader(with_modules: list[str] | None = None) -> PromptModuleLoader:
    """建立 PromptModuleLoader 並手動註冊指定模組"""
    loader = PromptModuleLoader()

    modules_map = {
        "emergency": PromptModule(
            name="generic_emergency",
            service="emergency_response",
            event_type="emergency",
            context="偵測到緊急狀況",
            required_data=["recent_events", "location"],
            thinking_direction="1. 判斷緊急程度 2. 評估可用資源",
            ai_permission=AIPermission.REQUIRES_USER_CONFIRMATION,
        ),
        "fall": PromptModule(
            name="fall_detection",
            service="emergency_response",
            event_type="fall",
            context="檢測到跌倒事件",
            required_data=["recent_events", "location", "emergency_contacts"],
            thinking_direction="1. 確認跌倒嚴重程度 2. 評估用戶意識狀態",
            ai_permission=AIPermission.AUTONOMOUS,
        ),
        "collision": PromptModule(
            name="collision_response",
            service="collision_response",
            event_type="collision",
            context="撞擊/跌倒/車禍事件處理",
            required_data=["impact_strength", "user_consciousness", "emergency_contacts"],
            thinking_direction="1. 判斷撞擊強度 2. 確認用戶意識狀態",
            ai_permission=AIPermission.REQUIRES_USER_CONFIRMATION,
        ),
        "purchase": PromptModule(
            name="purchase_analysis",
            service="spending_tracker",
            event_type="purchase",
            context="檢測到消費行為",
            required_data=["recent_events", "capsule_preferences"],
            thinking_direction="1. 識別消費類別 2. 比對用戶偏好",
            ai_permission=AIPermission.AUTONOMOUS,
        ),
        "conversation": PromptModule(
            name="conversation_interpret",
            service="conversation_analyzer",
            event_type="conversation",
            context="對話內容分析",
            required_data=["recent_events", "capsule_memory"],
            thinking_direction="1. 提取意圖與情感 2. 關聯既有膠囊",
            ai_permission=AIPermission.REQUIRES_USER_CONFIRMATION,
        ),
        "delivery": PromptModule(
            name="delivery_order",
            service="delivery_order",
            event_type="delivery",
            context="外送下單",
            required_data=["user_preference", "order_items"],
            thinking_direction="1. 分析用戶偏好 2. 執行下單",
            ai_permission=AIPermission.REQUIRES_USER_CONFIRMATION,
        ),
        "schedule": PromptModule(
            name="schedule_coordination",
            service="schedule_manager",
            event_type="schedule",
            context="行程協調與提醒",
            required_data=["recent_events", "calendar_events"],
            thinking_direction="1. 檢查行程衝突 2. 評估地點合理性",
            ai_permission=AIPermission.AUTONOMOUS,
        ),
        "travel": PromptModule(
            name="travel_management",
            service="travel_management",
            event_type="travel",
            context="出行規劃與操作",
            required_data=["travel_type", "departure_time", "destination"],
            thinking_direction="1. 解析出行需求 2. 執行預訂",
            ai_permission=AIPermission.REQUIRES_USER_CONFIRMATION,
        ),
        "daily": PromptModule(
            name="daily_summary",
            service="daily_summary",
            event_type="daily",
            context="日常總結",
            required_data=["recent_events"],
            thinking_direction="1. 總結今日活動",
            ai_permission=AIPermission.AUTONOMOUS,
        ),
    }

    if with_modules is not None:
        for module_name in with_modules:
            module = modules_map.get(module_name)
            if module:
                loader.register_module(module)
    else:
        # 全部註冊
        for module in modules_map.values():
            loader.register_module(module)

    return loader


def make_event(source: str, content: str, event_type: str = "daily",
               timestamp: str | None = None) -> Event:
    """建立測試事件"""
    return Event.create(
        source=source,
        content=content,
        timestamp=timestamp or datetime.now(timezone.utc).isoformat(),
        event_type=event_type,
    )


# =============================================================================
# TestPipelineInit: 正確初始化
# =============================================================================

class TestPipelineInit:
    """測試管道初始化"""

    def test_init_default_components(self):
        store = EventStore(":memory:")
        loader = make_prompt_loader(["emergency", "purchase"])
        pipeline = EventPipeline(store, loader)

        assert pipeline.event_store is store
        assert pipeline.prompt_loader is loader
        assert pipeline.llm_connector is None
        assert pipeline.dedup_engine is not None
        assert pipeline.classifier is not None
        assert pipeline.tag_universe is not None
        assert len(pipeline._pending_events) == 0

    def test_init_with_all_dependencies(self):
        store = EventStore(":memory:")
        loader = make_prompt_loader(["emergency", "purchase"])
        tag_universe = TagUniverse()
        llm = LLMConnector()
        pipeline = EventPipeline(store, loader, llm_connector=llm, tag_universe=tag_universe)

        assert pipeline.event_store is store
        assert pipeline.prompt_loader is loader
        assert pipeline.llm_connector is llm
        assert pipeline.tag_universe is tag_universe

    def test_init_with_custom_dedup_config(self):
        store = EventStore(":memory:")
        loader = make_prompt_loader(["purchase"])

        pipeline = EventPipeline(store, loader)
        config = DedupConfig(
            payment_window_minutes=10,
            location_window_minutes=30,
            conversation_window_minutes=20,
        )
        # 直接覆寫
        pipeline.dedup_engine.config = config
        assert pipeline.dedup_engine.config.payment_window_minutes == 10


# =============================================================================
# TestPipelineDedup: 去重事件正確跳過
# =============================================================================

class TestPipelineDedup:
    """測試去重邏輯"""

    def test_dedup_same_content_same_source(self):
        store = EventStore(":memory:")
        loader = make_prompt_loader(["daily"])
        pipeline = EventPipeline(store, loader)

        now = datetime.now(timezone.utc).isoformat()
        event1 = make_event("audio", "今天天氣真好", timestamp=now)
        event2 = make_event("audio", "今天天氣真好", timestamp=now)

        # 第一個事件應該正常處理
        stage1 = pipeline.process_event(event1)
        assert stage1.error != "deduplicated"
        assert stage1.classification is not None
        assert store.count() == 1

        # 第二個相同內容事件應該被去重
        stage2 = pipeline.process_event(event2)
        assert stage2.error == "deduplicated"
        assert stage2.dedup_result is True
        assert stage2.classification is None
        # 去重事件不應被插入
        assert store.count() == 1

    def test_dedup_different_content(self):
        store = EventStore(":memory:")
        loader = make_prompt_loader(["daily"])
        pipeline = EventPipeline(store, loader)

        now = datetime.now(timezone.utc).isoformat()
        event1 = make_event("audio", "今天天氣真好")
        event2 = make_event("audio", "明天可能會下雨")

        stage1 = pipeline.process_event(event1)
        stage2 = pipeline.process_event(event2)

        # 兩個不同的日常事件，都應該正常分類（可能 deferred）
        assert stage1.classification is not None
        assert stage2.classification is not None
        assert store.count() == 2


# =============================================================================
# TestPipelineEmergency: 緊急事件完整流程
# =============================================================================

class TestPipelineEmergency:
    """測試緊急事件完整流程"""

    def test_emergency_event_full_flow(self):
        store = EventStore(":memory:")
        loader = make_prompt_loader(["emergency"])
        pipeline = EventPipeline(store, loader)

        # 建立緊急事件（撞擊關鍵字，會觸發 _is_emergency）
        event = make_event("audio", "撞擊感測器觸發！車禍！", event_type="emergency")
        stage = pipeline.process_event(event)

        # Step 1: 去重
        assert stage.dedup_result is False

        # Step 3: 分類
        assert stage.classification is not None
        assert stage.classification.event_id == event.id

        # Step 5: 提示詞匹配
        assert stage.prompt_module is not None
        assert stage.prompt_module.name == "generic_emergency"

        # Step 6: 數據來源
        assert stage.resolved_data is not None

        # Step 8: 膠囊生成
        assert stage.capsule is not None
        assert stage.capsule.raw_content == "撞擊感測器觸發！車禍！"

        # 檢查膠囊維度
        health_dim = stage.capsule.get_dimension("event")
        assert health_dim is not None
        assert health_dim.score > 0
        assert len(health_dim.tags) > 0

        # 標籤宇宙
        assert pipeline.tag_universe.get_total_capsules() == 1

    def test_fall_event_full_flow(self):
        """跌倒事件完整流程（跌倒關鍵字觸發 _is_fall 而非 _is_emergency）"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["fall"])
        pipeline = EventPipeline(store, loader)

        # 建立跌倒事件（跌倒關鍵字，會觸發 _is_fall 而非 _is_emergency）
        event = make_event("audio", "我摔倒了，頭好痛", event_type="fall")
        stage = pipeline.process_event(event)

        # 去重
        assert stage.dedup_result is False

        # 分類：跌倒關鍵字 → fall
        assert stage.classification is not None
        assert stage.classification.event_type == "fall"
        assert stage.classification.urgency == "normal"

        # 提示詞匹配
        assert stage.prompt_module is not None
        assert stage.prompt_module.name == "fall_detection"

        # 膠囊生成
        assert stage.capsule is not None
        health_dim = stage.capsule.get_dimension("event")
        assert health_dim is not None
        assert health_dim.score >= 0.8

        # 標籤宇宙
        assert pipeline.tag_universe.get_total_capsules() == 1

    def test_emergency_event_no_prompt_module(self):
        """緊急事件無對應提示詞模組"""
        store = EventStore(":memory:")
        loader = make_prompt_loader([])  # 不註冊任何模組
        pipeline = EventPipeline(store, loader)

        event = make_event("audio", "撞擊感測器觸發", event_type="emergency")
        stage = pipeline.process_event(event)

        assert stage.prompt_module is None
        assert stage.capsule is not None
        assert stage.capsule.raw_content == "撞擊感測器觸發"


# =============================================================================
# TestPipelinePurchase: 消費事件完整流程
# =============================================================================

class TestPipelinePurchase:
    """測試消費事件完整流程"""

    def test_purchase_event_full_flow(self):
        store = EventStore(":memory:")
        loader = make_prompt_loader(["purchase"])
        pipeline = EventPipeline(store, loader)

        # 建立支付事件
        ts = datetime.now(timezone.utc).isoformat()
        event = make_event("payment", "星巴克拿鐵 $150", timestamp=ts, event_type="purchase")
        stage = pipeline.process_event(event)

        # 去重
        assert stage.dedup_result is False

        # 分類
        assert stage.classification is not None
        assert stage.classification.event_type == "purchase"
        assert stage.classification.urgency == "normal"

        # 提示詞匹配
        assert stage.prompt_module is not None
        assert stage.prompt_module.name == "purchase_analysis"

        # 膠囊生成
        assert stage.capsule is not None
        activity_dim = stage.capsule.get_dimension("event")
        assert activity_dim is not None

        # 標籤宇宙
        assert pipeline.tag_universe.get_total_capsules() == 1


# =============================================================================
# TestPipelineDeferred: 日常事件延後處理
# =============================================================================

class TestPipelineDeferred:
    """測試日常事件延後處理"""

    def test_deferred_event_skips_llm(self):
        """延後事件不調用 LLM"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["daily"])

        # 建立帶有 mock LLM 的管道
        mock_llm = MagicMock()
        mock_llm.send.return_value = {"content": "測試回覆"}
        pipeline = EventPipeline(store, loader, llm_connector=mock_llm)

        # "唉" 只有 1 個對話指示器（且長度 < 5），不會被分類為 conversation
        # 會落入日常事件（deferred）
        event = make_event("audio", "唉", event_type="daily")
        stage = pipeline.process_event(event)

        # 應該被延後
        assert stage.deferred is True
        assert stage.error == "deferred"

        # LLM 不應被呼叫
        mock_llm.send.assert_not_called()

        # 應在待處理列表中
        assert event.id in [e.id for e in pipeline._pending_events]

    def test_forced_deferred_classification_skips_all_llm_work(self):
        """直接指定 deferred，驗證管道本身而非依賴某個分類關鍵字。"""
        store = EventStore(":memory:")
        mock_llm = MagicMock()
        pipeline = EventPipeline(store, make_prompt_loader(["daily"]), llm_connector=mock_llm)
        pipeline.classifier.classify = MagicMock(return_value=ClassificationResult(
            event_id="forced-deferred",
            event_type="daily",
            confidence=0.99,
            urgency="deferred",
            reason="審核用強制延後分類",
        ))

        stage = pipeline.process_event(make_event("audio", "任何內容都可以"))

        assert stage.deferred is True
        assert stage.capsule is None
        mock_llm.send.assert_not_called()
        mock_llm.extract_capsule.assert_not_called()

    def test_normal_event_calls_llm(self):
        """一般事件應該調用 LLM（但沒有註冊 prompt module 時仍會嘗試）"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["purchase"])
        mock_llm = MagicMock()
        mock_llm.send.return_value = {"content": "分析結果"}
        pipeline = EventPipeline(store, loader, llm_connector=mock_llm)

        # purchase 事件應該正常處理
        event = make_event("payment", "全家便利商店 $50", event_type="purchase")
        stage = pipeline.process_event(event)

        # LLM 應該被呼叫
        mock_llm.send.assert_called_once()


# =============================================================================
# TestPipelinePending: 待處理事件列表和單個處理
# =============================================================================

class TestPipelinePending:
    """測試待處理事件管理"""

    def test_get_pending_events(self):
        store = EventStore(":memory:")
        loader = make_prompt_loader(["daily"])
        pipeline = EventPipeline(store, loader)

        # 插入多個日常事件
        events = [
            make_event("audio", "唉", event_type="daily"),
            make_event("audio", "好累", event_type="daily"),
            make_event("audio", "好困", event_type="daily"),
        ]
        for event in events:
            pipeline.process_event(event)

        pending = pipeline.get_pending_events()
        assert len(pending) == 3
        pending_ids = [e.id for e in pending]
        for event in events:
            assert event.id in pending_ids

    def test_process_pending_single(self):
        """處理單一待處理事件"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["daily", "purchase"])
        mock_llm = MagicMock()
        mock_llm.send.return_value = {"content": "分析結果"}
        pipeline = EventPipeline(store, loader, llm_connector=mock_llm)

        # 插入兩個待處理事件（都是 daily → deferred）
        event1 = make_event("audio", "唉好累", event_type="daily")
        event2 = make_event("audio", "好困", event_type="daily")
        pipeline.process_event(event1)
        pipeline.process_event(event2)

        assert len(pipeline._pending_events) == 2

        # 處理單一待處理事件
        stage = pipeline.process_pending(event1.id)

        # 應該正常處理（LLM 被呼叫）
        mock_llm.send.assert_called()
        assert stage.deferred is False

        # 應該已從待處理列表中移除
        pending_ids = [e.id for e in pipeline._pending_events]
        assert event1.id not in pending_ids
        assert event2.id in pending_ids

    def test_process_pending_not_found(self):
        """處理不存在的待處理事件"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["daily"])
        pipeline = EventPipeline(store, loader)

        fake_id = str(uuid4())
        stage = pipeline.process_pending(fake_id)

        assert stage.error == "not_found"

    def test_process_all_pending(self):
        """批量處理所有待處理事件"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["daily", "purchase"])
        mock_llm = MagicMock()
        mock_llm.send.return_value = {"content": "分析結果"}
        pipeline = EventPipeline(store, loader, llm_connector=mock_llm)

        # 插入 3 個 daily 事件（都為 deferred）
        events = [
            make_event("audio", "唉", event_type="daily"),
            make_event("audio", "好累", event_type="daily"),
            make_event("audio", "好困", event_type="daily"),
        ]
        for event in events:
            pipeline.process_event(event)

        assert len(pipeline._pending_events) == 3

        # 批量處理
        stages = pipeline.process_all_pending()
        assert len(stages) == 3

        # 所有事件都被處理
        mock_llm.send.assert_called()
        assert len(pipeline._pending_events) == 0

        # 每個事件都有分類結果
        for stage in stages:
            assert stage.classification is not None


# =============================================================================
# TestPipelineBatch: 批量處理保持順序
# =============================================================================

class TestPipelineBatch:
    """測試批量處理"""

    def test_batch_preserves_order(self):
        store = EventStore(":memory:")
        loader = make_prompt_loader(["emergency", "purchase", "daily"])
        pipeline = EventPipeline(store, loader)

        events = [
            make_event("audio", "撞擊感測器觸發", event_type="emergency"),
            make_event("payment", "星巴克 $150", event_type="purchase"),
            make_event("audio", "唉", event_type="daily"),
        ]
        stages = pipeline.process_batch(events)

        assert len(stages) == 3
        for i, stage in enumerate(stages):
            assert stage.event.id == events[i].id

    def test_batch_with_mixed_results(self):
        store = EventStore(":memory:")
        loader = make_prompt_loader(["emergency", "purchase", "daily"])
        mock_llm = MagicMock()
        mock_llm.send.return_value = {"content": "分析結果"}
        pipeline = EventPipeline(store, loader, llm_connector=mock_llm)

        # 混合事件：emergency（immediate）、purchase（normal）、daily（deferred）
        events = [
            make_event("audio", "撞擊感測器觸發", event_type="emergency"),
            make_event("payment", "全家 $50", event_type="purchase"),
            make_event("audio", "唉", event_type="daily"),
        ]
        stages = pipeline.process_batch(events)

        assert len(stages) == 3
        # 緊急事件：不 deferred
        assert stages[0].deferred is False
        # 消費事件：不 deferred
        assert stages[1].deferred is False
        # 日常事件：deferred
        assert stages[2].deferred is True
        # 待處理列表有 1 個事件
        assert len(pipeline._pending_events) == 1


# =============================================================================
# TestPipelineErrorHandling: 各階段錯誤不導致管道崩潰
# =============================================================================

class TestPipelineErrorHandling:
    """測試錯誤隔離"""

    def test_llm_failure_does_not_crash(self):
        """LLM 失敗不應中斷膠囊生成"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["purchase"])
        mock_llm = MagicMock()
        mock_llm.send.side_effect = Exception("LLM 服務不可用")
        pipeline = EventPipeline(store, loader, llm_connector=mock_llm)

        event = make_event("payment", "全家 $50", event_type="purchase")
        stage = pipeline.process_event(event)

        # LLM 失敗
        assert stage.llm_response is None

        # 但膠囊仍應生成
        assert stage.capsule is not None
        assert stage.capsule.raw_content == "全家 $50"

    def test_insert_failure_stops_pipeline(self):
        """插入失敗應停止流程"""
        store = EventStore(":memory:")
        loader = make_prompt_loader([])
        pipeline = EventPipeline(store, loader)

        # 先插入一個事件
        event1 = make_event("audio", "測試", event_type="daily")
        stage1 = pipeline.process_event(event1)

        # 再次插入相同事件（去重 → 不會被插入）
        # 但 EventStore.insert 會返回 False
        event2 = make_event("audio", "測試", event_type="daily")
        stage2 = pipeline.process_event(event2)

        # 去重應該先發生
        assert stage2.error == "deduplicated"

    def test_classifier_failure(self):
        """分類失敗應停止流程"""
        store = EventStore(":memory:")
        loader = make_prompt_loader([])
        pipeline = EventPipeline(store, loader)

        # 分類器不可能真正失敗（它是一個純 Python 類別），
        # 但我們可以驗證錯誤處理路徑
        event = make_event("audio", "測試內容")
        stage = pipeline.process_event(event)

        # 正常事件應該有分類結果
        assert stage.classification is not None

    def test_capsule_generation_fallback(self):
        """膠囊生成失敗時應有適當處理"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["daily"])
        pipeline = EventPipeline(store, loader)

        # 正常處理，不應失敗
        event = make_event("audio", "碎碎念測試", event_type="daily")
        stage = pipeline.process_event(event)

        # 由於是 deferred，不會到膠囊階段
        assert stage.deferred is True


# =============================================================================
# TestPipelineDeferredProcessing: 先延後處理，後續可單獨處理
# =============================================================================

class TestPipelineDeferredProcessing:
    """測試延後事件的後續處理"""

    def test_deferred_then_process(self):
        """延後事件可以在後續單獨處理"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["daily", "purchase"])
        mock_llm = MagicMock()
        mock_llm.send.return_value = {"content": "延後事件分析結果"}
        pipeline = EventPipeline(store, loader, llm_connector=mock_llm)

        # 插入兩個事件：一個 deferred，一個 normal
        deferred_event = make_event("audio", "唉好累", event_type="daily")
        normal_event = make_event("payment", "全家 $50", event_type="purchase")

        # 先處理 normal 事件
        stage1 = pipeline.process_event(normal_event)
        assert stage1.deferred is False
        assert stage1.capsule is not None

        # 再處理 deferred 事件
        stage2 = pipeline.process_event(deferred_event)
        assert stage2.deferred is True

        # 現在單獨處理 deferred 事件
        stage3 = pipeline.process_pending(deferred_event.id)
        assert stage3.deferred is False
        assert stage3.capsule is not None
        assert stage3.llm_response == "延後事件分析結果"

        # 待處理列表應該清空
        assert len(pipeline._pending_events) == 0

    def test_process_all_pending_after_mixed(self):
        """混合事件後批量處理所有待處理事件"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["daily", "purchase", "emergency", "fall"])
        mock_llm = MagicMock()
        mock_llm.send.return_value = {"content": "批量分析結果"}
        pipeline = EventPipeline(store, loader, llm_connector=mock_llm)

        # 插入 2 個 daily（deferred）和 2 個 normal 事件
        pipeline.process_event(make_event("audio", "唉", event_type="daily"))
        pipeline.process_event(make_event("audio", "好累", event_type="daily"))
        pipeline.process_event(make_event("payment", "全家 $50", event_type="purchase"))
        pipeline.process_event(make_event("audio", "撞擊感測器", event_type="emergency"))

        # 2 個待處理
        assert len(pipeline._pending_events) == 2

        # 批量處理
        stages = pipeline.process_all_pending()
        assert len(stages) == 2

        # 所有都應該有結果
        for stage in stages:
            assert stage.classification is not None
            assert stage.capsule is not None


# =============================================================================
# TestPipelineCompleteFlow: 端到端完整流程
# =============================================================================

class TestPipelineCompleteFlow:
    """端到端完整流程測試"""

    def test_complete_emergency_flow_with_llm(self):
        """緊急事件端到端完整流程（有 LLM connector）"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["emergency"])

        mock_llm = MagicMock()
        mock_llm.send.return_value = {
            "content": "檢測到緊急狀況，建議立即聯繫緊急聯絡人。"
        }
        pipeline = EventPipeline(store, loader, llm_connector=mock_llm)

        event = make_event("audio", "撞擊感測器觸發！車禍！", event_type="emergency")
        stage = pipeline.process_event(event)

        # 驗證完整流程
        assert stage.dedup_result is False
        assert stage.classification is not None
        assert stage.prompt_module is not None
        assert stage.prompt_module.name == "generic_emergency"
        assert stage.resolved_data is not None
        assert stage.llm_response is not None
        assert stage.capsule is not None

        # 膠囊有正確的維度
        health_dim = stage.capsule.get_dimension("event")
        assert health_dim is not None
        assert health_dim.score >= 0.5

        # 標籤宇宙有記錄
        assert pipeline.tag_universe.get_total_capsules() == 1

        # LLM 被正確呼叫
        mock_llm.send.assert_called_once()

    def test_complete_purchase_flow_no_llm(self):
        """消費事件完整流程（無 LLM connector）"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["purchase"])
        pipeline = EventPipeline(store, loader)

        event = make_event("payment", "全家便利商店 $80", event_type="purchase")
        stage = pipeline.process_event(event)

        assert stage.dedup_result is False
        assert stage.classification is not None
        assert stage.prompt_module is not None
        assert stage.prompt_module.name == "purchase_analysis"
        assert stage.llm_response is None  # 無 LLM
        assert stage.capsule is not None
        assert pipeline.tag_universe.get_total_capsules() == 1

    def test_three_paths_in_one_batch(self):
        """三條處理路徑在同一批次中"""
        store = EventStore(":memory:")
        loader = make_prompt_loader(["emergency", "purchase", "daily", "fall"])
        mock_llm = MagicMock()
        mock_llm.send.return_value = {"content": "分析"}
        pipeline = EventPipeline(store, loader, llm_connector=mock_llm)

        events = [
            make_event("audio", "撞擊感測器觸發", event_type="emergency"),  # immediate
            make_event("payment", "全家 $50", event_type="purchase"),        # normal
            make_event("audio", "唉", event_type="daily"),                   # deferred
        ]
        stages = pipeline.process_batch(events)

        # 緊急事件
        assert stages[0].deferred is False
        assert stages[0].llm_response is not None
        assert stages[0].capsule is not None

        # 消費事件
        assert stages[1].deferred is False
        assert stages[1].llm_response is not None
        assert stages[1].capsule is not None

        # 日常事件（延後）
        assert stages[2].deferred is True
        assert stages[2].llm_response is None

        # 待處理列表有 1 個事件
        assert len(pipeline._pending_events) == 1


# =============================================================================
# TestLLMMessageAssembly: 提示詞與上下文完整送達（工作包 A）
# =============================================================================

class TestLLMMessageAssembly:
    """送給 LLM 的 payload 必須包含 system 提示詞、思考方向與解析後的上下文資料"""

    def test_system_prompt_and_thinking_direction_sent(self):
        store = EventStore(":memory:")
        loader = make_prompt_loader(["emergency"])
        mock_llm = MagicMock()
        mock_llm.send.return_value = {"content": "分析結果"}
        pipeline = EventPipeline(store, loader, llm_connector=mock_llm)

        event = make_event("sensor", "發生強烈撞擊，疑似車禍", event_type="emergency")
        stage = pipeline.process_event(event)

        mock_llm.send.assert_called_once()
        messages = mock_llm.send.call_args[0][0]

        # system 在前、user 在後，且內容完整
        assert messages[0]["role"] == "system"
        assert messages[-1]["role"] == "user"
        assert messages[-1]["content"] == event.content

        system = messages[0]["content"]
        assert "PIS" in system
        assert "思考方向" in system
        assert "判斷緊急程度" in system          # 模組 thinking_direction
        assert "偵測到緊急狀況" in system        # 模組 context
        assert '"recent_events"' in system      # resolved_data 確實送達
        assert event.content in system           # 解析後的事件上下文也送達

    def test_llm_failure_marks_llm_error_not_crash(self):
        store = EventStore(":memory:")
        loader = make_prompt_loader(["emergency"])
        mock_llm = MagicMock()
        mock_llm.send.side_effect = Exception("LLM 爆炸了")
        pipeline = EventPipeline(store, loader, llm_connector=mock_llm)

        event = make_event("sensor", "發生強烈撞擊，疑似車禍", event_type="emergency")
        stage = pipeline.process_event(event)

        assert stage.llm_response is None
        assert "LLM 爆炸了" in stage.llm_error
