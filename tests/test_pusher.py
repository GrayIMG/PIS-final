"""主動通知的證據、決策、危機靜默與休息規則。"""

import sys
sys.path.insert(0, "src")

from pis.core.capsule import Capsule
from pis.core.classify import ClassificationResult
from pis.core.event import Event
from pis.core.pipeline import PipelineStage
from pis.services.pusher import PushPolicy, Pusher


def evidence_capsule(event: Event) -> Capsule:
    capsule = Capsule(
        id=f"capsule-{event.id}",
        timestamp=event.timestamp,
        related_events=[event.id],
        raw_content=event.content,
        extraction_source="fallback",
    )
    capsule.update_dimension("time", 1.0, [], event.timestamp)
    capsule.get_dimension("time").evidence = [event.timestamp]
    capsule.update_dimension("event", 0.9, [event.event_type], event.content)
    capsule.get_dimension("event").evidence = [event.content]
    return capsule


def make_stage(
    event_type: str,
    content: str = "測試內容",
    urgency: str = "normal",
    source: str = "keyboard",
    evidence: bool = True,
    category: str | None = None,
) -> PipelineStage:
    event = Event.create(source, content, event_type=event_type)
    return PipelineStage(
        event=event,
        classification=ClassificationResult(
            event_id=event.id,
            event_type=event_type,
            confidence=0.9,
            urgency=urgency,
            reason="測試分類",
        ),
        capsule=evidence_capsule(event) if evidence else None,
        notification_category=category,
    )


def test_default_pushable_excludes_internal_and_normal_conversation():
    policy = PushPolicy()
    assert "conversation" not in policy.pushable_event_types
    assert "purchase" in policy.blocked_event_types
    assert "daily" in policy.blocked_event_types
    policy.unblock_event_type("purchase")
    assert "purchase" in policy.blocked_event_types


def test_emergency_sensor_does_not_wait_for_model_evidence():
    stage = make_stage("emergency", "救命", urgency="immediate", evidence=False)
    assert Pusher().should_push(stage, resting=True)
    notification = Pusher().generate_push(stage)
    assert notification.priority == "critical"
    assert notification.pushed_at is None


def test_schedule_and_delivery_have_options_and_traceable_content():
    for event_type, content in (
        ("schedule", "明天上午十點會議"),
        ("delivery", "點珍珠奶茶"),
        ("travel", "叫計程車去機場"),
    ):
        stage = make_stage(event_type, content)
        notification = Pusher().generate_push(stage)
        assert notification is not None
        assert notification.needs_response
        assert notification.response_options
        assert content in notification.message


def test_non_immediate_fall_is_not_critical_during_rest():
    stage = make_stage("fall", "使用者回報跌倒", urgency="normal")
    assert not Pusher().should_push(stage, resting=True)
    assert Pusher().generate_push(stage).priority == "high"


def test_normal_conversation_and_internal_records_do_not_push():
    assert not Pusher().should_push(make_stage("conversation", "今天心情很好", source="audio"))
    assert not Pusher().should_push(make_stage("purchase", "全家 50 元", source="payment"))
    assert not Pusher().should_push(make_stage("daily", "走到客廳"))


def test_analyzer_can_mark_conversation_as_important_with_evidence():
    stage = make_stage(
        "conversation", "明天要服用藥物", source="audio", category="important_info"
    )
    notification = Pusher().generate_push(stage)
    assert notification is not None
    assert notification.category == "important_info"
    assert notification.response_options is None


def test_missing_wrong_or_unrelated_capsule_evidence_blocks_push():
    assert not Pusher().should_push(make_stage("schedule", evidence=False))
    wrong_text = make_stage("schedule")
    wrong_text.capsule.raw_content = "不相干的內容"
    assert not Pusher().should_push(wrong_text)
    wrong_id = make_stage("schedule")
    wrong_id.capsule.related_events = []
    assert not Pusher().should_push(wrong_id)
    no_dimension_evidence = make_stage("schedule")
    no_dimension_evidence.capsule.get_dimension("event").evidence = []
    assert not Pusher().should_push(no_dimension_evidence)


def test_rest_only_allows_immediate_emergency():
    assert not Pusher().should_push(make_stage("schedule"), resting=True)
    assert not Pusher().should_push(make_stage("travel"), resting=True)
    assert Pusher().should_push(
        make_stage("fall", "感測器觸發", urgency="immediate"), resting=True
    )


def test_crisis_quiet_blocks_all_even_emergency():
    policy = PushPolicy()
    policy.crisis_mode = "quiet"
    pusher = Pusher(policy)
    assert not pusher.should_push(make_stage("schedule"))
    assert not pusher.should_push(make_stage("emergency", urgency="immediate"))


def test_deferred_and_unknown_types_do_not_push():
    stage = make_stage("schedule")
    stage.deferred = True
    assert not Pusher().should_push(stage)
    assert not Pusher().should_push(make_stage("unknown_type"))


def test_rejections_block_future_type_but_not_other_types():
    pusher = Pusher()
    pusher.record_rejection("schedule", "不需要")
    pusher.record_rejection("schedule", "太頻繁")
    assert pusher.get_rejection_count("schedule") == 2
    assert not pusher.should_push(make_stage("schedule"))
    assert pusher.should_push(make_stage("emergency", urgency="immediate"))
