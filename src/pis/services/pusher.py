"""通知資格、內容生成、休息抑制與真實送達狀態。

只有需要決策或具有記憶證據的重要資訊才通知；普通閒聊與內部記錄不推播。
這個模組不宣稱已執行外送、出行、日曆或緊急聯絡等外部操作。
"""

from dataclasses import dataclass
from typing import Callable, Optional
from uuid import NAMESPACE_URL, uuid5

from pis.core.interaction import DecisionService, DecisionStore, NotificationRecord


@dataclass
class PushNotification:
    """尚未送達的通知內容；送達時間以 NotificationRecord 為準。"""

    message: str
    title: str
    priority: str = "normal"
    needs_response: bool = False
    response_options: list[str] | None = None
    category: str = "important_info"
    # 相容舊介面的欄位，不再填入生成時間冒充送達時間。
    pushed_at: Optional[str] = None


class PushPolicy:
    """推送政策；自訂類型清單不能繞過內部記錄與證據限制。"""

    _default_pushable: set = {
        "emergency",
        "fall",
        "schedule",
        "delivery",
        "travel",
    }
    _default_blocked: set = {"daily", "purchase"}
    crisis_mode: str = "normal"

    def __init__(self) -> None:
        self.pushable_event_types: set = set(self._default_pushable)
        self.blocked_event_types: set = set(self._default_blocked)

    def block_event_type(self, event_type: str) -> None:
        self.blocked_event_types.add(event_type)

    def unblock_event_type(self, event_type: str) -> None:
        if event_type in ("daily", "purchase"):
            return
        self.blocked_event_types.discard(event_type)
        self.pushable_event_types.add(event_type)


