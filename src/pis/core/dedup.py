"""PIS 事件去重邏輯

依據 §4.1 去重規則：
- 支付通知：同筆交易去重（支付軟體觸發去重，銀行/簡訊推送記錄首次）
- 位置移動：移動超過 50~100 公尺才記錄，同一地點 20 分鐘內不重複
- 碎碎念：用戶自言自語多次，簡易判斷為同一事件，只觸發一次

與架構書的對應：
- §4.1 事件去重：支付通知去重、位置移動去重、碎碎念去重
- §9 核心設計決定：支付軟體觸發→去重，銀行/簡訊→記錄首次
"""

import logging
from datetime import datetime, timezone, timedelta
from dataclasses import dataclass, field
from typing import Optional

from pis.core.event import Event, EventStore

logger = logging.getLogger(__name__)


@dataclass
class DedupConfig:
    """去重窗口配置"""

    # 支付通知：同筆交易去重窗口（分鐘）
    payment_window_minutes: int = 5

    # 位置移動：同一地點去重窗口（分鐘）
    location_window_minutes: int = 20

    # 位置移動：最小移動距離（公尺），低於此值視為未移動
    location_min_distance_m: float = 50.0

    # 碎碎念（audio daily）：去重窗口（分鐘）
    conversation_window_minutes: int = 10

    # 碎碎念：相似度閾值（簡單文字包含判斷）
    conversation_similarity_threshold: float = 0.7


class DedupEngine:
    """事件去重引擎

    根據事件類型和去重配置，檢查新事件是否與現有事件重複。

    去重策略：
    1. 支付通知：同一 dedup_key 在 payment_window_minutes 內去重
    2. 位置移動：同一地點在 location_window_minutes 內且移動距離 < location_min_distance_m 去重
    3. 碎碎念：相似內容在 conversation_window_minutes 內去重
    """

    def __init__(
        self,
        event_store: EventStore,
        config: Optional[DedupConfig] = None,
    ):
        self.event_store = event_store
        self.config = config or DedupConfig()

    def check(self, new_event: Event) -> bool:
        """檢查事件是否需要去重

        Args:
            new_event: 新事件

        Returns:
            True 如果需要去重（重複），False 如果允許記錄
        """
        event_type = new_event.event_type

        if event_type == "purchase":
            return self._check_payment(new_event)
        elif event_type == "location":
            return self._check_location(new_event)
        elif event_type in ("conversation", "daily"):
            return self._check_conversation(new_event)
        else:
            # 其他事件類型不進行去重
            return False

    def _check_payment(self, event: Event) -> bool:
        """支付通知去重：同一 dedup_key 在窗口內"""
        # 支付通知使用 dedup_key 去重
        existing = self.event_store.query_by_dedup_key(event.dedup_key)
        if existing is None:
            return False

        # 檢查是否在窗口內
        now = datetime.fromisoformat(event.timestamp)
        existing_time = datetime.fromisoformat(existing.timestamp)
        delta = now - existing_time

        if delta.total_seconds() < self.config.payment_window_minutes * 60:
            logger.info(f"[Dedup] 支付去重：key={event.dedup_key} 在 {delta.total_seconds():.0f}s 內重複")
            return True

        # 窗口已過，允許記錄
        logger.info(f"[Dedup] 支付去重：key={event.dedup_key} 已超過窗口，允許記錄")
        return False

    def _check_location(self, event: Event) -> bool:
        """位置移動去重：同一地點在窗口內且移動距離不足"""
        # 檢查同一地點在窗口內是否有類似事件
        now = datetime.fromisoformat(event.timestamp)
        window_start = now - timedelta(minutes=self.config.location_window_minutes)

        # 查詢窗口內的地理事件
        events = self.event_store.query_by_source("gps", limit=10)

        for existing in events:
            if existing.source != "gps":
                continue

            existing_time = datetime.fromisoformat(existing.timestamp)
            if existing_time < window_start:
                continue

            # 檢查內容是否包含相同地點資訊（簡易判斷）
            if self._calculate_similarity(event.content, existing.content) >= self.config.conversation_similarity_threshold:
                # 檢查是否有距離資訊
                distance = self._estimate_distance(event.content, existing.content)
                if distance is not None and distance < self.config.location_min_distance_m:
                    logger.info(f"[Dedup] 位置去重：地點相似，距離 {distance:.1f}m < {self.config.location_min_distance_m}m")
                    return True

        return False

    def _check_conversation(self, event: Event) -> bool:
        """碎碎念去重：相似內容在窗口內"""
        now = datetime.fromisoformat(event.timestamp)
        window_start = now - timedelta(minutes=self.config.conversation_window_minutes)

        # 查詢窗口內的 audio 事件
        events = self.event_store.query_by_source("audio", limit=20)

        for existing in events:
            existing_time = datetime.fromisoformat(existing.timestamp)
            if existing_time < window_start:
                continue

            # 計算相似度
            similarity = self._calculate_similarity(event.content, existing.content)
            if similarity >= self.config.conversation_similarity_threshold:
                logger.info(f"[Dedup] 碎碎念去重：相似度 {similarity:.2f} >= {self.config.conversation_similarity_threshold}")
                return True

        return False

    @staticmethod
    def _calculate_similarity(content1: str, content2: str) -> float:
        """計算兩個內容的相似度（簡單文字包含判斷）

        返回 0.0 ~ 1.0
        """
        if not content1 or not content2:
            return 0.0

        # 簡單計算：較短文字是否在較長文字中
        short = content1 if len(content1) < len(content2) else content2
        long_text = content2 if len(content1) < len(content2) else content1

        if short in long_text:
            return 1.0

        # 計算共同字符比例
        common = 0
        for char in short:
            if char in long_text:
                common += 1

        return common / len(short) if short else 0.0

    @staticmethod
    def _estimate_distance(content1: str, content2: str) -> Optional[float]:
        """從內容中估算距離（簡易實現）

        如果內容包含距離資訊，返回距離值；否則返回 None
        """
        # 簡易實現：如果內容完全相同，距離為 0
        if content1 == content2:
            return 0.0
        return None
