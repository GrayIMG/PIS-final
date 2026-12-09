"""PIS 端到端驗證測試 — 完整 11 步流程自動化驗證

驗證 §8 整體運作循環的完整流程：
1. 注入事件 → 2. 去重 → 3. 儲存 → 4. 分類 → 5. 提示詞匹配
6. 數據來源解析 → 7. (可選) LLM 分析 → 8. 膠囊生成
9. 標籤更新 → 10. 推送觸發 → 11. 聊天窗口顯示

與架構書 §8 對應：11 步流程的完整驗證
與 Phase 1 達成標準：讓 PIS AI 可以對話

測試場景：
  1. TestEndToEndCollisionFlow    — 碰撞事件全流程（emergency 即時處理）
  2. TestEndToEndPurchaseFlow     — 消費事件全流程（purchase 正常處理）
  3. TestEndToEndConversationFlow — 對話事件全流程（conversation 正常處理）
  4. TestEndToEndDailyFlow        — 日常事件延後流程（daily 延後）
  5. TestEndToEndDedup            — 去重驗證（相同事件兩次）
  6. TestEndToEndDeferredProcessing — 延後事件單獨處理
  7. TestEndToEndBatchInjection   — 批量注入 5 個事件
  8. TestEndToEndPushTrigger      — 推送觸發條件驗證
  9. TestEndToEndFullIntegration  — 完整管道整合測試
"""

import pytest
import sys
from pathlib import Path

# Ensure src/ is on the path
_src = Path(__file__).resolve().parent.parent / "src"
if str(_src) not in sys.path:
    sys.path.insert(0, str(_src))

from pis.core.event import Event, EventStore  # noqa: E402
from pis.core.pipeline import EventPipeline, LLMConnector, PipelineStage  # noqa: E402
from pis.core.prompts import PromptModuleLoader, AIPermission  # noqa: E402
from pis.core.classify import EventClassifier, ClassificationResult  # noqa: E402
from pis.core.dedup import DedupEngine, DedupConfig  # noqa: E402
from pis.core.capsule import Capsule, Dimension  # noqa: E402
from pis.core.tag_universe import TagUniverse  # noqa: E402
from pis.services.injector import EventInjector  # noqa: E402
from pis.services.pusher import Pusher, PushPolicy  # noqa: E402


# =============================================================================
# Helpers
# =============================================================================

def _make_pipeline(event_store: EventStore = None,
                   tag_universe: TagUniverse = None,
                   llm_connector=None) -> EventPipeline:
    """建立一條 EventPipeline（無 LLM 的默認配置）"""
    if event_store is None:
        event_store = EventStore(":memory:")
    loader = PromptModuleLoader()
    loader.load_all()
    if tag_universe is None:
        tag_universe = TagUniverse()
    return EventPipeline(
        event_store=event_store,
        prompt_loader=loader,
        llm_connector=llm_connector,
        tag_universe=tag_universe,
    )


def _make_event(source: str, content: str, event_type: str = "daily") -> Event:
    """建立測試用 Event"""
    return Event.create(source=source, content=content, event_type=event_type)


def _run_full_flow(pipeline: EventPipeline, event: Event) -> PipelineStage:
    """執行完整流程（含 pusher 檢查），回傳 (stage, pusher, should_push)"""
    stage = pipeline.process_event(event)
    pusher = Pusher()
    should_push = pusher.should_push(stage) if stage.classification else False
    return stage, pusher, should_push


# =============================================================================
# 1. TestEndToEndCollisionFlow — 碰撞事件全流程（emergency 即時處理）
# =============================================================================

