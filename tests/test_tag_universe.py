"""P1-05 標籤宇宙（共現統計）測試

合格標準：
- 從每個膠囊的標籤字段提取標籤
- 統計每對標籤的共現次數
- 支援正向搜尋：用戶喜好 → 最多次出現某標籤
- 支援反向搜尋：某標籤 → 負面標籤
- 支援任意時間尺度查詢（最近 1 天、1 個月、1 年、全部）
"""

import pytest
import sys

sys.path.insert(0, "src")

from datetime import datetime, timedelta, timezone
from pis.core.capsule import Capsule, Dimension
from pis.core.tag_universe import TagUniverse


class TestTagUniverseBasic:
    """測試標籤宇宙基本操作"""

    def test_create_tag_universe(self):
        universe = TagUniverse()
        assert universe.get_total_capsules() == 0
        assert universe.get_all_tags() == []

    def test_ingest_empty_capsule(self):
        universe = TagUniverse()
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        universe.ingest(capsule)
        assert universe.get_total_capsules() == 1
        assert universe.get_all_tags() == []

    def test_ingest_capsule_with_tags(self):
        universe = TagUniverse()
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("位置", 0.8, ["台北", "大安"], "在家")
        capsule.update_dimension("心情", 0.6, ["快樂"], "喝咖啡")
        universe.ingest(capsule)

        tags = universe.get_all_tags()
        assert "台北" in tags
        assert "大安" in tags
        assert "快樂" in tags
        assert len(tags) == 3

    def test_pair_count_after_ingest(self):
        universe = TagUniverse()
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("位置", 0.8, ["台北", "大安"], "在家")

        universe.ingest(capsule)
        # 台北 and 大安 should have co-occurrence count of 1
        assert universe.get_pair_count("台北", "大安") == 1
        # 台北 and 快樂 should have 0 (not in same capsule)
        assert universe.get_pair_count("台北", "hello") == 0

    def test_same_tag_across_dimensions_counts_once_per_capsule(self):
        universe = TagUniverse()
        now = datetime.now(timezone.utc)
        capsule = Capsule(id="cap-unique", timestamp=now.isoformat())
        capsule.update_dimension("location", 0.8, ["飲料", "飲料店"], "商家甲")
        capsule.update_dimension("event", 0.9, ["購買"], "購買商品乙")
        capsule.update_dimension("material", 0.9, ["飲料"], "商品乙 55 元")
        universe.ingest(capsule)

        assert dict(universe.get_top_tags())["飲料"] == 1
        assert universe.get_pair_count("飲料", "購買") == 1
        assert universe.get_pair_count("飲料", "飲料") == 0
        assert dict(universe.get_top_tags(window="day"))["飲料"] == 1


