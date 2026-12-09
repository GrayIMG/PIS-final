"""PIS 模擬事件注入器（Mock Event Injector）

用於 Phase 1 測試和驗證，模擬手機端感測器傳事件。

注入事件類型：
- collision: 碰撞感測器觸發
- fall: 跌倒檢測
- conversation: 對話（關鍵字觸發）
- purchase: 支付通知
- schedule: 行程
- daily: 日常（位置移動、碎碎念）
- delivery: 外送
- travel: 出行
"""

import random
from datetime import datetime, timezone
from typing import Optional

from pis.core.event import Event
from pis.core.pipeline import EventPipeline, PipelineStage


class EventInjector:
    """模擬事件注入器

    生成模擬事件 → 送入管道 → 追蹤結果
    """

    def __init__(self, pipeline: EventPipeline):
        self.pipeline = pipeline
        self._injection_log: list = []

    def inject(self, event_type: str, content: Optional[str] = None) -> PipelineStage:
        """注入模擬事件

        Args:
            event_type: 事件類型（collision/conversation/purchase/schedule/daily/delivery/travel/fall）
            content: 可選的自訂內容

        Returns:
            PipelineStage 管道處理結果
        """
        event = self._create_mock_event(event_type, content)
        stage = self.pipeline.process_event(event)
        self._injection_log.append({
            "event_type": event_type,
            "content": event.content,
            "source": event.source,
            "result": {
                "dedup": stage.dedup_result,
                "classified": stage.classification.event_type if stage.classification else None,
                "deferred": stage.deferred,
                "error": stage.error,
                "has_capsule": stage.capsule is not None,
                "llm_response": stage.llm_response is not None,
            },
        })
        return stage

    def inject_collision(self) -> PipelineStage:
        """注入碰撞感測器事件"""
        return self.inject("collision", "碰撞感測器觸發")

    def inject_fall(self, content: Optional[str] = None) -> PipelineStage:
        """注入跌倒檢測事件"""
        content = content or "跌倒檢測觸發"
        return self.inject("fall", content)

    def inject_conversation(self, content: Optional[str] = None) -> PipelineStage:
        """注入對話事件"""
        default_contents = [
            "下週三見面",
            "出差",
            "買飲料",
            "今天天氣真好",
            "好累啊",
        ]
        content = content or random.choice(default_contents)
        return self.inject("conversation", content)

    def inject_purchase(self, merchant: str = "霸王茶姬", amount: int = 55) -> PipelineStage:
        """注入消費事件"""
        content = f"{merchant} {amount}元"
        return self.inject("purchase", content)

    def inject_schedule(self, content: Optional[str] = None) -> PipelineStage:
        """注入行程事件"""
        content = content or "下週三下午三點會議"
        return self.inject("schedule", content)

    def inject_daily(self, content: Optional[str] = None) -> PipelineStage:
        """注入日常事件"""
        content = content or "今天天氣真好"
        return self.inject("daily", content)

    def inject_delivery(self, content: Optional[str] = None) -> PipelineStage:
        """注入外送事件"""
        content = content or "點一杯蜜雪冰城"
        return self.inject("delivery", content)

    def inject_travel(self, content: Optional[str] = None) -> PipelineStage:
        """注入出行事件"""
        content = content or "要叫車去機場"
        return self.inject("travel", content)

    def _create_mock_event(self, event_type: str, content: str) -> Event:
        """建立模擬事件

        Args:
            event_type: 注入事件類型
            content: 事件內容

        Returns:
            Event 實例
        """
        source_map = {
            "collision": "impact_sensor",
            "fall": "fall_sensor",
            "conversation": "audio",
            "purchase": "payment",
            "schedule": "calendar",
            "daily": "gps",
            "delivery": "keyboard",
            "travel": "keyboard",
        }
        source = source_map.get(event_type, "keyboard")

        return Event.create(
            source=source,
            content=content,
            event_type=event_type,
        )

    def get_injection_log(self) -> list:
        """取得注入日誌"""
        return list(self._injection_log)

    def clear_injection_log(self):
        """清除注入日誌"""
        self._injection_log.clear()


# =============================================================================
# CLI 入口
# =============================================================================

def main():
    """CLI 入口

    用法：
        python -m pis.cli inject --type conversation --content "下週三見面"
    """
    import argparse
    from pis.core.event import EventStore
    from pis.core.prompts import PromptModuleLoader
    from pis.core.pipeline import EventPipeline

    parser = argparse.ArgumentParser(
        prog="pis.inject",
        description="PIS 模擬事件注入器",
    )
    sub = parser.add_subparsers(dest="command", help="命令")

    inject = sub.add_parser("inject", help="注入模擬事件")
    inject.add_argument("--type", "-t", required=True,
                        choices=["collision", "fall", "conversation", "purchase",
                                 "schedule", "daily", "delivery", "travel"],
                        help="事件類型")
    inject.add_argument("--content", "-c", default=None,
                        help="事件內容（可選）")

    args = parser.parse_args()

    if args.command != "inject":
        parser.print_help()
        return

    # 建立管道
    event_store = EventStore(":memory:")
    prompt_loader = PromptModuleLoader()
    pipeline = EventPipeline(
        event_store=event_store,
        prompt_loader=prompt_loader,
    )

    injector = EventInjector(pipeline)
    stage = injector.inject(args.type, args.content)

    result = injector.get_injection_log()[-1]["result"]
    print(f"注入事件: {args.type} - {args.content or ''}")
    print(f"來源: {result.get('source', 'N/A')}")
    print(f"分類結果: {result['classified']}")
    print(f"延後處理: {result['deferred']}")
    print(f"膠囊生成: {result['has_capsule']}")
    print(f"LLM 回覆: {result['llm_response']}")
    print(f"錯誤: {result.get('error', '無')}")


if __name__ == "__main__":
    main()