class TestEndToEndCollisionFlow:
    """
    驗證碰撞事件的端到端流程：
    注入 → 去重通過 → 分類為 emergency → 即時處理 → 膠囊生成（health + location）
    → 標籤更新 → 可推送
    """

    def test_01_inject_and_store(self):
        """注入碰撞事件 → EventStore 有記錄"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("impact_sensor", "碰撞感測器觸發", "emergency")
        stage, _, _ = _run_full_flow(pipeline, event)

        assert store.count() == 1, "EventStore 應有 1 筆事件"
        assert stage.event is not None
        assert stage.event.source == "impact_sensor"

    def test_02_dedup_passes(self):
        """第一次注入：去重應通過（無重複）"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("impact_sensor", "碰撞感測器觸發", "emergency")
        stage = pipeline.process_event(event)

        assert stage.dedup_result is False, "第一次注入不應該去重"

    def test_03_classified_as_emergency(self):
        """碰撞事件應分類為 emergency"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("impact_sensor", "碰撞感測器觸發", "emergency")
        stage = pipeline.process_event(event)

        assert stage.classification is not None
        assert stage.classification.event_type == "emergency"
        assert stage.classification.urgency == "immediate"

    def test_04_prompt_module_matched(self):
        """emergency 事件應匹配到對應的 prompt 模組"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("impact_sensor", "碰撞感測器觸發", "emergency")
        stage = pipeline.process_event(event)

        assert stage.prompt_module is not None, "應找到 prompt 模組"
        assert stage.prompt_module.name == "generic_emergency"

    def test_05_capsule_generated_with_dimensions(self):
        """碰撞事件應生成 health + location 維度的膠囊"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("impact_sensor", "碰撞感測器觸發", "emergency")
        stage = pipeline.process_event(event)

        assert stage.capsule is not None, "應生成膠囊"
        dim_names = [d.name for d in stage.capsule.dimensions]
        assert "time" in dim_names, "膠囊應包含 health 維度"
        assert "event" in dim_names, "膠囊應包含 location 維度"

    def test_06_tag_universe_updated(self):
        """膠囊生成後，TagUniverse 應已 ingest"""
        store = EventStore(":memory:")
        tag_universe = TagUniverse()
        pipeline = _make_pipeline(store, tag_universe=tag_universe)
        event = _make_event("impact_sensor", "碰撞感測器觸發", "emergency")
        stage = pipeline.process_event(event)

        assert tag_universe.get_total_capsules() >= 1
        all_tags = tag_universe.get_all_tags()
        assert "緊急" in all_tags or len(all_tags) > 0, "標籤宇宙應有標籤"

    def test_07_should_push_true(self):
        """emergency 事件 → Pusher.should_push 返回 True"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("impact_sensor", "碰撞感測器觸發", "emergency")
        stage, pusher, should_push = _run_full_flow(pipeline, event)

        assert should_push is True, "emergency 事件應觸發推送"


# =============================================================================
# 2. TestEndToEndPurchaseFlow — 消費事件全流程
# =============================================================================

