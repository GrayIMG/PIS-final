"""P1-03 事件去重邏輯測試

合格標準：
- 支付通知：同筆交易去重（支付軟體觸發去重，銀行/簡訊推送記錄首次）
- 位置移動：移動超過 50~100 公尺才記錄，同一地點 20 分鐘內不重複
- 碎碎念：用戶自言自語多次，簡易判斷為同一事件，只觸發一次
- 去重窗口可配置（按事件類型）
"""

import pytest
import sys

sys.path.insert(0, "src")

from pis.core.event import Event, EventStore
from pis.core.dedup import DedupEngine, DedupConfig


class TestDedupConfig:
    """測試去重配置"""

    def test_default_config(self):
        config = DedupConfig()
        assert config.payment_window_minutes == 5
        assert config.location_window_minutes == 20
        assert config.location_min_distance_m == 50.0
        assert config.conversation_window_minutes == 10
        assert config.conversation_similarity_threshold == 0.7

    def test_custom_config(self):
        config = DedupConfig(
            payment_window_minutes=10,
            location_window_minutes=30,
            location_min_distance_m=100.0,
            conversation_window_minutes=15,
            conversation_similarity_threshold=0.8,
        )
        assert config.payment_window_minutes == 10
        assert config.location_window_minutes == 30
        assert config.location_min_distance_m == 100.0
        assert config.conversation_window_minutes == 15
        assert config.conversation_similarity_threshold == 0.8


class TestDedupEnginePaymentDedup:
    """測試支付通知去重"""

    def test_payment_first_time_allowed(self):
        store = EventStore(":memory:")
        engine = DedupEngine(store)
        event = Event.create(
            source="payment",
            content="霸王茶姬 55元",
            event_type="purchase",
        )
        assert engine.check(event) is False  # 第一次 → 允許

    def test_payment_duplicate_within_window_rejected(self):
        store = EventStore(":memory:")
        engine = DedupEngine(store)

        # 插入第一筆
        event1 = Event.create(
            source="payment",
            content="霸王茶姬 55元",
            event_type="purchase",
            timestamp="2026-06-21T15:00:00+00:00",
        )
        store.insert(event1)

        # 插入第二筆（相同 dedup_key）
        event2 = Event.create(
            source="payment",
            content="霸王茶姬 55元",
            event_type="purchase",
            timestamp="2026-06-21T15:03:00+00:00",  # 3 分鐘後
        )
        assert engine.check(event2) is True  # 窗口內 → 去重

    def test_payment_duplicate_after_window_allowed(self):
        store = EventStore(":memory:")
        engine = DedupEngine(store)

        # 插入第一筆
        event1 = Event.create(
            source="payment",
            content="霸王茶姬 55元",
            event_type="purchase",
            timestamp="2026-06-21T15:00:00+00:00",
        )
        store.insert(event1)

        # 插入第二筆（超過 5 分鐘窗口）
        event2 = Event.create(
            source="payment",
            content="霸王茶姬 55元",
            event_type="purchase",
            timestamp="2026-06-21T15:06:00+00:00",  # 6 分鐘後
        )
        assert engine.check(event2) is False  # 窗口外 → 允許


class TestDedupEngineConversationDedup:
    """測試碎碎念去重"""

    def test_conversation_first_time_allowed(self):
        store = EventStore(":memory:")
        engine = DedupEngine(store)
        event = Event.create(
            source="audio",
            content="今天天氣真好",
            event_type="daily",
        )
        assert engine.check(event) is False  # 第一次 → 允許

    def test_conversation_similar_within_window_rejected(self):
        store = EventStore(":memory:")
        engine = DedupEngine(store)

        # 插入第一筆
        event1 = Event.create(
            source="audio",
            content="今天天氣真好",
            event_type="daily",
            timestamp="2026-06-21T15:00:00+00:00",
        )
        store.insert(event1)

        # 插入第二筆（相似內容，在窗口內）
        event2 = Event.create(
            source="audio",
            content="今天天氣真好啊",
            event_type="daily",
            timestamp="2026-06-21T15:05:00+00:00",  # 5 分鐘後
        )
        assert engine.check(event2) is True  # 窗口內且相似 → 去重

    def test_conversation_different_content_allowed(self):
        store = EventStore(":memory:")
        engine = DedupEngine(store)

        # 插入第一筆
        event1 = Event.create(
            source="audio",
            content="今天天氣真好",
            event_type="daily",
            timestamp="2026-06-21T15:00:00+00:00",
        )
        store.insert(event1)

        # 插入第二筆（完全不同內容）
        event2 = Event.create(
            source="audio",
            content="好累啊，今天工作好多",
            event_type="daily",
            timestamp="2026-06-21T15:05:00+00:00",
        )
        assert engine.check(event2) is False  # 不相似 → 允許


class TestDedupEngineCalculateSimilarity:
    """測試相似度計算"""

    def test_exact_match(self):
        similarity = DedupEngine._calculate_similarity("你好", "你好")
        assert similarity == 1.0

    def test_substring_match(self):
        similarity = DedupEngine._calculate_similarity("你好", "你好嗎")
        assert similarity == 1.0  # "你好" 在 "你好嗎" 中

    def test_no_match(self):
        similarity = DedupEngine._calculate_similarity("你好", "晚安")
        assert similarity < 0.5

    def test_empty_content(self):
        similarity = DedupEngine._calculate_similarity("", "你好")
        assert similarity == 0.0


class TestDedupEngineCheck:
    """測試去重引擎主檢查方法"""

    def test_non_dedup_event_types_allowed(self):
        """非去重事件類型直接允許"""
        store = EventStore(":memory:")
        engine = DedupEngine(store)

        # 緊急事件不進行去重
        event = Event.create(
            source="audio",
            content="緊急！撞擊！",
            event_type="emergency",
        )
        assert engine.check(event) is False

    def test_custom_config_applied(self):
        """自定義配置生效"""
        store = EventStore(":memory:")
        config = DedupConfig(conversation_window_minutes=1)
        engine = DedupEngine(store, config)
        event = Event.create(
            source="audio",
            content="測試",
            event_type="daily",
        )
        assert engine.check(event) is False
        assert engine.config.conversation_window_minutes == 1