class TestTagUniverseCooccurrence:
    """測試共現統計"""

    def test_basic_cooccurrence(self):
        universe = TagUniverse()
        capsule1 = Capsule(id="cap-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule1.update_dimension("位置", 0.8, ["台北"], "在家")
        capsule1.update_dimension("心情", 0.6, ["快樂"], "喝咖啡")
        universe.ingest(capsule1)

        # 台北 and 快樂 should co-occur once
        assert universe.get_pair_count("台北", "快樂") == 1

    def test_incremental_cooccurrence(self):
        universe = TagUniverse()

        # First capsule
        cap1 = Capsule(id="cap-001", timestamp="2026-06-21T15:00:00+00:00")
        cap1.update_dimension("位置", 0.8, ["台北"], "在家")
        cap1.update_dimension("心情", 0.6, ["快樂"], "喝咖啡")
        universe.ingest(cap1)

        # Second capsule
        cap2 = Capsule(id="cap-002", timestamp="2026-06-22T15:00:00+00:00")
        cap2.update_dimension("位置", 0.7, ["台北"], "上班")
        cap2.update_dimension("活動", 0.5, ["工作"], "開會")
        universe.ingest(cap2)

        # 台北 should have co-occurred with 快樂 once and 工作 once
        assert universe.get_pair_count("台北", "快樂") == 1
        assert universe.get_pair_count("台北", "工作") == 1


class TestTagUniverseTopTags:
    """測試正向搜尋：用戶喜好"""

    def test_get_top_tags(self):
        universe = TagUniverse()
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("位置", 0.8, ["台北", "大安", "信義區"], "在家")
        universe.ingest(capsule)

        top = universe.get_top_tags(limit=3)
        assert len(top) == 3
        # 台北, 大安, 信義區 should all have count 1
        tag_names = [t[0] for t in top]
        assert "台北" in tag_names
        assert "大安" in tag_names
        assert "信義區" in tag_names

    def test_top_tags_order(self):
        universe = TagUniverse()

        # First capsule: 台北 appears
        cap1 = Capsule(id="cap-001", timestamp="2026-06-21T15:00:00+00:00")
        cap1.update_dimension("位置", 0.8, ["台北"], "在家")
        universe.ingest(cap1)

        # Second capsule: 台北 appears again
        cap2 = Capsule(id="cap-002", timestamp="2026-06-22T15:00:00+00:00")
        cap2.update_dimension("位置", 0.7, ["台北"], "上班")
        universe.ingest(cap2)

        # Third capsule: 大安 appears
        cap3 = Capsule(id="cap-003", timestamp="2026-06-23T15:00:00+00:00")
        cap3.update_dimension("位置", 0.6, ["大安"], "逛街")
        universe.ingest(cap3)

        top = universe.get_top_tags(limit=5)
        assert top[0] == ("台北", 2)  # 台北 appears 2 times
        assert top[1] == ("大安", 1)   # 大安 appears 1 time


class TestTagUniverseTimeWindows:
    """測試時間尺度查詢"""

    def test_all_window(self):
        universe = TagUniverse()
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("位置", 0.8, ["台北"], "在家")
        universe.ingest(capsule)

        top = universe.get_top_tags(window="all")
        assert len(top) >= 1
        assert top[0][0] == "台北"

    def test_day_window_filters_old_capsules(self):
        universe = TagUniverse()

        # Add a capsule with current timestamp
        now = datetime.now()
        cap1 = Capsule(
            id="cap-001",
            timestamp=now.isoformat(),
        )
        cap1.update_dimension("位置", 0.8, ["台北"], "在家")
        universe.ingest(cap1)

        # Add a capsule with old timestamp (1 day ago)
        old_time = now - timedelta(days=2)
        cap2 = Capsule(
            id="cap-002",
            timestamp=old_time.isoformat(),
        )
        cap2.update_dimension("位置", 0.7, ["新竹"], "上班")
        universe.ingest(cap2)

        # Day window should only show 台北 (not 新竹)
        top = universe.get_top_tags(limit=10, window="day")
        tag_names = [t[0] for t in top]
        assert "台北" in tag_names
        assert "新竹" not in tag_names

    def test_time_window_compares_instants_across_timezone_offsets(self):
        universe = TagUniverse()
        now = datetime.now(timezone.utc)
        recent_time = (now - timedelta(hours=23)).astimezone(
            timezone(timedelta(hours=-12))
        )
        old_time = (now - timedelta(hours=25)).astimezone(
            timezone(timedelta(hours=14))
        )
        recent = Capsule(id="cap-recent", timestamp=recent_time.isoformat())
        recent.update_dimension("event", 0.8, ["最近"], "最近事件")
        old = Capsule(id="cap-old", timestamp=old_time.isoformat())
        old.update_dimension("event", 0.8, ["過期"], "過期事件")
        universe.ingest(recent)
        universe.ingest(old)

        tag_names = [tag for tag, _ in universe.get_top_tags(window="day")]
        assert "最近" in tag_names
        assert "過期" not in tag_names

    def test_month_window_filters_capsules(self):
        universe = TagUniverse()

        # Add capsules within 1 month
        now = datetime.now()
        cap1 = Capsule(id="cap-001", timestamp=now.isoformat())
        cap1.update_dimension("位置", 0.8, ["台北"], "在家")
        universe.ingest(cap1)

        # Add a capsule older than 1 month
        old_time = now - timedelta(days=32)
        cap2 = Capsule(id="cap-002", timestamp=old_time.isoformat())
        cap2.update_dimension("位置", 0.7, ["新竹"], "上班")
        universe.ingest(cap2)

        # Month window should only show 台北
        top = universe.get_top_tags(limit=10, window="month")
        tag_names = [t[0] for t in top]
        assert "台北" in tag_names
        assert "新竹" not in tag_names

    def test_year_window_filters_capsules(self):
        universe = TagUniverse()

        # Add a capsule within 1 year
        now = datetime.now()
        cap1 = Capsule(id="cap-001", timestamp=now.isoformat())
        cap1.update_dimension("位置", 0.8, ["台北"], "在家")
        universe.ingest(cap1)

        # Add a capsule older than 1 year
        old_time = now - timedelta(days=366)
        cap2 = Capsule(id="cap-002", timestamp=old_time.isoformat())
        cap2.update_dimension("位置", 0.7, ["新竹"], "上班")
        universe.ingest(cap2)

        # Year window should only show 台北
        top = universe.get_top_tags(limit=10, window="year")
        tag_names = [t[0] for t in top]
        assert "台北" in tag_names
        assert "新竹" not in tag_names


class TestTagUniverseUserPreference:
    """測試用戶喜好"""

    def test_get_user_preference(self):
        universe = TagUniverse()
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("位置", 0.8, ["台北"], "在家")
        capsule.update_dimension("心情", 0.6, ["快樂"], "喝咖啡")
        universe.ingest(capsule)

        preference = universe.get_user_preference()
        assert "台北" in preference
        assert "快樂" in preference
        assert preference["台北"] == 1
        assert preference["快樂"] == 1


class TestTagUniverseReset:
    """測試統計重置"""

    def test_reset_clears_all(self):
        universe = TagUniverse()
        capsule = Capsule(id="test-001", timestamp="2026-06-21T15:00:00+00:00")
        capsule.update_dimension("位置", 0.8, ["台北"], "在家")
        universe.ingest(capsule)

        assert universe.get_total_capsules() == 1
        assert universe.get_all_tags() == ["台北"]

        universe.reset()

        assert universe.get_total_capsules() == 0
        assert universe.get_all_tags() == []