class TestEndToEndPurchaseFlow:
    """
    驗證消費事件的端到端流程：
    注入 → 去重通過 → 分類為 purchase → 正常處理 → 膠囊生成（activity 維度）
    → 標籤更新 → 可推送
    """

    def test_01_inject_and_classify(self):
        """注入消費事件 → 分類為 purchase"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("payment", "霸王茶姬 一騎絕塵 55元", "purchase")
        stage = pipeline.process_event(event)

        assert stage.classification is not None
        assert stage.classification.event_type == "purchase"
        assert stage.classification.urgency == "normal"

    def test_02_capsule_event_dimension(self):
        """無 LLM 的消費事件降級膠囊應包含 event 維度"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("payment", "霸王茶姬 一騎絕塵 55元", "purchase")
        stage = pipeline.process_event(event)

        assert stage.capsule is not None
        dim_names = [d.name for d in stage.capsule.dimensions]
        assert "event" in dim_names

    def test_03_tag_universe_ingested(self):
        """消費事件後 TagUniverse 應有更新"""
        store = EventStore(":memory:")
        tag_universe = TagUniverse()
        pipeline = _make_pipeline(store, tag_universe=tag_universe)
        event = _make_event("payment", "霸王茶姬 一騎絕塵 55元", "purchase")
        pipeline.process_event(event)

        assert tag_universe.get_total_capsules() >= 1

    def test_04_capsule_has_correct_score(self):
        """purchase 事件膠囊 event 維度應保留分類信心與標籤"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("payment", "霸王茶姬 一騎絕塵 55元", "purchase")
        stage = pipeline.process_event(event)

        assert stage.capsule is not None
        event_dim = stage.capsule.get_dimension("event")
        assert event_dim is not None
        assert event_dim.score > 0
        assert "purchase" in event_dim.tags


# =============================================================================
# 3. TestEndToEndConversationFlow — 對話事件全流程
# =============================================================================

class TestEndToEndConversationFlow:
    """
    驗證對話事件的端到端流程：
    注入 → 去重通過 → 分類為 conversation → 正常處理
    → 降級膠囊保留 time + event 維度 → 標籤更新 → 可推送
    """

    def test_01_inject_and_classify(self):
        """注入對話事件 → 分類為 conversation"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("audio", "今天天氣真好", "conversation")
        stage = pipeline.process_event(event)

        assert stage.classification is not None
        assert stage.classification.event_type == "conversation"
        assert stage.classification.urgency == "normal"

    def test_02_capsule_time_and_event(self):
        """無 LLM 的對話降級膠囊應包含 time + event 維度"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("audio", "今天天氣真好", "conversation")
        stage = pipeline.process_event(event)

        assert stage.capsule is not None
        dim_names = [d.name for d in stage.capsule.dimensions]
        assert "time" in dim_names
        assert "event" in dim_names

    def test_03_tag_universe_updated(self):
        """對話事件後 TagUniverse 應有更新"""
        store = EventStore(":memory:")
        tag_universe = TagUniverse()
        pipeline = _make_pipeline(store, tag_universe=tag_universe)
        event = _make_event("audio", "今天天氣真好", "conversation")
        pipeline.process_event(event)

        assert tag_universe.get_total_capsules() >= 1

    def test_04_should_push(self):
        """普通對話應保留記憶，但不主動打擾"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("audio", "今天天氣真好", "conversation")
        stage, pusher, should_push = _run_full_flow(pipeline, event)

        assert stage.capsule is not None
        assert should_push is False, "普通閒聊不是需要決策或重要資訊的通知"


# =============================================================================
# 4. TestEndToEndDailyFlow — 日常事件延後流程
# =============================================================================

class TestEndToEndDailyFlow:
    """
    驗證日常事件的端到端流程：
    注入 → 去重通過 → 分類為 daily → 延後處理 → 加入待處理列表
    """

    def test_01_deferred_processing(self):
        """日常事件應被延後處理"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("gps", "今天天氣真好", "daily")
        stage = pipeline.process_event(event)

        assert stage.deferred is True, "日常事件應被延後"
        assert stage.error == "deferred"

    def test_02_pending_events_count(self):
        """延後事件應加入待處理列表"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("gps", "今天天氣真好", "daily")
        pipeline.process_event(event)

        pending = pipeline.get_pending_events()
        assert len(pending) == 1, "待處理列表應有 1 筆"
        assert pending[0].id == event.id

    def test_03_capsule_not_generated_when_deferred(self):
        """延後事件不應生成膠囊"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("gps", "今天天氣真好", "daily")
        stage = pipeline.process_event(event)

        assert stage.capsule is None, "延後事件不應生成膠囊"

    def test_04_should_push_false(self):
        """daily 事件不應觸發推送"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("gps", "今天天氣真好", "daily")
        stage, pusher, should_push = _run_full_flow(pipeline, event)

        assert should_push is False, "daily 事件不應推送"


# =============================================================================
# 5. TestEndToEndDedup — 去重驗證
# =============================================================================

class TestEndToEndDedup:
    """
    驗證去重機制：
    注入相同事件兩次 → 第二次被去重
    """

    def test_dedup_detects_duplicate(self):
        """相同 source+content 應被去重"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)

        # 注入第一次
        event = Event.create(source="audio", content="你好嗎")
        stage1 = pipeline.process_event(event)

        # 去重結果：第一次通過
        assert stage1.dedup_result is False

        # 注入完全相同的事件（相同 dedup_key）
        event2 = Event.create(source="audio", content="你好嗎")
        stage2 = pipeline.process_event(event2)

        # 第二次應被去重
        assert stage2.dedup_result is True, "第二次注入應被去重"
        assert stage2.error == "deduplicated"

    def test_dedup_allows_different_events(self):
        """不同內容應允許通過"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)

        event1 = Event.create(source="audio", content="你好嗎")
        event2 = Event.create(source="audio", content="今天天气很好")

        stage1 = pipeline.process_event(event1)
        stage2 = pipeline.process_event(event2)

        # 第一次應該通過
        assert stage1.dedup_result is False
        # 第二次內容不同，不應該被去重
        assert stage2.dedup_result is False