class Pusher:
    """判斷通知資格並根據原始事件生成內容，不處理實際送達。"""

    def __init__(self, policy: PushPolicy | None = None):
        self._policy = policy or PushPolicy()
        self._rejections: dict[str, list[str]] = {}

    @property
    def policy(self) -> PushPolicy:
        return self._policy

    @staticmethod
    def _has_memory_evidence(stage) -> bool:
        """膠囊必須完整對應原事件，且有效維度能追溯原文或時間。"""
        capsule = stage.capsule
        event = stage.event
        if capsule is None or capsule.raw_content != event.content:
            return False
        if event.id not in capsule.related_events:
            return False
        has_evidence = False
        for dimension in capsule.dimensions:
            if not (dimension.context or dimension.tags or dimension.score > 0):
                continue
            if not dimension.evidence:
                return False
            for quote in dimension.evidence:
                valid_quote = quote in event.content or (
                    dimension.name == "time" and quote in event.timestamp
                )
                if not valid_quote:
                    return False
                has_evidence = True
        return has_evidence

    def should_push(self, pipeline_stage, resting: bool = False) -> bool:
        """檢查來源、危機模式、決策類別與可追溯證據。"""
        classification = pipeline_stage.classification
        if classification is None or pipeline_stage.deferred:
            return False
        event_type = classification.event_type
        if event_type in ("daily", "purchase"):
            return False
        if event_type in self._policy.blocked_event_types:
            return False
        if event_type == "conversation":
            if pipeline_stage.notification_category not in (
                "decision_required", "important_info",
            ):
                return False
        elif event_type not in self._policy.pushable_event_types:
            return False
        if self._policy.crisis_mode == "quiet":
            return False
        if pipeline_stage.notification_category == "internal":
            return False

        # 模型離線時，緊急感測原始事件仍可通知，不等待記憶分析。
        immediate_emergency = (
            event_type in ("emergency", "fall")
            and classification.urgency == "immediate"
        )
        if immediate_emergency:
            return True
        if resting:
            return False
        return self._has_memory_evidence(pipeline_stage)

    def generate_push(self, pipeline_stage, resting: bool = False) -> PushNotification | None:
        if not self.should_push(pipeline_stage, resting=resting):
            return None
        event = pipeline_stage.event
        classification = pipeline_stage.classification
        capsule = pipeline_stage.capsule
        category = pipeline_stage.notification_category
        if category not in ("decision_required", "important_info"):
            category = self._determine_category(event, classification)
        priority = self._determine_priority(event, classification, category)
        needs_response = category == "decision_required"
        title, message, options = self._compose_message(
            event, classification, category, capsule
        )
        return PushNotification(
            title=title,
            message=message,
            priority=priority,
            needs_response=needs_response,
            response_options=options if needs_response else None,
            category=category,
        )

    def record_rejection(self, event_type: str, reason: str) -> None:
        self._rejections.setdefault(event_type, []).append(reason)
        if len(self._rejections[event_type]) >= 2:
            self._policy.block_event_type(event_type)

    def get_rejection_count(self, event_type: str) -> int:
        return len(self._rejections.get(event_type, []))

    def _determine_category(self, event, classification) -> str:
        if classification.event_type in (
            "emergency", "fall", "schedule", "travel", "delivery",
        ):
            return "decision_required"
        return "important_info"

    def _determine_priority(self, event, classification, category: str) -> str:
        if (
            classification.event_type in ("emergency", "fall")
            and classification.urgency == "immediate"
        ):
            return "critical"
        if category == "decision_required":
            return "high"
        return "normal"

    def _compose_message(self, event, classification, category: str, capsule) -> tuple:
        event_type = classification.event_type
        content = event.content
        if category == "decision_required":
            return (
                f"⚠️ {self._event_type_label(event_type)}",
                self._decision_required_message(event_type, content, classification),
                self._decision_required_options(event_type),
            )
        return (
            f"ℹ️ {self._event_type_label(event_type)}",
            self._important_info_message(event_type, content, classification, capsule),
            None,
        )

    def _event_type_label(self, event_type: str) -> str:
        return {
            "emergency": "緊急事件",
            "fall": "跌倒檢測",
            "schedule": "行程提醒",
            "delivery": "外送通知",
            "travel": "出行資訊",
            "conversation": "對話分析",
            "daily": "日常記錄",
            "purchase": "消費紀錄",
        }.get(event_type, event_type)

    def _decision_required_message(self, event_type: str, content: str, classification) -> str:
        """只根據事件證據提出方案；未接通的資料與操作絕不補寫成成功。"""
        if event_type == "emergency":
            return f"系統偵測到緊急事件，需要立即處理。\n內容：{content}\n\n建議：立即確認用戶安全狀態。"
        if event_type == "schedule":
            return (
                f"行程內容：{content}\n\n"
                "目前可執行：保存您的確認，或記錄修改需求。\n"
                "外部日曆、天氣與路線服務尚未接通，沒有建立日曆、查詢天氣、"
                "規劃路線或設定外部鬧鐘。"
            )
        if event_type == "delivery":
            return (
                f"外送需求：{content}\n\n"
                "目前可執行：保存您的選擇；實際下單必須連接外送平台。\n"
                "外送平台尚未接通，沒有查證店家、品項、價格或送達時間，也不會自動下單。"
            )
        if event_type == "travel":
            return (
                f"出行需求：{content}\n\n"
                "目前可執行：保存您的選擇；實際訂票必須連接出行服務。\n"
                "班次、票價、天氣、路線與訂票服務尚未接通，"
                "因此沒有已查證的完整購票方案，也不會訂票。"
            )
        if event_type == "fall":
            return f"系統偵測到跌倒事件：{content}\n\n建議：立即檢查用戶狀態。"
        return f"收到{self._event_type_label(event_type)}。\n內容：{content}"

    def _important_info_message(self, event_type: str, content: str, classification, capsule) -> str:
        message = f"資訊提醒：{content}"
        if capsule is not None:
            message += "\n\n已記錄至 PIS 膠囊。"
        return message

    def _decision_required_options(self, event_type: str) -> list[str]:
        if event_type in ("emergency", "fall"):
            return ["確認安全", "需要協助", "稍後處理"]
        if event_type in ("schedule", "travel"):
            return ["確認行程", "修改行程", "稍後確認"]
        if event_type == "delivery":
            return ["確認外送", "取消外送", "稍後確認"]
        return ["要", "不要"]


