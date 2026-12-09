"""PIS 標籤宇宙（共現統計）

依據 §4.3 標籤宇宙要求：
- 從膠囊中提取標籤，統計標籤共現關係
- 支援正向搜尋：用戶喜好 → 最多次出現某標籤
- 支援反向搜尋：某標籤 → 負面標籤
- 支援任意時間尺度查詢

與架構書的對應：
- §4.3 標籤宇宙：從膠囊提取標籤，統計共現關係
- §9 核心設計決定：標籤生成來自模型推理，非固定關鍵字
"""

import logging
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Tuple
from collections import defaultdict

from pis.core.capsule import Capsule

logger = logging.getLogger(__name__)


@dataclass
class TagPair:
    """標籤配對"""

    tag1: str
    tag2: str
    count: int = 0

    def __lt__(self, other):
        return self.count < other.count


class TagUniverse:
    """標籤宇宙：從膠囊中提取標籤，統計標籤共現關係

    核心功能：
    1. 接收膠囊，提取標籤
    2. 統計標籤共現關係
    3. 支援正向搜尋：用戶喜好 → 最多次出現某標籤
    4. 支援反向搜尋：某標籤 → 負面標籤
    5. 支援任意時間尺度查詢

    共現定義：
    - 同一膠囊中的所有標籤視為共現
    - 每對標籤在相同膠囊中出現一次，count += 1
    """

    def __init__(self, time_windows: Optional[Dict[str, int]] = None):
        """
        Args:
            time_windows: 時間窗口配置（分鐘）
                - day: 最近 1 天
                - month: 最近 1 個月
                - year: 最近 1 年
                - all: 全部
        """
        self.time_windows = time_windows or {
            "day": 1440,
            "month": 43200,
            "year": 525600,
            "all": None,
        }
        self._pair_counts: Dict[Tuple[str, str], int] = defaultdict(int)
        self._tag_counts: Dict[str, int] = defaultdict(int)
        self._capsules: List[Capsule] = []

    def ingest(self, capsule: Capsule):
        """接收膠囊並更新共現統計

        Args:
            capsule: 膠囊物件
        """
        self._capsules.append(capsule)

        # 同一標籤即使出現在多個維度，每顆膠囊仍只計一次。
        all_tags = sorted({
            tag
            for dim in capsule.dimensions
            for tag in dim.tags
        })

        # 更新標籤計數
        for tag in all_tags:
            self._tag_counts[tag] += 1

        # 更新共現計數（同一膠囊中的所有標籤配對）
        for i in range(len(all_tags)):
            for j in range(i + 1, len(all_tags)):
                tag1, tag2 = sorted([all_tags[i], all_tags[j]])
                pair = (tag1, tag2)
                self._pair_counts[pair] += 1

        logger.info(f"[TagUniverse] 膠囊 {capsule.id[:8]}: {len(all_tags)} 個標籤, {len(self._pair_counts)} 個配對")

    def get_top_tags(self, limit: int = 10, window: str = "all") -> List[Tuple[str, int]]:
        """取得最常出現的標籤

        Args:
            limit: 返回標籤數量
            window: 時間窗口（day/month/year/all）

        Returns:
            [(標籤, 計數), ...] 按計數降序排列
        """
        if window not in self.time_windows:
            logger.warning(f"[TagUniverse] 無效時間窗口: {window}，使用 all")
            window = "all"

        # 根據時間窗口篩選膠囊
        window_minutes = self.time_windows[window]
        filtered_capsules = self._get_filtered_capsules(window_minutes)

        # 與 ingest 一致：每顆膠囊中的同名標籤只計一次。
        tag_counts: Dict[str, int] = defaultdict(int)
        for capsule in filtered_capsules:
            capsule_tags = {
                tag
                for dim in capsule.dimensions
                for tag in dim.tags
            }
            for tag in capsule_tags:
                tag_counts[tag] += 1

        # 按計數排序
        sorted_tags = sorted(tag_counts.items(), key=lambda x: x[1], reverse=True)
        return sorted_tags[:limit]

    def get_cooccurrence(self, tag: str, limit: int = 10, window: str = "all") -> List[Tuple[str, int]]:
        """取得指定標籤的共現標籤

        Args:
            tag: 目標標籤
            limit: 返回共現標籤數量
            window: 時間窗口（day/month/year/all）

        Returns:
            [(共現標籤, 共現次數), ...] 按共現次數降序排列
        """
        if window not in self.time_windows:
            logger.warning(f"[TagUniverse] 無效時間窗口: {window}，使用 all")
            window = "all"

        window_minutes = self.time_windows[window]
        filtered_capsules = self._get_filtered_capsules(window_minutes)

        # 計算共現次數
        cooccurrence: Dict[str, int] = defaultdict(int)
        for capsule in filtered_capsules:
            all_tags = set()
            for dim in capsule.dimensions:
                all_tags.update(dim.tags)

            if tag in all_tags:
                for other_tag in all_tags:
                    if other_tag != tag:
                        cooccurrence[other_tag] += 1

        # 按共現次數排序
        sorted_cooccurrence = sorted(cooccurrence.items(), key=lambda x: x[1], reverse=True)
        return sorted_cooccurrence[:limit]

    def get_user_preference(self, window: str = "all") -> Dict[str, int]:
        """取得用戶喜好（所有標籤的共現統計）

        Args:
            window: 時間窗口

        Returns:
            {標籤: 出現次數}
        """
        return dict(self.get_top_tags(limit=100, window=window))

    def get_negative_tags(self, positive_tag: str, window: str = "all") -> List[Tuple[str, int]]:
        """取得與正向標籤相對的負面標籤

        反向搜尋：某標籤 → 負面標籤

        Args:
            positive_tag: 正向標籤
            window: 時間窗口

        Returns:
            [(負面標籤, 共現次數), ...]
        """
        return self.get_cooccurrence(positive_tag, limit=10, window=window)

    def _get_filtered_capsules(self, window_minutes: Optional[int]) -> List[Capsule]:
        """根據時間窗口篩選膠囊

        Args:
            window_minutes: 時間窗口（分鐘），None 表示全部

        Returns:
            符合時間窗口的膠囊清單
        """
        if window_minutes is None:
            return self._capsules

        delta = timedelta(minutes=window_minutes)
        aware_cutoff = datetime.now(timezone.utc) - delta
        naive_cutoff = datetime.now() - delta
        filtered: list[Capsule] = []
        for capsule in self._capsules:
            try:
                timestamp = datetime.fromisoformat(
                    capsule.timestamp.replace("Z", "+00:00")
                )
            except (AttributeError, ValueError):
                logger.warning(
                    "[TagUniverse] 略過無效時間格式：%s", capsule.timestamp
                )
                continue

            # 有時區的資料按同一個實際時刻比較；舊有的無時區資料
            # 則沿用本地時間語意，避免字串比較造成跨時區誤判。
            if timestamp.tzinfo is None:
                included = timestamp >= naive_cutoff
            else:
                included = timestamp >= aware_cutoff
            if included:
                filtered.append(capsule)
        return filtered

    def get_pair_count(self, tag1: str, tag2: str) -> int:
        """取得兩個標籤的共現次數"""
        pair = tuple(sorted([tag1, tag2]))
        return self._pair_counts.get(pair, 0)

    def get_all_tags(self) -> List[str]:
        """取得所有已統計的標籤"""
        return sorted(self._tag_counts.keys())

    def get_total_capsules(self) -> int:
        """取得已接收的膠囊總數"""
        return len(self._capsules)

    def reset(self):
        """清空所有統計"""
        self._pair_counts.clear()
        self._tag_counts.clear()
        self._capsules.clear()
        logger.info("[TagUniverse] 統計已清空")
