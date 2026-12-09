"""P1-06 簡易事件分類器測試

合格標準：
- 能自動判斷事件類型：緊急事件（撞擊/跌倒）、對話（對話關鍵字）、消費（購買行為）、行程（時間/地點關鍵字）、Onboarding 設定名稱、日常（其他）
- 緊急事件標記為「立刻分析」
- 日常事件標記為「活動時蒐集，休息時整理」
- Onboarding 設定名稱 → 由 AI 分析提取名稱
"""

import pytest
import sys

sys.path.insert(0, "src")

from pis.core.event import Event
from pis.core.classify import EventClassifier, ClassificationResult


class TestEventClassifierBasic:
    """測試分類器基本操作"""

    def test_create_classifier(self):
        classifier = EventClassifier()
        assert classifier is not None

    def test_classify_payment_event(self):
        event = Event.create(
            source="payment",
            content="霸王茶姬 55元",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "purchase"
        assert result.urgency == "normal"
        assert result.confidence == 0.95

    def test_classify_calendar_event(self):
        event = Event.create(
            source="calendar",
            content="明天下午三點會議",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "schedule"
        assert result.urgency == "normal"
        assert result.confidence == 0.9

    def test_classify_default_event(self):
        event = Event.create(
            source="gps",
            content="位於台北市信義區",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "daily"
        assert result.urgency == "deferred"
        assert result.confidence == 0.5


class TestEventClassifierEmergency:
    """測試緊急事件分類"""

    def test_emergency_collision_keyword(self):
        event = Event.create(
            source="audio",
            content="撞擊！好痛！",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "emergency"
        assert result.urgency == "immediate"
        assert result.confidence == 0.9

    def test_emergency_fall_keyword(self):
        event = Event.create(
            source="audio",
            content="跌倒！救命！",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "emergency"
        assert result.urgency == "immediate"

    def test_emergency_car_accident_keyword(self):
        event = Event.create(
            source="audio",
            content="車禍！好疼！",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "emergency"
        assert result.urgency == "immediate"

    def test_emergency_english_keyword(self):
        event = Event.create(
            source="audio",
            content="help! emergency!",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "emergency"
        assert result.urgency == "immediate"

    def test_emergency_impact_sensor(self):
        event = Event.create(
            source="impact_sensor",
            content="撞擊感測數據：加速度 5.2g",
        )
        result = EventClassifier().classify(event)
        # 撞擊感測器 → fall 事件類型，immediate urgency
        assert result.event_type == "fall"
        assert result.urgency == "immediate"
        assert result.confidence == 0.9

    def test_emergency_fall_sensor(self):
        event = Event.create(
            source="fall_sensor",
            content="跌倒感測數據：角度 85°",
        )
        result = EventClassifier().classify(event)
        # 跌倒感測器 → fall 事件類型，immediate urgency
        assert result.event_type == "fall"
        assert result.urgency == "immediate"
        assert result.confidence == 0.9

    def test_emergency_existing_event_type(self):
        event = Event.create(
            source="audio",
            content="測試",
            event_type="emergency",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "emergency"
        assert result.urgency == "immediate"


class TestEventClassifierConversation:
    """測試對話事件分類"""

    def test_conversation_question(self):
        event = Event.create(
            source="audio",
            content="今天天氣真好嗎？我喜歡",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "conversation"
        assert result.urgency == "normal"

    def test_conversation_long_sentence(self):
        event = Event.create(
            source="audio",
            content="我昨天跟朋友去吃了一間很棒的餐廳",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "conversation"
        assert result.urgency == "normal"

    def test_audio_not_conversation_too_short(self):
        """短內容不視為對話"""
        event = Event.create(
            source="audio",
            content="唉",
        )
        result = EventClassifier().classify(event)
        # 太短，不是對話，也不是緊急事件 → daily
        assert result.event_type == "daily"
        assert result.urgency == "deferred"

    def test_audio_not_conversation_no_keywords(self):
        """無對話指示詞"""
        event = Event.create(
            source="audio",
            content="台北信義區",
        )
        result = EventClassifier().classify(event)
        # 無對話指示詞 → daily
        assert result.event_type == "daily"


class TestEventClassifierBatch:
    """測試批量分類"""

    def test_classify_batch(self):
        classifier = EventClassifier()
        events = [
            Event.create(source="payment", content="7-11 30元"),
            Event.create(source="audio", content="撞擊！"),
            Event.create(source="gps", content="台北"),
        ]
        results = classifier.classify_batch(events)
        assert len(results) == 3
        assert results[0].event_type == "purchase"
        assert results[1].event_type == "emergency"
        assert results[2].event_type == "daily"

    def test_classify_batch_preserves_order(self):
        classifier = EventClassifier()
        events = [
            Event.create(source="calendar", content="會議"),
            Event.create(source="audio", content="對話嗎？我喜歡"),
            Event.create(source="gps", content="台北"),
        ]
        results = classifier.classify_batch(events)
        assert results[0].event_type == "schedule"
        assert results[1].event_type == "conversation"
        assert results[2].event_type == "daily"


class TestEventClassifierSourceType:
    """測試來源判斷事件類型"""

    def test_source_to_event_type(self):
        classifier = EventClassifier()
        assert classifier.get_event_type_from_source("audio") == "conversation"
        assert classifier.get_event_type_from_source("payment") == "purchase"
        assert classifier.get_event_type_from_source("calendar") == "schedule"
        assert classifier.get_event_type_from_source("gps") == "daily"
        assert classifier.get_event_type_from_source("keyboard") == "daily"
        assert classifier.get_event_type_from_source("impact_sensor") == "emergency"
        assert classifier.get_event_type_from_source("fall_sensor") == "emergency"
        assert classifier.get_event_type_from_source("unknown") == "daily"


class TestClassificationResult:
    """測試分類結果資料結構"""

    def test_create_result(self):
        result = ClassificationResult(
            event_id="test-001",
            event_type="purchase",
            confidence=0.95,
            urgency="normal",
            reason="支付通知",
        )
        assert result.event_id == "test-001"
        assert result.event_type == "purchase"
        assert result.confidence == 0.95
        assert result.urgency == "normal"
        assert result.reason == "支付通知"

    def test_result_fields(self):
        result = ClassificationResult(
            event_id="test-001",
            event_type="emergency",
            confidence=0.9,
            urgency="immediate",
            reason="緊急事件",
        )
        assert hasattr(result, "event_id")
        assert hasattr(result, "event_type")
        assert hasattr(result, "confidence")
        assert hasattr(result, "urgency")
        assert hasattr(result, "reason")


class TestEventClassifierOnboardingName:
    """測試 Onboarding 設定名稱事件分類"""

    def test_onboarding_name_called(self):
        """「那你就叫做柳如煙」→ onboarding_name"""
        event = Event.create(
            source="keyboard",
            content="那你就叫做柳如煙",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "onboarding_name"
        assert result.urgency == "normal"
        assert result.confidence == 0.7

    def test_onboarding_name_i_want_to_call_you(self):
        """「我想叫你小灰」→ onboarding_name"""
        event = Event.create(
            source="keyboard",
            content="我想叫你小灰",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "onboarding_name"

    def test_onboarding_name_has_name_keyword(self):
        """「你叫什麼名字？」→ onboarding_name"""
        event = Event.create(
            source="keyboard",
            content="你叫什麼名字？",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "onboarding_name"

    def test_onboarding_name_requires_keyboard_source(self):
        """audio 來源不觸發 onboarding_name"""
        event = Event.create(
            source="audio",
            content="那你就叫做柳如煙",
        )
        result = EventClassifier().classify(event)
        # audio + 設定名稱意圖 → 不是 onboarding_name（是 conversation）
        assert result.event_type != "onboarding_name"

    def test_onboarding_name_no_keyword_not_onboarding(self):
        """無關鍵字 → daily"""
        event = Event.create(
            source="keyboard",
            content="今天天氣真好",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "daily"