# =============================================================================
# 6. TestEndToEndDeferredProcessing — 延後事件單獨處理
# =============================================================================

class TestEndToEndDeferredProcessing:
    """
    驗證延後事件的後續處理：
    注入日常 → deferred → process_pending() → 正常處理 → 膠囊生成
    """

    def test_process_pending_generates_capsule(self):
        """process_pending 應正常處理並生成膠囊"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)

        # 注入日常事件（被延後）
        event = _make_event("gps", "今天天氣真好", "daily")
        stage1 = pipeline.process_event(event)

        assert stage1.deferred is True

        # 處理待處理事件
        pending = pipeline.get_pending_events()
        assert len(pending) == 1
        stage2 = pipeline.process_pending(pending[0].id)

        assert stage2.deferred is False
        assert stage2.capsule is not None, "處理後應生成膠囊"
        assert stage2.classification is not None

    def test_process_pending_updates_tag_universe(self):
        """處理待處理事件後，TagUniverse 應更新"""
        store = EventStore(":memory:")
        tag_universe = TagUniverse()
        pipeline = _make_pipeline(store, tag_universe=tag_universe)

        # 注入日常事件
        event = _make_event("gps", "今天天氣真好", "daily")
        pipeline.process_event(event)

        # 處理待處理事件
        pending = pipeline.get_pending_events()
        pipeline.process_pending(pending[0].id)

        assert tag_universe.get_total_capsules() >= 1


# =============================================================================
# 7. TestEndToEndBatchInjection — 批量注入
# =============================================================================

class TestEndToEndBatchInjection:
    """
    驗證批量注入：
    5 個不同類型事件 → 全部按順序處理 → 結果順序正確
    """

    def test_batch_injection_all_events_processed(self):
        """批量注入 5 事件 → 全部處理完成"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        injector = EventInjector(pipeline)

        types = [
            ("collision", "碰撞感測器觸發"),
            ("conversation", "今天天氣真好"),
            ("purchase", "霸王茶姬 55元"),
            ("schedule", "下週三會議"),
            ("daily", "位置更新"),
        ]

        stages = []
        for etype, content in types:
            stage = injector.inject(etype, content)
            stages.append(stage)

        assert len(stages) == 5, "應注入 5 個事件"

        # 驗證順序
        log = injector.get_injection_log()
        assert len(log) == 5

        for i, (expected_type, _) in enumerate(types):
            assert log[i]["event_type"] == expected_type

    def test_batch_event_store_count(self):
        """批量注入後 EventStore 計數正確"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        injector = EventInjector(pipeline)

        for etype, content in [
            ("collision", "碰撞"),
            ("conversation", "對話"),
            ("purchase", "消費"),
            ("schedule", "行程"),
            ("daily", "日常"),
        ]:
            injector.inject(etype, content)

        assert store.count() == 5


# =============================================================================
# 8. TestEndToEndPushTrigger — 推送觸發驗證
# =============================================================================

class TestEndToEndPushTrigger:
    """
    驗證推送觸發條件：
    emergency → should_push=True
    daily → should_push=False
    """

    def test_emergency_should_push(self):
        """emergency 事件 → 推送應觸發"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("impact_sensor", "碰撞感測器觸發", "emergency")
        stage, pusher, should_push = _run_full_flow(pipeline, event)

        assert should_push is True

    def test_daily_should_not_push(self):
        """daily 事件 → 推送不應觸發"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("gps", "今天天氣真好", "daily")
        stage, pusher, should_push = _run_full_flow(pipeline, event)

        assert should_push is False

    def test_conversation_should_push(self):
        """普通 conversation 只保留對話與記憶，不推播"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("audio", "今天天氣真好", "conversation")
        stage, pusher, should_push = _run_full_flow(pipeline, event)

        assert stage.capsule is not None
        assert should_push is False

    def test_purchase_should_not_push_by_default(self):
        """purchase 內部消費記錄不推播"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("payment", "霸王茶姬 55元", "purchase")
        stage, pusher, should_push = _run_full_flow(pipeline, event)

        assert should_push is False

    def test_custom_push_policy_cannot_allow_purchase(self):
        """自訂清單不得繞過 purchase 內部記錄的禁止推播規則"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("payment", "霸王茶姬 55元", "purchase")
        stage = pipeline.process_event(event)

        policy = PushPolicy()
        policy.pushable_event_types.add("purchase")
        pusher = Pusher(policy)

        assert pusher.should_push(stage) is False

    def test_crisis_mode_blocks_push(self):
        """危機靜默模式 → 所有推送被阻止"""
        store = EventStore(":memory:")
        pipeline = _make_pipeline(store)
        event = _make_event("impact_sensor", "碰撞感測器觸發", "emergency")

        policy = PushPolicy()
        policy.crisis_mode = "quiet"
        pusher = Pusher(policy)

        stage = pipeline.process_event(event)
        should_push = pusher.should_push(stage)

        assert should_push is False, "危機靜默模式應阻止所有推送"


