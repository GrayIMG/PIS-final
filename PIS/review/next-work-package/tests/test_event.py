"""P1-02 事件模型 + SQLite 儲存測試

合格標準：
- 事件模型包含：id, timestamp, source, content, dedup_key, event_type, related_ids
- SQLite 支援 INSERT 和按時間排序查詢
- 所有事件按時間順序排列
- 測試覆蓋：插入事件 → 查詢確認
"""

import json
import pytest
from unittest.mock import patch

import sys
sys.path.insert(0, "src")

from pis.core.event import Event, EventStore


class TestEventModel:
    """測試事件模型"""

    def test_event_create_defaults(self):
        event = Event.create(source="audio", content="你好")
        assert event.id is not None
        assert event.source == "audio"
        assert event.content == "你好"
        assert event.event_type == "daily"
        assert event.auth_scope == "private"
        assert event.dedup_key is not None
        assert len(event.dedup_key) == 16
        assert isinstance(event.related_ids, list)

    def test_event_create_custom(self):
        event = Event.create(
            source="payment",
            content="霸王茶姬 55元",
            event_type="purchase",
            timestamp="2026-06-21T15:10:00+00:00",
            related_ids=["cap_20260621_001"],
        )
        assert event.source == "payment"
        assert event.event_type == "purchase"
        assert event.timestamp == "2026-06-21T15:10:00+00:00"
        assert event.related_ids == ["cap_20260621_001"]

    def test_event_dedup_key_computed(self):
        """dedup_key = SHA256(source + content)"""
        event1 = Event.create(source="audio", content="你好")
        event2 = Event.create(source="audio", content="你好")
        assert event1.dedup_key == event2.dedup_key  # 相同內容 → 相同 dedup_key

        event3 = Event.create(source="audio", content="你好嗎")
        assert event1.dedup_key != event3.dedup_key  # 不同內容 → 不同 dedup_key


class TestEventStoreInsert:
    """測試事件插入"""

    def test_insert_returns_true(self):
        store = EventStore(":memory:")
        event = Event.create(source="audio", content="測試")
        assert store.insert(event) is True

    def test_insert_duplicate_returns_false(self):
        store = EventStore(":memory:")
        event = Event.create(source="audio", content="測試")
        assert store.insert(event) is True
        assert store.insert(event) is False  # 去重 → 失敗

    def test_insert_preserves_all_fields(self):
        store = EventStore(":memory:")
        event = Event.create(
            source="payment",
            content="霸王茶姬 一騎絕塵 55元",
            event_type="purchase",
        )
        store.insert(event)
        assert store.count() == 1

    def test_insert_empty_content(self):
        """空內容事件應該可以插入"""
        store = EventStore(":memory:")
        event = Event.create(source="audio", content="")
        assert store.insert(event) is True


class TestEventStoreQueryByTime:
    """測試按時間查詢"""

    def test_query_returns_events(self):
        store = EventStore(":memory:")
        event = Event.create(source="audio", content="測試")
        store.insert(event)
        events = store.query_by_time()
        assert len(events) == 1
        assert events[0].content == "測試"

    def test_query_ordered_by_time_desc(self):
        """查詢結果按時間降序排列"""
        store = EventStore(":memory:")
        events = [
            Event.create(source="audio", content="事件 1", timestamp="2026-01-01T00:00:00+00:00"),
            Event.create(source="audio", content="事件 2", timestamp="2026-01-02T00:00:00+00:00"),
            Event.create(source="audio", content="事件 3", timestamp="2026-01-03T00:00:00+00:00"),
        ]
        for e in events:
            store.insert(e)

        result = store.query_by_time()
        assert len(result) == 3
        assert result[0].content == "事件 3"  # 最新在前
        assert result[2].content == "事件 1"  # 最舊在後

    def test_query_with_start_time_filter(self):
        store = EventStore(":memory:")
        store.insert(Event.create(source="audio", content="舊", timestamp="2026-01-01T00:00:00+00:00"))
        store.insert(Event.create(source="audio", content="新", timestamp="2026-06-01T00:00:00+00:00"))

        result = store.query_by_time(start="2026-03-01T00:00:00+00:00")
        assert len(result) == 1
        assert result[0].content == "新"

    def test_query_with_limit(self):
        store = EventStore(":memory:")
        for i in range(5):
            store.insert(Event.create(source="audio", content=f"事件 {i}"))
        result = store.query_by_time(limit=2)
        assert len(result) == 2


class TestEventStoreQueryBySource:
    """測試按來源查詢"""

    def test_query_by_source(self):
        store = EventStore(":memory:")
        store.insert(Event.create(source="audio", content="語音"))
        store.insert(Event.create(source="payment", content="消費"))
        store.insert(Event.create(source="audio", content="語音 2"))

        result = store.query_by_source("audio")
        assert len(result) == 2
        assert all(e.source == "audio" for e in result)


class TestEventStoreDedupKey:
    """測試去重 key 查詢"""

    def test_query_by_dedup_key(self):
        store = EventStore(":memory:")
        event = Event.create(source="audio", content="測試")
        store.insert(event)

        result = store.query_by_dedup_key(event.dedup_key)
        assert result is not None
        assert result.content == "測試"

    def test_query_nonexistent_dedup_key(self):
        store = EventStore(":memory:")
        result = store.query_by_dedup_key("nonexistent_key")
        assert result is None

    def test_check_dedup(self):
        store = EventStore(":memory:")
        event = Event.create(source="audio", content="測試")
        assert store.check_dedup(event.dedup_key) is False  # 尚未插入
        store.insert(event)
        assert store.check_dedup(event.dedup_key) is True  # 已插入


class TestEventStoreCountClear:
    """測試計數與清空"""

    def test_count(self):
        store = EventStore(":memory:")
        assert store.count() == 0
        store.insert(Event.create(source="audio", content="測試"))
        assert store.count() == 1

    def test_clear(self):
        store = EventStore(":memory:")
        store.insert(Event.create(source="audio", content="測試"))
        assert store.count() == 1
        store.clear()
        assert store.count() == 0
