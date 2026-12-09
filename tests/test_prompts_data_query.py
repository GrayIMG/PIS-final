"""P1-07-2 提示詞模組：DataContext + resolve_data_sources 測試

驗證 required_data 到 EventStore 查詢方法的映射接口。

合格標準：
- [x] DataContext 正確封裝 EventStore 方法
- [x] DataContext 正確應用 auth_scope 過濾
- [x] resolve_data_sources 正確映射 required_data → 查詢參數
- [x] 未映射欄位返回 None
"""

import sys
import uuid
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, "src")

from pis.core.event import Event, EventStore
from pis.core.prompts import (
    AIPermission,
    DataContext,
    PromptModule,
    _FIELD_TO_QUERY_MAPPING,
    resolve_data_sources,
)


# =============================================================================
# TestDataContextBasic — DataContext 基礎功能
# =============================================================================

class TestDataContextBasic:
    """測試 DataContext 初始化與基本方法"""

    def test_init(self):
        """DataContext 正確初始化"""
        store = EventStore(":memory:")
        ctx = DataContext(store)
        assert ctx._event_store is store
        assert ctx._auth_scope == "private"

        ctx_confidential = DataContext(store, "confidential")
        assert ctx_confidential._auth_scope == "confidential"

        ctx_public = DataContext(store, "public")
        assert ctx_public._auth_scope == "public"

    def test_get_recent_events(self):
        """get_recent_events 呼叫 EventStore.query_by_time 並回傳事件"""
        store = EventStore(":memory:")
        # 插入測試事件
        now = datetime.now(timezone.utc)
        for i in range(3):
            event = Event.create(
                source="gps",
                content=f"location_{i}",
                timestamp=(now - timedelta(minutes=i * 10)).isoformat(),
            )
            store.insert(event)

        ctx = DataContext(store)
        events = ctx.get_recent_events(time_minutes=60, limit=10)
        assert len(events) == 3
        # 應按時間降序排列
        assert events[0].timestamp >= events[2].timestamp

    def test_get_events_by_source(self):
        """get_events_by_source 按來源正確過濾"""
        store = EventStore(":memory:")
        # 插入不同來源的事件
        store.insert(Event.create(source="gps", content="here"))
        store.insert(Event.create(source="gps", content="there"))
        store.insert(Event.create(source="audio", content="hello"))
        store.insert(Event.create(source="payment", content="coffee 55"))

        ctx = DataContext(store)
        gps_events = ctx.get_events_by_source("gps", limit=10)
        assert len(gps_events) == 2
        for e in gps_events:
            assert e.source == "gps"

        audio_events = ctx.get_events_by_source("audio", limit=10)
        assert len(audio_events) == 1
        assert audio_events[0].source == "audio"

    def test_get_event_count(self):
        """get_event_count 回傳正確計數"""
        store = EventStore(":memory:")
        assert store.count() == 0

        ctx = DataContext(store)
        assert ctx.get_event_count() == 0

        for i in range(5):
            store.insert(Event.create(source="gps", content=f"loc_{i}"))
        assert ctx.get_event_count() == 5


# =============================================================================
# TestDataContextAuthScope — auth_scope 過濾
# =============================================================================

class TestDataContextAuthScope:
    """測試 DataContext auth_scope 過濾行為"""

    def test_private_scope_filters_public(self):
        """private scope 排除 public 事件"""
        store = EventStore(":memory:")
        # Event.create() 不支援 auth_scope 參數，需直接使用 dataclass 建構
        store.insert(Event(
            id=str(uuid.uuid4()), timestamp=datetime.now(timezone.utc).isoformat(),
            received_at=datetime.now(timezone.utc).isoformat(),
            source="gps", content="public_event", auth_scope="public",
            dedup_key=Event._compute_dedup_key("gps", "public_event"),
        ))
        store.insert(Event(
            id=str(uuid.uuid4()), timestamp=datetime.now(timezone.utc).isoformat(),
            received_at=datetime.now(timezone.utc).isoformat(),
            source="gps", content="private_event", auth_scope="private",
            dedup_key=Event._compute_dedup_key("gps", "private_event"),
        ))
        store.insert(Event(
            id=str(uuid.uuid4()), timestamp=datetime.now(timezone.utc).isoformat(),
            received_at=datetime.now(timezone.utc).isoformat(),
            source="gps", content="conf_event", auth_scope="confidential",
            dedup_key=Event._compute_dedup_key("gps", "conf_event"),
        ))

        ctx = DataContext(store, "private")
        events = ctx.get_events_by_source("gps")
        assert len(events) == 2  # private + confidential
        for e in events:
            assert e.auth_scope in ("private", "confidential")

    def test_confidential_scope_strict(self):
        """confidential scope 只回傳 confidential 事件"""
        store = EventStore(":memory:")
        store.insert(Event(
            id=str(uuid.uuid4()), timestamp=datetime.now(timezone.utc).isoformat(),
            received_at=datetime.now(timezone.utc).isoformat(),
            source="gps", content="public", auth_scope="public",
            dedup_key=Event._compute_dedup_key("gps", "public"),
        ))
        store.insert(Event(
            id=str(uuid.uuid4()), timestamp=datetime.now(timezone.utc).isoformat(),
            received_at=datetime.now(timezone.utc).isoformat(),
            source="gps", content="private", auth_scope="private",
            dedup_key=Event._compute_dedup_key("gps", "private"),
        ))
        store.insert(Event(
            id=str(uuid.uuid4()), timestamp=datetime.now(timezone.utc).isoformat(),
            received_at=datetime.now(timezone.utc).isoformat(),
            source="gps", content="secret", auth_scope="confidential",
            dedup_key=Event._compute_dedup_key("gps", "secret"),
        ))

        ctx = DataContext(store, "confidential")
        events = ctx.get_events_by_source("gps")
        assert len(events) == 1
        assert events[0].auth_scope == "confidential"

    def test_public_scope_returns_all(self):
        """public scope 回傳所有事件"""
        store = EventStore(":memory:")
        store.insert(Event(
            id=str(uuid.uuid4()), timestamp=datetime.now(timezone.utc).isoformat(),
            received_at=datetime.now(timezone.utc).isoformat(),
            source="gps", content="public_event", auth_scope="public",
            dedup_key=Event._compute_dedup_key("gps", "public_event"),
        ))
        store.insert(Event(
            id=str(uuid.uuid4()), timestamp=datetime.now(timezone.utc).isoformat(),
            received_at=datetime.now(timezone.utc).isoformat(),
            source="gps", content="private_event", auth_scope="private",
            dedup_key=Event._compute_dedup_key("gps", "private_event"),
        ))

        ctx = DataContext(store, "public")
        events = ctx.get_events_by_source("gps")
        assert len(events) == 2