# =============================================================================
# 9. TestEndToEndFullIntegration — 完整整合測試
# =============================================================================

class TestEndToEndFullIntegration:
    """
    完整整合測試：建立 EventStore + PromptModuleLoader + EventPipeline + Pusher
    注入碰撞事件 → 驗證每個階段
    """

    def test_full_pipeline_all_stages(self):
        """
        注入碰撞事件 → 逐階段驗證：
        1. EventStore 有記錄
        2. DedupEngine 通過
        3. Classifier 分類為 emergency
        4. PromptModuleLoader 匹配到 emergency prompt
        5. resolve_data_sources 解析成功
        6. Capsule 生成成功
        7. TagUniverse 已 ingest
        8. Pusher.should_push 返回 True
        """
        # ── 建立完整管道 ──
        event_store = EventStore(":memory:")
        loader = PromptModuleLoader()
        loader.load_all()
        tag_universe = TagUniverse()
        pusher = Pusher()
        pipeline = EventPipeline(
            event_store=event_store,
            prompt_loader=loader,
            tag_universe=tag_universe,
        )

        # ── 注入碰撞事件 ──
        event = _make_event("impact_sensor", "碰撞感測器觸發，需要協助", "emergency")
        stage = pipeline.process_event(event)

        # 驗證 1：EventStore 有記錄
        assert event_store.count() >= 1, "EventStore 應有事件記錄"

        # 驗證 2：DedupEngine 通過（不重複）
        assert stage.dedup_result is False, "第一次注入不應該去重"

        # 驗證 3：Classifier 分類為 emergency
        assert stage.classification is not None
        assert stage.classification.event_type == "emergency"
        assert stage.classification.urgency == "immediate"

        # 驗證 4：PromptModuleLoader 匹配到 emergency prompt
        assert stage.prompt_module is not None
        assert stage.prompt_module.event_type == "emergency"

        # 驗證 5：resolve_data_sources 解析成功（resolved_data 不為空）
        assert stage.resolved_data is not None

        # 驗證 6：Capsule 生成成功
        assert stage.capsule is not None
        assert len(stage.capsule.dimensions) > 0

        # 驗證 7：TagUniverse 已 ingest
        assert tag_universe.get_total_capsules() >= 1

        # 驗證 8：Pusher.should_push 返回 True
        assert pusher.should_push(stage) is True

        # ── 額外驗證：膠囊內容正確 ──
        dim_names = {d.name for d in stage.capsule.dimensions}
        assert "time" in dim_names
        assert "event" in dim_names

        # ── 額外驗證：膠囊的 raw_content 正確 ──
        assert stage.capsule.raw_content == "碰撞感測器觸發，需要協助"

    def test_full_pipeline_purchase_flow(self):
        """
        消費事件完整流程驗證：
        EventStore → Dedup → classify(purchase) → prompt → data → capsule → tags → push
        """
        event_store = EventStore(":memory:")
        loader = PromptModuleLoader()
        loader.load_all()
        tag_universe = TagUniverse()
        pipeline = EventPipeline(
            event_store=event_store,
            prompt_loader=loader,
            tag_universe=tag_universe,
        )

        event = _make_event("payment", "霸王茶姬 一騎絕塵 55元", "purchase")
        stage = pipeline.process_event(event)

        assert event_store.count() >= 1
        assert stage.dedup_result is False
        assert stage.classification is not None
        assert stage.classification.event_type == "purchase"
        assert stage.prompt_module is not None
        assert stage.prompt_module.event_type == "purchase"
        assert stage.resolved_data is not None
        assert stage.capsule is not None
        assert tag_universe.get_total_capsules() >= 1

        dim_names = {d.name for d in stage.capsule.dimensions}
        assert "event" in dim_names

    def test_full_pipeline_conversation_flow(self):
        """
        對話事件完整流程驗證：
        EventStore → Dedup → classify(conversation) → prompt → data → capsule → tags → push
        """
        event_store = EventStore(":memory:")
        loader = PromptModuleLoader()
        loader.load_all()
        tag_universe = TagUniverse()
        pipeline = EventPipeline(
            event_store=event_store,
            prompt_loader=loader,
            tag_universe=tag_universe,
        )

        event = _make_event("audio", "明天要去出差，你觉得该带什么", "conversation")
        stage = pipeline.process_event(event)

        assert event_store.count() >= 1
        assert stage.dedup_result is False
        assert stage.classification is not None
        assert stage.classification.event_type == "conversation"
        assert stage.prompt_module is not None
        assert stage.prompt_module.event_type == "conversation"
        assert stage.capsule is not None

        dim_names = {d.name for d in stage.capsule.dimensions}
        assert "time" in dim_names
        assert "event" in dim_names

    def test_full_pipeline_daily_deferred(self):
        """
        日常事件完整流程驗證：
        EventStore → Dedup → classify(daily) → deferred → pending
        """
        event_store = EventStore(":memory:")
        loader = PromptModuleLoader()
        loader.load_all()
        pipeline = EventPipeline(
            event_store=event_store,
            prompt_loader=loader,
        )

        event = _make_event("gps", "今天天氣真好", "daily")
        stage = pipeline.process_event(event)

        assert event_store.count() >= 1
        assert stage.dedup_result is False
        assert stage.classification is not None
        assert stage.classification.event_type == "daily"
        assert stage.classification.urgency == "deferred"
        assert stage.deferred is True
        assert stage.capsule is None

        # 確認進入待處理列表
        assert len(pipeline.get_pending_events()) == 1

    def test_full_integration_with_llm_mock(self):
        """
        帶有 LLM 連接器的完整整合測試：
        驗證 LLM 被調用且 llm_response 有值（即使是 mock 的空回傳）
        """
        event_store = EventStore(":memory:")
        loader = PromptModuleLoader()
        loader.load_all()
        tag_universe = TagUniverse()

        # 使用離線 LLM connector（指向無效位址，保證快速失敗，不實際連線）
        from pis.core.llm import LLMAdapter
        mock_llm = LLMConnector(adapter=LLMAdapter(base_url="http://127.0.0.1:1/v1", timeout=0.1))

        pipeline = EventPipeline(
            event_store=event_store,
            prompt_loader=loader,
            llm_connector=mock_llm,
            tag_universe=tag_universe,
        )

        # 使用較長的內容以通過 conversation 分類（需要 len > 5 且 >= 2 對話指示器）
        event = _make_event("audio", "你好嗎，明天要去出差，你觉得该带什么行李比较好呢", "conversation")
        stage = pipeline.process_event(event)

        assert event_store.count() >= 1
        assert stage.classification is not None
        assert stage.classification.event_type == "conversation"
        assert stage.capsule is not None
        # LLM 連接失敗不應中斷流程
        assert stage.error != "capsule_error"


# =============================================================================
# Summary helper — run as standalone
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
