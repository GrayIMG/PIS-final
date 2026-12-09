"""PIS 簡易事件分類器

依據 §4.2 事件類型分析要求：
- 根據事件內容和來源，自動判斷事件類型
- 支援：緊急事件（撞擊/跌倒）、對話（對話關鍵字）、消費（購買行為）、行程（時間/地點關鍵字）、日常（其他）
- 緊急事件標記為「立刻分析」
- 日常事件標記為「活動時蒐集，休息時整理」

與架構書的對應：
- §4.2 事件分類：自動判斷事件類型，觸發對應提示詞
- §9 核心設計決定：分類基於事件內容和來源，不依賴硬編碼規則
"""

import logging
from datetime import datetime, timezone
from dataclasses import dataclass
from typing import List, Optional

from pis.core.event import Event, EventStore

logger = logging.getLogger(__name__)


@dataclass
class ClassificationResult:
    """分類結果"""

    event_id: str
    event_type: str  # emergency / fall / purchase / schedule / onboarding_name / conversation / delivery / travel / daily
    confidence: float  # 0.0-1.0
    urgency: str  # immediate / normal / deferred
    reason: str  # 分類理由


class EventClassifier:
    """PIS 簡易事件分類器

    根據事件來源（source）和內容（content），自動判斷事件類型。
    分類結果決定使用哪一組提示詞模組給 AI 分析。

    分類規則：
    1. 緊急事件（emergency）：來源為 audio + 撞擊感測 / 跌倒檢測 → 立刻分析
    2. 消費事件（purchase）：來源為 payment → 自動判斷為購買行為
    3. 行程事件（schedule）：來源為 calendar → 自動判斷為行程
    4. 對話事件（conversation）：來源為 audio + 對話關鍵字 → 正常處理
    5. 外送事件（delivery）：來源為 keyboard + 下單關鍵字 → 執行下單
    6. 行程規劃事件（travel）：來源為 keyboard/calendar + 出行關鍵字 → 執行出行規劃
    7. Onboarding 設定名稱事件（onboarding_name）：來源為 keyboard + 設定名稱意圖 → 由 AI 分析提取名稱
    8. 日常事件（daily）：來源為 keyboard / audio 無關鍵字 → 延後處理

    分類優先順序：emergency > fall > purchase > schedule > onboarding_name > conversation > delivery > travel > daily
    """

    def __init__(self, event_store: Optional[EventStore] = None):
        self.event_store = event_store

    def classify(self, event: Event) -> ClassificationResult:
        """分類單一事件

        Args:
            event: 待分類事件

        Returns:
            分類結果
        """
        source = event.source
        content = event.content.lower()

        # 1. 緊急事件檢查（最高優先級）
        if self._is_emergency(event):
            return ClassificationResult(
                event_id=event.id,
                event_type="emergency",
                confidence=0.9,
                urgency="immediate",
                reason=f"緊急事件：來源={source}，內容包含緊急關鍵字",
            )

        # 1.5 跌倒檢測（來源為跌倒/撞擊感測器或內容包含跌倒關鍵字）
        if self._is_fall(event):
            is_sensor = source in ("fall_sensor", "impact_sensor")
            return ClassificationResult(
                event_id=event.id,
                event_type="fall",
                confidence=0.9 if is_sensor else 0.85,
                urgency="immediate" if is_sensor else "normal",
                reason=f"跌倒/撞擊檢測：來源={source}，內容包含跌倒關鍵字",
            )

        # 2. 消費事件檢查
        if source == "payment":
            return ClassificationResult(
                event_id=event.id,
                event_type="purchase",
                confidence=0.95,
                urgency="normal",
                reason=f"支付通知：來源={source}",
            )

        # 3. 行程事件檢查
        if source == "calendar":
            return ClassificationResult(
                event_id=event.id,
                event_type="schedule",
                confidence=0.9,
                urgency="normal",
                reason=f"行程事件：來源={source}",
            )

        # 4. Onboarding 設定名稱事件檢查
        if source == "keyboard" and self._is_onboarding_name(content):
            return ClassificationResult(
                event_id=event.id,
                event_type="onboarding_name",
                confidence=0.7,
                urgency="normal",
                reason=f"Onboarding 設定名稱：來源={source}，內容包含設定名稱意圖",
            )

        # 5. 對話事件檢查
        if source == "audio" and self._is_conversation(content):
            return ClassificationResult(
                event_id=event.id,
                event_type="conversation",
                confidence=0.7,
                urgency="normal",
                reason=f"對話事件：來源={source}，內容包含對話模式",
            )

        # 5. 外送事件檢查（keyboard + 下單關鍵字）
        if source == "keyboard" and self._is_delivery_request(content):
            return ClassificationResult(
                event_id=event.id,
                event_type="delivery",
                confidence=0.8,
                urgency="normal",
                reason=f"外送需求：來源={source}，內容包含下單關鍵字",
            )

        # 6. 行程規劃事件檢查（keyboard/calendar + 出行關鍵字）
        if (source in ("keyboard", "calendar")) and self._is_travel_request(content):
            return ClassificationResult(
                event_id=event.id,
                event_type="travel",
                confidence=0.8,
                urgency="normal",
                reason=f"出行需求：來源={source}，內容包含出行關鍵字",
            )

        # 7. 預設：日常事件
        return ClassificationResult(
            event_id=event.id,
            event_type="daily",
            confidence=0.5,
            urgency="deferred",
            reason=f"日常事件：來源={source}，無特定分類特徵",
        )

    def classify_batch(self, events: List[Event]) -> List[ClassificationResult]:
        """批量分類事件

        Args:
            events: 待分類事件清單

        Returns:
            分類結果清單（按事件順序）
        """
        results = []
        for event in events:
            result = self.classify(event)
            results.append(result)
            logger.info(f"[Classifier] {event.id[:8]}: {result.event_type} (urgency={result.urgency}, confidence={result.confidence:.2f})")

        return results

    def _is_emergency(self, event: Event) -> bool:
        """檢查是否為緊急事件

        判斷依據：
        - 來源為 audio 且內容包含緊急關鍵字
        - 撞擊感測數據
        - 跌倒檢測數據
        """
        source = event.source
        content = event.content.lower()

        # 緊急關鍵字列表（不包含跌倒/摔落，這些由 _is_fall 處理）
        emergency_keywords = [
            "撞擊", "碰撞", "車禍",
            "緊急", "救命", "help", "emergency",
            "事故", "受傷", "流血", "昏迷",
        ]

        # 來源為 audio 且包含緊急關鍵字
        if source == "audio":
            for keyword in emergency_keywords:
                if keyword in content:
                    return True

        # 檢查 event_type 是否已標記為 emergency
        if event.event_type == "emergency":
            return True

        return False

    def _is_fall(self, event: Event) -> bool:
        """檢查是否為跌倒事件

        判斷依據：
        - 來源為 fall_sensor
        - 內容包含跌倒關鍵字（跌倒/摔倒/摔落）
        - 事件類型為 fall
        """
        source = event.source
        content = event.content.lower()

        # 跌倒關鍵字
        fall_keywords = ["跌倒", "摔倒", "摔落"]

        # 來源為跌倒感測器或撞擊感測器
        if source in ("fall_sensor", "impact_sensor"):
            return True

        # 來源為 audio 且內容包含跌倒關鍵字
        if source == "audio":
            for keyword in fall_keywords:
                if keyword in content:
                    return True

        # 檢查 event_type 是否已標記為 fall
        if event.event_type == "fall":
            return True

        return False

    def _is_onboarding_name(self, content: str) -> bool:
        """檢查內容是否為設定名稱意圖

        判斷依據：
        - 包含設定名稱關鍵字（叫/取名/名字/稱呼）
        - 例如：「那你就叫做柳如煙」、「我想叫你小灰」
        """
        name_keywords = ["叫", "取名", "名字", "稱呼", "命名"]
        for kw in name_keywords:
            if kw in content:
                return True
        return False

    def _is_conversation(self, content: str) -> bool:
        """檢查內容是否為對話模式

        判斷依據：
        - 包含對話關鍵字
        - 長句結構（非單一字詞）
        - 問句結構
        """
        conversation_indicators = [
            "嗎", "呢", "吧", "啊", "唉", "喔", "哦",
            "為什麼", "怎麼", "什麼", "誰", "哪裡",
            "你", "我", "他", "她",
            "今天", "昨天", "明天",
            "好", "壞", "喜歡", "不喜歡",
            "謝謝", "抱歉", "不好意思",
        ]

        indicator_count = sum(1 for ind in conversation_indicators if ind in content)

        # 至少包含 2 個對話指示器，且內容長度 > 5
        return indicator_count >= 2 and len(content) > 5

    def _is_delivery_request(self, content: str) -> bool:
        """檢查內容是否為下單需求"""
        delivery_keywords = [
            "訂購", "下單", "買", "點", "外送",
            "飲料", "餐廳", "晚餐", "午餐", "早餐",
            "蜜雪冰城", "15%", "全家", "7-11", "蝦皮",
        ]
        return any(kw in content for kw in delivery_keywords)

    def _is_travel_request(self, content: str) -> bool:
        """檢查內容是否為出行需求"""
        travel_keywords = [
            "叫車", "計程車", "搭", "火車", "高鐵",
            "飛機", "訂房", "住宿", "出門", "去",
            "搭車", "開車", "行程", "時間", "氣象",
        ]
        return any(kw in content for kw in travel_keywords)

    def get_event_type_from_source(self, source: str) -> str:
        """根據來源判斷事件類型（簡易判斷）

        Args:
            source: 事件來源

        Returns:
            事件類型
        """
        source_type_map = {
            "audio": "conversation",
            "payment": "purchase",
            "calendar": "schedule",
            "gps": "daily",
            "keyboard": "daily",
            "impact_sensor": "emergency",
            "fall_sensor": "emergency",
        }
        return source_type_map.get(source, "daily")