# =============================================================================
# TestResolveDataSources — 基本映射功能
# =============================================================================

class TestResolveDataSources:
    """測試 resolve_data_sources 映射邏輯"""

    def test_mapping_exists_for_all_field_names(self):
        """所有指定的欄位名稱都在映射表中"""
        expected_fields = {
            "recent_events", "location", "emergency_contacts",
            "impact_strength", "user_consciousness", "purchase_history",
            "contact_info", "calendar_entries", "recent_messages",
            "audio_transcripts", "gps_locations", "user_preference",
        }
        assert _FIELD_TO_QUERY_MAPPING.keys() >= expected_fields

    def test_get_query_params(self):
        """已映射欄位正確取得查詢參數"""
        store = EventStore(":memory:")
        module = PromptModule(
            name="test",
            service="test",
            event_type="test",
            context="test",
            required_data=["recent_events", "location"],
            thinking_direction="1. 測試",
            ai_permission=AIPermission.AUTONOMOUS,
        )

        result = resolve_data_sources(module, store)
        assert "recent_events" in result
        assert "location" in result
        # 查詢應回傳事件列表
        assert isinstance(result["recent_events"], list)
        assert isinstance(result["location"], list)

    def test_unknown_field_returns_none(self):
        """未映射欄位返回 None"""
        store = EventStore(":memory:")
        module = PromptModule(
            name="test",
            service="test",
            event_type="test",
            context="test",
            required_data=["unknown_field_xyz", "recent_events", "another_unknown"],
            thinking_direction="1. 測試",
            ai_permission=AIPermission.AUTONOMOUS,
        )

        result = resolve_data_sources(module, store)
        assert result["unknown_field_xyz"] is None
        assert result["another_unknown"] is None
        assert isinstance(result["recent_events"], list)

    def test_empty_required_data(self):
        """空的 required_data 回傳空字典"""
        store = EventStore(":memory:")
        module = PromptModule(
            name="test_empty",
            service="test",
            event_type="test",
            context="test",
            required_data=[],
            thinking_direction="1. 測試",
            ai_permission=AIPermission.AUTONOMOUS,
        )

        result = resolve_data_sources(module, store)
        assert result == {}

    def test_all_mapping_entries_have_method_and_params(self):
        """所有映射條目都有 method 和 params 鍵"""
        for field_name, query_params in _FIELD_TO_QUERY_MAPPING.items():
            assert "method" in query_params, f"{field_name} 缺少 method"
            assert "params" in query_params, f"{field_name} 缺少 params"
            assert isinstance(query_params["params"], dict), f"{field_name} params 不是 dict"


# =============================================================================
# TestResolveDataSourcesCoverage — 映射覆蓋率
# =============================================================================

class TestResolveDataSourcesCoverage:
    """驗證所需欄位的映射覆蓋率"""

    def test_specified_fields_all_mapped(self):
        """驗證所有 12 個指定的欄位都在映射表中"""
        expected_fields = {
            "recent_events",
            "location",
            "emergency_contacts",
            "impact_strength",
            "user_consciousness",
            "purchase_history",
            "contact_info",
            "calendar_entries",
            "recent_messages",
            "audio_transcripts",
            "gps_locations",
            "user_preference",
        }

        for field in expected_fields:
            assert field in _FIELD_TO_QUERY_MAPPING, f"欄位 {field!r} 未映射"

    def test_mapping_fields_resolve_to_empty_list(self):
        """所有映射欄位在空 EventStore 上解析為空列表"""
        store = EventStore(":memory:")
        module = PromptModule(
            name="coverage_test",
            service="test",
            event_type="test",
            context="test",
            required_data=list(_FIELD_TO_QUERY_MAPPING.keys()),
            thinking_direction="1. 測試",
            ai_permission=AIPermission.AUTONOMOUS,
        )

        result = resolve_data_sources(module, store)
        for field_name in _FIELD_TO_QUERY_MAPPING:
            assert field_name in result, f"欄位 {field_name} 不在結果中"
            assert isinstance(result[field_name], list), f"欄位 {field_name} 應為列表"
