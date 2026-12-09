"""PIS CLI — 事件注入、休息整理與持久化狀態查詢。"""

import argparse
import sys
from pathlib import Path

_src = Path(__file__).resolve().parent.parent
if str(_src) not in sys.path:
    sys.path.insert(0, str(_src))

from pis.core.event import EventStore, get_default_db_path  # noqa: E402
from pis.core.interaction import DecisionError, DecisionStore, NotificationRecord  # noqa: E402
from pis.core.pipeline import EventPipeline  # noqa: E402
from pis.core.prompts import PromptModuleLoader  # noqa: E402
from pis.core.tag_universe import TagUniverse  # noqa: E402
from pis.services.injector import EventInjector  # noqa: E402
from pis.services.pusher import NotificationService, Pusher  # noqa: E402


def _pipeline(llm: bool = False) -> EventPipeline:
    loader = PromptModuleLoader()
    loader.load_all()
    connector = None
    if llm:
        from pis.core.pipeline import LLMConnector
        connector = LLMConnector()
    return EventPipeline(EventStore(get_default_db_path()), loader, connector)


def _print_notification(record: NotificationRecord) -> bool:
    """完整寫入終端機才算 CLI 送達；輸出失敗時保留 pending。"""
    try:
        print(f"[{record.title}] {record.message}")
        if record.response_options:
            print(f"選項：{'／'.join(record.response_options)}（決策 {record.decision_id}）")
        sys.stdout.flush()
        return True
    except (OSError, UnicodeError):
        return False


def _print_delivery(record: NotificationRecord) -> None:
    if record.status == "held":
        print(f"休息中，通知已暫存：{record.title}")
    elif record.status == "delivered":
        print(f"通知已送達 CLI：{record.title}（{record.delivered_at}）")
    else:
        print(f"通知尚未送達：{record.title}；{record.delivery_error or '等待輸出'}")


def cmd_start(args):
    from pis.ui.chat import main as chat_main
    chat_main(args.port)


def cmd_inject(args):
    pipeline = _pipeline(llm=getattr(args, "llm", False))
    notifications = NotificationService(DecisionStore(get_default_db_path()))
    stage = EventInjector(pipeline).inject(args.type, args.content)
    print(f"注入事件: {args.type} - {args.content or ''}")
    print(f"分類結果: {stage.classification.event_type if stage.classification else '無'}")
    print(f"延後處理: {stage.deferred}")
    print(f"膠囊生成: {stage.capsule is not None}")
    print(f"錯誤: {stage.error or '無'}")
    if stage.capsule:
        print(f"記憶提取來源: {stage.capsule_source}")
        for dim in stage.capsule.dimensions:
            if dim.context or dim.tags:
                print(f"  {dim.name}: {dim.context} | 標籤={dim.tags}")
    if stage.capsule_error:
        print(f"記憶提取狀態: {stage.capsule_error}")
    if stage.llm_response:
        print(f"AI 分析: {stage.llm_response}")
    elif stage.llm_error:
        print(f"AI 離線: {stage.llm_error}")
    record = notifications.process(stage, sender=_print_notification)
    if record:
        _print_delivery(record)
    elif stage.deferred:
        print("事件已持久保存，待休息時整理。")
    else:
        print("此事件不需主動通知（普通閒聊、內部記錄或證據不足）。")


def cmd_rest(args):
    pipeline = _pipeline(llm=getattr(args, "llm", False))
    notifications = NotificationService(DecisionStore(get_default_db_path()))
    if args.start:
        records = notifications.start_rest(pipeline, sender=_print_notification)
        for record in records:
            _print_delivery(record)
        print(
            f"已開始休息；剩餘待整理 {len(pipeline.get_pending_events())} 件；"
            f"暫存通知 {len(notifications.store.list_notifications(('held',)))} 件。"
        )
    else:
        released = notifications.end_rest()
        print(f"已結束休息，釋放 {released} 件暫存通知。")
        pending_ids = [
            record.notification_id
            for record in notifications.store.list_notifications(("pending",))
        ]
        notifications.flush(_print_notification)
        for notification_id in pending_ids:
            _print_delivery(notifications.store.get_notification(notification_id))


def cmd_respond(args):
    """回覆已送達決策，並把真實執行狀態顯示給使用者。"""
    store = DecisionStore(get_default_db_path())
    notifications = NotificationService(store)
    try:
        try:
            if args.decision_id:
                result = notifications.decisions.respond(args.decision_id, args.response)
            else:
                result = notifications.decisions.respond_to_text(args.response)
        except DecisionError as error:
            print(f"決策未處理：{error}")
            return False
        if result is None:
            print("沒有找到符合這句回覆的待確認決策，未執行任何外部操作。")
            return False
        print(result.message)
        print(f"決策編號：{result.decision.id}")
        print(f"決策狀態：{result.decision.status}")
        print(f"外部操作已執行：{'是' if result.executed else '否'}")
        if result.decision.external_reference:
            print(f"外部執行憑證：{result.decision.external_reference}")
        return True
    finally:
        store.close()


def cmd_status(args):
    pipeline = _pipeline()
    store = DecisionStore(get_default_db_path())
    print("=== PIS 系統狀態 ===")
    print(f"事件總數:     {pipeline.event_store.count()}")
    print(f"膠囊總數:     {pipeline.capsule_store.count()}")
    print(f"待處理事件數: {len(pipeline.get_pending_events())}")
    print(f"休息中:       {store.is_resting()}")
    print(f"待送達通知數: {len(store.list_notifications(('pending',)))}")
    print(f"休息暫存通知: {len(store.list_notifications(('held',)))}")
    print(f"已載入模組數: {len(pipeline.prompt_loader.load_all())}")
    print(f"事件類型:     {', '.join(pipeline.prompt_loader.get_all_event_types())}")
    print(f"可推送類型:   {', '.join(sorted(Pusher().policy.pushable_event_types))}")


def main():
    parser = argparse.ArgumentParser(prog="pis", description="PIS — 事件處理系統")
    sub = parser.add_subparsers(dest="command", help="可用命令")
    start = sub.add_parser("start", help="啟動聊天伺服器（port 8765）")
    start.add_argument("--port", "-p", type=int, default=8765)
    inject = sub.add_parser("inject", help="注入測試事件")
    inject.add_argument("--type", "-t", required=True, choices=[
        "collision", "fall", "conversation", "purchase",
        "schedule", "daily", "delivery", "travel",
    ])
    inject.add_argument("--content", "-c", default=None)
    inject.add_argument("--llm", action="store_true", help="同時呼叫直連本地 LLM")
    rest = sub.add_parser("rest", help="開始或結束休息")
    mode = rest.add_mutually_exclusive_group(required=True)
    mode.add_argument("--start", action="store_true", help="保存休息狀態並整理待辦")
    mode.add_argument("--end", action="store_true", help="釋放暫存並實際輸出通知")
    rest.add_argument("--llm", action="store_true", help="整理時使用直連本地 LLM")
    respond = sub.add_parser("respond", help="回答要／不要或明確選項，查看真實決策結果")
    respond.add_argument("--decision-id", "-d", help="決策編號；省略時使用最新待確認決策")
    respond.add_argument("--response", "-r", required=True, help="要、不要或通知列出的完整選項")
    sub.add_parser("status", help="檢查系統狀態")
    args = parser.parse_args()
    if args.command == "start":
        cmd_start(args)
    elif args.command == "inject":
        cmd_inject(args)
    elif args.command == "rest":
        cmd_rest(args)
    elif args.command == "respond":
        if not cmd_respond(args):
            raise SystemExit(1)
    elif args.command == "status":
        cmd_status(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