class NotificationService:
    """協調通知、休息與決策；sender 成功返回才算送達。"""

    def __init__(
        self,
        store: DecisionStore,
        pusher: Optional[Pusher] = None,
        decisions: Optional[DecisionService] = None,
    ):
        self.store = store
        self.pusher = pusher or Pusher()
        self.decisions = decisions or DecisionService(store)

    @staticmethod
    def _notification_id(event_id: str) -> str:
        return str(uuid5(NAMESPACE_URL, f"pis:notification:{event_id}"))

    def process(self, stage, sender: Optional[Callable] = None) -> Optional[NotificationRecord]:
        push = self.pusher.generate_push(stage)
        if push is None:
            return None
        notification_id = self._notification_id(stage.event.id)
        record = self.store.get_notification(notification_id)
        if record is None:
            decision_id = (
                str(uuid5(NAMESPACE_URL, f"pis:decision:{stage.event.id}"))
                if push.needs_response else None
            )
            evidence = [stage.event.content]
            if stage.event.timestamp not in evidence:
                evidence.append(stage.event.timestamp)
            record = NotificationRecord(
                notification_id=notification_id,
                event_id=stage.event.id,
                event_type=stage.classification.event_type,
                title=push.title,
                message=push.message,
                priority=push.priority,
                category=push.category,
                needs_response=push.needs_response,
                response_options=list(push.response_options or []),
                evidence=evidence,
                decision_id=decision_id,
                status=(
                    "held"
                    if self.store.is_resting() and push.priority != "critical"
                    else "pending"
                ),
            )
            self.store.create_notification(record)
            # INSERT OR IGNORE 後必須讀回權威狀態，不能沿用本機舊快照。
            record = self.store.get_notification(notification_id)
        if record.status == "pending" and sender is not None:
            self._deliver(record, sender)
        return self.store.get_notification(notification_id)

    def _deliver(self, record: NotificationRecord, sender: Callable) -> bool:
        # 已存在的 pending 也不能在休息或危機靜默期間送出。
        if record.status != "pending" or self.pusher.policy.crisis_mode == "quiet":
            return False
        if self.store.is_resting() and record.priority != "critical":
            return False
        claim_token = self.store.claim_notification_delivery(record.notification_id)
        if claim_token is None:
            return False
        record = self.store.get_notification(record.notification_id)
        if self.store.is_resting() and record.priority != "critical":
            self.store.release_delivery_claim(record.notification_id, claim_token)
            return False
        try:
            result = sender(record)
            if result is False:
                raise RuntimeError("通知接收端拒絕此通知")
        except Exception as error:
            self.store.mark_delivery_failed(
                record.notification_id, str(error), claim_token
            )
            return False
        return self.store.mark_notification_delivered(
            record.notification_id, claim_token
        )

    def flush(self, sender: Callable) -> list[NotificationRecord]:
        """只送 pending；失敗保留，delivered 絕不重送。"""
        if self.pusher.policy.crisis_mode == "quiet":
            return []
        records = self.store.list_notifications(("pending",))
        for record in records:
            if self.store.is_resting() and record.priority != "critical":
                continue
            self._deliver(record, sender)
        return self.store.list_notifications(("pending",))

    def start_rest(self, pipeline, sender: Optional[Callable] = None) -> list[NotificationRecord]:
        self.store.set_resting(True)
        stages = pipeline.process_all_pending()
        records = [self.process(stage, sender=sender) for stage in stages]
        return [record for record in records if record is not None]

    def end_rest(self) -> int:
        self.store.set_resting(False)
        return self.store.release_held()
