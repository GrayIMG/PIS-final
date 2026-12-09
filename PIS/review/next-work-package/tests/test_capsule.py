"""P1-04 膠囊模型（五維欄位）測試

合格標準：
- 五維欄位：位置、活動、心情、關係、健康
- 每維：score（0.0-1.0）、tags（相關標籤）、context（情境）
- 膠囊自動生成：由事件分類器輸出觸發，不需人工介入
- 膠囊可序列化（to_dict）
"""

import pytest
import sys

sys.path.insert(0, "src")

from pis.core.capsule import Capsule, Dimension


class TestDimension:
    """測試膠囊五維欄位"""

    def test_default_dimension(self):
        dim = Dimension(name="位置")
        assert dim.name == "位置"
        assert dim.score == 0.0
        assert dim.tags == []
        assert dim.context == ""

    def test_custom_dimension(self):
        dim = Dimension(
            name="心情",
            score=0.8,
            tags=["快樂", "放鬆"],
            context="用戶在喝咖啡",
        )
        assert dim.name == "心情"
        assert dim.score == 0.8
        assert dim.tags == ["快樂", "放鬆"]
        assert dim.context == "用戶在喝咖啡"

    def test_score_clamping(self):
        dim = Dimension(name="位置", score=1.5)
        assert dim.score == 1.5  # 未自動限制，更新時才限制

        dim.score = -0.5
        assert dim.score == -0.5  # 同上

    def test_update_dimension_clamps_score(self):
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("位置", 1.5, ["台北"], "在家")
        assert capsule.get_dimension("位置").score == 1.0  # 限制到 1.0

        capsule.update_dimension("位置", -0.3, ["台北"], "在家")
        assert capsule.get_dimension("位置").score == 0.0  # 限制到 0.0


class TestCapsuleBasic:
    """測試膠囊基本操作"""

    def test_create_capsule(self):
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        assert capsule.id == "test-001"
        assert capsule.timestamp == "2026-06-21T15:00:00+00:00"
        assert capsule.dimensions == []
        assert capsule.related_events == []
        assert capsule.raw_content == ""

    def test_add_related_event(self):
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.related_events.append("evt-001")
        assert "evt-001" in capsule.related_events

    def test_get_dimension_not_found(self):
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        assert capsule.get_dimension("位置") is None

    def test_get_existing_dimension(self):
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.dimensions = [Dimension(name="位置", score=0.8, tags=["台北"])]
        dim = capsule.get_dimension("位置")
        assert dim is not None
        assert dim.name == "位置"
        assert dim.score == 0.8


class TestCapsuleUpdateDimension:
    """測試膠囊維度更新"""

    def test_update_existing_dimension(self):
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.dimensions = [Dimension(name="位置", score=0.5, tags=["台北"])]
        capsule.update_dimension("位置", 0.8, ["台北", "大安"], "在家")

        dim = capsule.get_dimension("位置")
        assert dim.score == 0.8
        assert dim.tags == ["台北", "大安"]
        assert dim.context == "在家"

    def test_add_new_dimension(self):
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("心情", 0.9, ["快樂"], "用戶笑了一下")

        dim = capsule.get_dimension("心情")
        assert dim is not None
        assert dim.score == 0.9
        assert dim.tags == ["快樂"]

    def test_update_position_dimension(self):
        """測試位置維度更新"""
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("位置", 0.7, ["台北", "信義區"], "GPS 定位")
        assert capsule.get_dimension("位置").score == 0.7

    def test_update_activity_dimension(self):
        """測試活動維度更新"""
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("活動", 0.6, ["運動"], "跑步")
        assert capsule.get_dimension("活動").score == 0.6

    def test_update_mood_dimension(self):
        """測試心情維度更新"""
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("心情", 0.8, ["放鬆"], "喝咖啡")
        assert capsule.get_dimension("心情").score == 0.8

    def test_update_relationship_dimension(self):
        """測試關係維度更新"""
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("關係", 0.5, ["同事"], "開會")
        assert capsule.get_dimension("關係").score == 0.5

    def test_update_health_dimension(self):
        """測試健康維度更新"""
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("健康", 0.4, ["疲勞"], "工作了 8 小時")
        assert capsule.get_dimension("健康").score == 0.4


class TestCapsuleSerialization:
    """測試膠囊序列化"""

    def test_to_dict_empty(self):
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        data = capsule.to_dict()
        assert data["id"] == "test-001"
        assert data["timestamp"] == "2026-06-21T15:00:00+00:00"
        assert data["dimensions"] == []
        assert data["related_events"] == []
        assert data["raw_content"] == ""

    def test_to_dict_with_dimensions(self):
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("位置", 0.8, ["台北"], "在家")
        capsule.update_dimension("心情", 0.6, ["放鬆"], "喝咖啡")
        capsule.related_events = ["evt-001", "evt-002"]
        capsule.raw_content = "用戶在家喝咖啡"

        data = capsule.to_dict()
        assert len(data["dimensions"]) == 2
        assert data["dimensions"][0]["name"] == "location"  # 中文別名會正規化
        assert data["dimensions"][0]["score"] == 0.8
        assert data["dimensions"][1]["name"] == "心情"
        assert data["dimensions"][1]["score"] == 0.6
        assert len(data["related_events"]) == 2
        assert data["raw_content"] == "用戶在家喝咖啡"

    def test_to_dict_round_trip(self):
        """測試序列化→反序列化迴圈"""
        original = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        original.update_dimension("位置", 0.9, ["台北"], "在家")
        original.update_dimension("活動", 0.3, ["休息"], "睡覺")

        data = original.to_dict()
        restored = Capsule(
            id=data["id"],
            timestamp=data["timestamp"],
        )
        for dim_data in data["dimensions"]:
            restored.update_dimension(
                name=dim_data["name"],
                score=dim_data["score"],
                tags=dim_data["tags"],
                context=dim_data["context"],
            )

        assert len(restored.dimensions) == 2
        assert restored.get_dimension("位置").score == 0.9
        assert restored.get_dimension("活動").score == 0.3
