"""PIS 事件處理管道（Event Pipeline）

串接 P1-01 到 P1-07 的所有模組為完整處理流程：
    接收 → 去重 → 儲存 → 分類 → 匹配提示詞 → LLM 分析 → 膠囊生成 → 標籤更新

三種處理路徑：
1. 緊急事件（urgency=immediate）：串行執行，立即處理
2. 日常事件（urgency=deferred）：記錄但不立即分析，等用戶觸發或批量處理
3. 一般事件（urgency=normal）：正常流程

錯誤處理：任一階段失敗不導致管道崩潰，記錄錯誤並跳過後續階段

與架構書的對應：
- §4.1 事件接收與儲存
- §4.2 事件分類
- §4.3 膠囊生成
- §4.4 標籤宇宙
"""

import logging
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Optional, List
from uuid import uuid4

from pis.core.event import Event, EventStore
from pis.core.dedup import DedupEngine, DedupConfig
from pis.core.classify import EventClassifier, ClassificationResult
from pis.core.prompts import (
    PromptModule,
    PromptModuleLoader,
    resolve_data_sources,
    DataContext,
    AIPermission,
    build_capsule_extraction_messages,
)
from pis.core.capsule import (
    Capsule,
    CapsuleStore,
    CapsuleValidationError,
    parse_ai_capsule,
)
from pis.core.tag_universe import TagUniverse
from pis.core.pending import PendingEventStore
from pis.core.llm import (
    DEFAULT_FALLBACK_BASE_URLS,
    LLMAdapter,
    LLMConnectionError,
    LLMResponseError,
    LLMTimeoutError,
)

logger = logging.getLogger(__name__)


# =============================================================================
# 管道階段結果
# =============================================================================

@dataclass
class PipelineStage:
    """管道階段結果"""

    event: Event
    dedup_result: Optional[bool] = None  # True = 重複
    classification: Optional[ClassificationResult] = None
    prompt_module: Optional[PromptModule] = None
    resolved_data: Optional[dict] = None
    llm_response: Optional[str] = None
    llm_error: Optional[str] = None
    capsule: Optional[Capsule] = None
    capsule_source: Optional[str] = None  # ai / fallback
    capsule_error: Optional[str] = None
    error: Optional[str] = None
    deferred: bool = False
    # 只有可信任分析器明確給出推播類別時，普通對話才可能推播。
    notification_category: Optional[str] = None


# =============================================================================
# 同步 LLM 包裝器
# =============================================================================

class LLMConnector:
    """同步 LLM 連接器，主要端點失敗時切換到純 LLAMACPP 備用端點。

    僅供「無執行中事件迴圈」的環境使用（CLI、測試、或 worker thread）。
    FastAPI 等 async 環境請以 asyncio.to_thread 呼叫，避免巢狀事件迴圈。
    顯式注入 adapter 的單元測試不會自動增加網路備用端點。
    """

    def __init__(
        self,
        adapter: Optional[LLMAdapter] = None,
        fallback_adapters: Optional[list[LLMAdapter]] = None,
    ):
        self.primary_adapter = adapter or LLMAdapter()
        self.adapter = self.primary_adapter
        if fallback_adapters is not None:
            self.fallback_adapters = list(fallback_adapters)
        elif adapter is None:
            self.fallback_adapters = [
                LLMAdapter(
                    base_url=url,
                    api_key=self.primary_adapter.api_key,
                    model=self.primary_adapter.model,
                    timeout=self.primary_adapter.timeout,
                    max_retries=self.primary_adapter.max_retries,
                    max_tokens=self.primary_adapter.max_tokens,
                )
                for url in DEFAULT_FALLBACK_BASE_URLS
                if url != self.primary_adapter.base_url
            ]
        else:
            self.fallback_adapters = []

    @property
    def fallback_base_urls(self) -> list[str]:
        return [adapter.base_url for adapter in self.fallback_adapters]

    @property
    def using_fallback(self) -> bool:
        return self.adapter is not self.primary_adapter

    def _candidate_adapters(self) -> list[LLMAdapter]:
        """上次成功的端點優先，其後才嘗試主要與其餘備用端點。"""
        candidates = []
        for adapter in (self.adapter, self.primary_adapter, *self.fallback_adapters):
            if all(adapter is not existing for existing in candidates):
                candidates.append(adapter)
        return candidates

    def send(self, messages: list[dict]) -> dict:
        """發送完整訊息；所有端點都失敗時回報最後一個真實錯誤。"""
        import asyncio

        async def _chat():
            errors = []
            for candidate in self._candidate_adapters():
                if candidate is not self.adapter and candidate is not self.primary_adapter:
                    # 備用伺服器可能載入不同模型，不能沿用主要模型名稱。
                    model = candidate.available_model()
                    if isinstance(model, str) and model.strip():
                        candidate.model = model.strip()
                try:
                    result = await candidate.chat(messages)
                except (LLMConnectionError, LLMTimeoutError, LLMResponseError) as error:
                    errors.append(error)
                    logger.warning("[LLM] 端點失敗：%s；%s", candidate.base_url, error)
                    continue
                if candidate is not self.adapter:
                    logger.warning("[LLM] 切換至可用端點：%s", candidate.base_url)
                self.adapter = candidate
                return result
            if errors:
                raise errors[-1]
            raise LLMConnectionError("沒有可用的 LLM 端點")

        return asyncio.run(_chat())

    def extract_capsule(
        self,
        event: Event,
        classification: ClassificationResult,
        resolved_data: Optional[dict],
        validation_error: Optional[str] = None,
        previous_response: Optional[str] = None,
    ) -> str:
        """以獨立請求提取記憶；契約錯誤時可提供一次具體補正回饋。"""
        messages = build_capsule_extraction_messages(
            content=event.content,
            timestamp=event.timestamp,
            source=event.source,
            event_type=classification.event_type,
            resolved_data=resolved_data,
        )
        if validation_error:
            messages.extend([
                {"role": "assistant", "content": previous_response or ""},
                {
                    "role": "user",
                    "content": (
                        "上一個 JSON 未通過事實與格式驗證，錯誤是："
                        f"{validation_error}\n"
                        "請根據原始事件重新輸出完整五維 JSON，修正這個錯誤。"
                        "每個有效維度都必須附可直接在 content 找到的連續原文，"
                        "time 也可使用 timestamp 的原文片段；不得省略證據或補造事實。"
                    ),
                },
            ])
        result = self.send(messages)
        return result.get("content", "") if isinstance(result, dict) else str(result)

    def is_available(self) -> bool:
        """依序檢查主要與備用端點，並記錄實際可用的模型 ID。"""
        for candidate in self._candidate_adapters():
            model = candidate.available_model()
            if isinstance(model, str) and model.strip():
                candidate.model = model.strip()
                self.adapter = candidate
                return True
        return False


# =============================================================================
# 事件處理管道
# =============================================================================


class EventPipeline:
    """事件處理管道

    串接：接收 → 去重 → 分類 → 匹配提示詞 → LLM 分析 → 膠囊生成 → 標籤更新

    三種處理路徑：
    1. 緊急事件（urgency=immediate）：串行執行，立即處理
    2. 日常事件（urgency=deferred）：記錄但不立即分析，等用戶觸發或批量處理
    3. 按需查詢（urgency=normal）：正常流程

    錯誤處理：任一階段失敗不導致管道崩潰，記錄錯誤並跳過後續階段
    """

    def __init__(
        self,
        event_store: EventStore,
        prompt_loader: PromptModuleLoader,
        llm_connector: Optional[LLMConnector] = None,
        tag_universe: Optional[TagUniverse] = None,
        capsule_store: Optional[CapsuleStore] = None,
        pending_store: Optional[PendingEventStore] = None,
    ):
        """初始化管道

        Args:
            event_store: 事件儲存（必須）
            prompt_loader: 提示詞模組載入器（必須）
            llm_connector: LLM 連接器（可選，為 None 時使用降級膠囊）
            tag_universe: 標籤宇宙（可選，為 None 時建立預設實例）
            capsule_store: 膠囊儲存（可選，預設與事件共用資料庫檔）
            pending_store: 延後事件儲存（可選，重啟時恢復待處理項目）
        """
        self.event_store = event_store
        self.prompt_loader = prompt_loader
        self.llm_connector = llm_connector
        self.dedup_engine = DedupEngine(event_store)
        self.classifier = EventClassifier()
        self.tag_universe = tag_universe or TagUniverse()
        self.capsule_store = capsule_store or CapsuleStore(event_store.db_path)
        self.pending_store = pending_store or PendingEventStore(event_store.db_path)
        self._pending_events: List[Event] = self.pending_store.all()

        # 重啟後從持久化膠囊重建標籤統計，不再只留下事件而遺失記憶。
        for stored_capsule in self.capsule_store.all():
            self.tag_universe.ingest(stored_capsule)

    def process_event(self, event: Event, _skip_store: bool = False, _suppress_deferred: bool = False) -> PipelineStage:
        """處理單一事件，完整流程

        步驟：
        1. 去重檢查（DedupEngine.check）
        2. 如果重複 → 返回結果（error="deduplicated"）
        3. 儲存事件（EventStore.insert）
        4. 分類事件（EventClassifier.classify）
        5. 根據 urgency 決定路徑：
           - immediate → 繼續後續步驟（LLM 分析、膠囊生成）
           - deferred → 記錄為待處理，返回結果
           - normal → 繼續後續步驟
        6. 匹配提示詞模組（PromptModuleLoader.get_by_event_type）
        7. 解析數據來源（resolve_data_sources）
        8. 調用 LLM 分析（LLMConnector.send）
        9. 生成膠囊（Capsule + update_dimension）
        10. 更新標籤宇宙（TagUniverse.ingest）
        11. 返回 PipelineStage

        Args:
            event: 要處理的事件
            _skip_store: 內部參數，跳過去重與儲存（用於處理待處理事件時）
            _suppress_deferred: 內部參數，抑制 deferred 事件重新入隊（用於 re-processing 時）

        Returns:
            PipelineStage 包含所有階段結果
        """
        stage = PipelineStage(event=event)

        # Step 1-2: 去重與儲存（可選跳過，用於 re-processing deferred events）
        if not _skip_store:
            try:
                if self.dedup_engine.check(event):
                    stage.dedup_result = True
                    stage.error = "deduplicated"
                    logger.info(f"[Pipeline] 去重：{event.id[:8]} ({event.source}:{event.content[:30]})")
                    return stage
                stage.dedup_result = False

                success = self.event_store.insert(event)
                if not success:
                    stage.error = "insert_failed"
                    logger.warning(f"[Pipeline] 插入失敗（重複）：{event.id[:8]}")
                    return stage
                logger.info(f"[Pipeline] 儲存：{event.id[:8]} ({event.source}:{event.content[:30]})")
            except Exception as e:
                stage.error = f"store_error: {e}"
                logger.warning(f"[Pipeline] 儲存失敗: {e}")
                return stage
        else:
            # 已存在的事件：跳過去重與儲存，但仍需分類
            stage.dedup_result = False

        # Step 3: 分類
        try:
            classification = self.classifier.classify(event)
            stage.classification = classification
            logger.info(
                f"[Pipeline] 分類：{event.id[:8]} -> {classification.event_type} "
                f"(urgency={classification.urgency}, confidence={classification.confidence:.2f})"
            )
        except Exception as e:
            stage.error = f"classify_error: {e}"
            logger.warning(f"[Pipeline] 分類失敗: {e}")
            return stage

        # Step 4: 根據 urgency 決定路徑
        urgency = stage.classification.urgency

        if urgency == "deferred" and not _suppress_deferred:
            # 日常事件：先落盤再回報延後，重啟後仍可恢復待整理項目。
            stage.deferred = True
            try:
                self.pending_store.enqueue(event)
                self._pending_events = self.pending_store.all()
                stage.error = "deferred"
                logger.info(f"[Pipeline] 延後處理：{event.id[:8]} ({event.source}:{event.content[:30]})")
            except Exception as e:
                stage.error = f"pending_error: {e}"
                logger.warning(f"[Pipeline] 延後事件保存失敗: {e}")
            return stage
        elif urgency == "deferred":
            # _suppress_deferred 時：不加入待處理列表，繼續正常流程
            pass

        # Step 5: 匹配提示詞模組
        try:
            event_type = stage.classification.event_type
            prompt_module = self.prompt_loader.get_by_event_type(event_type)
            stage.prompt_module = prompt_module
            if prompt_module is None:
                logger.warning(
                    f"[Pipeline] 無對應提示詞模組：event_type={event_type}"
                )
            else:
                logger.info(
                    f"[Pipeline] 提示詞匹配：{event.id[:8]} -> {prompt_module.name}"
                )
        except Exception as e:
            logger.warning(f"[Pipeline] 提示詞匹配失敗: {e}")

        # Step 6: 解析數據來源
        try:
            if stage.prompt_module:
                stage.resolved_data = resolve_data_sources(stage.prompt_module, self.event_store)
            else:
                # 沒有提示詞模組時仍嘗試解析通用數據
                data_ctx = DataContext(self.event_store)
                stage.resolved_data = {
                    "recent_events": data_ctx.get_recent_events(time_minutes=60, limit=50),
                }
        except Exception as e:
            stage.resolved_data = {}
            logger.warning(f"[Pipeline] 數據來源解析失敗: {e}")

        # Step 7: LLM 分析（可選）
        if self.llm_connector is not None:
            try:
                # system：PIS 身份 + 模組思考方向 + 解析出的上下文證據（完整送達，不丟棄）
                system_parts = [
                    "你是 PIS（Personal Intelligence System），使用者的私人陪伴系統。"
                    "給出具體、溫暖、簡短的回應，不問開放式問題。"
                    "只能根據本次輸入與提供的上下文，不得虛構使用者的數量、杯數、次數、習慣、紀錄或個人資訊；"
                    "原文未提供數量時不得自行補成一杯、一份或一個；"
                    "支付只代表購買，不代表已食用、已飲用或已使用；"
                    "沒有預算、價格紀錄或偏好證據時，不評論價格是否合理、是否超標或是否符合偏好；"
                    "未提供使用者姓名或稱謂時不得自行稱呼；"
                    "不得承諾尚未發生或未提供實際執行結果的未來功能與自動動作；"
                    "證據不足就明確說不知道，不得為了顯得熟悉而編造。", 
                ]
                if stage.prompt_module:
                    system_parts.append(stage.prompt_module.context)
                    system_parts.append(f"思考方向：{stage.prompt_module.thinking_direction}")
                if stage.resolved_data:
                    system_parts.append(
                        "相關上下文資料（JSON）：\n"
                        + json.dumps(stage.resolved_data, ensure_ascii=False, default=str)
                    )
                messages = [
                    {"role": "system", "content": "\n\n".join(p for p in system_parts if p)},
                    {"role": "user", "content": event.content},
                ]
                llm_result = self.llm_connector.send(messages)
                stage.llm_response = llm_result.get("content", "") if isinstance(llm_result, dict) else str(llm_result)
                logger.info(f"[Pipeline] LLM 回覆：{len(stage.llm_response or '')} 字元")
            except Exception as e:
                logger.warning(f"[Pipeline] LLM 分析失敗（不中斷流程）: {e}")
                stage.llm_response = None
                stage.llm_error = str(e)

        # Step 8: AI 記憶提取與持久化；失敗時保留明確標記的原始事實膠囊。
        capsule_added = False
        try:
            capsule = self._generate_capsule(event, stage)
            stage.capsule = capsule
            capsule_added = self.capsule_store.add(capsule)
            if not capsule_added:
                # 同一事件已有膠囊：沿用既有記錄，不重複計入標籤宇宙。
                stage.capsule = self.capsule_store.get_by_event_id(event.id) or capsule
            logger.info(
                "[Pipeline] 膠囊生成：%s（來源=%s，新增=%s）",
                stage.capsule.id[:8],
                stage.capsule_source,
                capsule_added,
            )
        except Exception as e:
            stage.error = f"capsule_error: {e}"
            logger.warning(f"[Pipeline] 膠囊生成或儲存失敗: {e}")

        # Step 9: 只有新膠囊才更新標籤宇宙；啟動時已還原舊膠囊。
        if stage.capsule is not None and capsule_added:
            try:
                self.tag_universe.ingest(stage.capsule)
            except Exception as e:
                logger.warning(f"[Pipeline] 標籤宇宙更新失敗: {e}")

        # Step 10: 自由對話不能靠提示詞假裝可靠；無依據內容必須明確降級。
        if stage.llm_response:
            stage.llm_response = self._ground_llm_response(stage)

        return stage

    @staticmethod
    def _ground_llm_response(stage: PipelineStage) -> str:
        """過濾可由程式判定的無依據數量、行為延伸與開放式提問。"""
        response = stage.llm_response or ""
        raw_content = stage.event.content
        reasons: list[str] = []

        quantity_pattern = re.compile(
            r"(?:\d+(?:\.\d+)?|[零一二兩三四五六七八九十百千]+)\s*"
            r"(?:杯|份|個|次|碗|瓶|罐|張|趟|人|元|塊|美元|美金|日圓|日幣)"
        )
        raw_quantities = {
            re.sub(r"\s+", "", match.group())
            for match in quantity_pattern.finditer(raw_content)
        }
        for match in quantity_pattern.finditer(response):
            quantity = re.sub(r"\s+", "", match.group())
            if quantity not in raw_quantities:
                reasons.append(f"原文沒有數量或金額：{match.group()}")

        currency_pattern = re.compile(r"[$¥￥€£]\s*\d+(?:\.\d+)?")
        raw_amounts = {
            re.search(r"\d+(?:\.\d+)?", match.group()).group()
            for match in quantity_pattern.finditer(raw_content)
            if re.search(r"(?:元|塊|美元|美金|日圓|日幣)$", match.group().replace(" ", ""))
        }
        raw_amounts.update(
            re.search(r"\d+(?:\.\d+)?", match.group()).group()
            for match in currency_pattern.finditer(raw_content)
        )
        for match in currency_pattern.finditer(response):
            amount = re.search(r"\d+(?:\.\d+)?", match.group()).group()
            if amount not in raw_amounts:
                reasons.append(f"原文沒有貨幣金額：{match.group()}")

        if (
            stage.event.source == "payment"
            and re.search(r"(?:喝|吃|使用)(?:了|完)", response)
            and not re.search(r"(?:喝|吃|使用)(?:了|完)", raw_content)
        ):
            reasons.append("支付只證明購買，不能延伸為已食用或已使用")

        questions = re.findall(r"[^。！？\n]*[？?]", response)
        for question in questions:
            # 封閉的確認可以保留；「你覺得呢」等開放式問題不可把負擔交還給用戶。
            if not re.search(r"(?:嗎|嘛|是否|要不要|可否|可以嗎|好嗎|要嗎)[？?]\s*$", question.strip()):
                reasons.append(f"回覆包含開放式提問：{question.strip()}")

        if not reasons:
            return response

        logger.warning("[Pipeline] AI 對話未通過事實檢查：%s", "；".join(reasons))
        return (
            "AI 回覆未通過事實檢查，已改用本次原始內容：\n"
            f"{raw_content}\n\n"
            "沒有採用 AI 額外補上的描述。"
        )

    def _generate_capsule(self, event: Event, stage: PipelineStage) -> Capsule:
        """AI 輸出可補正一次；仍不合格才明確降級，絕不放寬證據驗證。"""
        if self.llm_connector is not None:
            raw_extraction = None
            validation_error = None
            for attempt in range(2):
                try:
                    if validation_error is None:
                        raw_extraction = self.llm_connector.extract_capsule(
                            event,
                            stage.classification,
                            stage.resolved_data,
                        )
                    else:
                        raw_extraction = self.llm_connector.extract_capsule(
                            event,
                            stage.classification,
                            stage.resolved_data,
                            validation_error=validation_error,
                            previous_response=raw_extraction,
                        )
                    capsule = parse_ai_capsule(
                        raw_extraction,
                        event_id=event.id,
                        timestamp=event.timestamp,
                        raw_content=event.content,
                        event_type=stage.classification.event_type,
                    )
                    stage.capsule_source = "ai"
                    return capsule
                except CapsuleValidationError as error:
                    validation_error = str(error)
                    if attempt == 0:
                        logger.info(f"[Pipeline] AI 記憶契約錯誤，要求補正一次: {error}")
                        continue
                    stage.capsule_error = validation_error
                    logger.warning(
                        f"[Pipeline] AI 記憶補正後仍不合格，改用降級膠囊: {error}"
                    )
                except (
                    LLMConnectionError,
                    LLMTimeoutError,
                    LLMResponseError,
                ) as error:
                    # 連線異常不值得重試拖延；程式缺陷仍應如實向外拋出。
                    stage.capsule_error = str(error)
                    logger.warning(f"[Pipeline] AI 記憶提取失敗，改用降級膠囊: {error}")
                    break
        else:
            stage.capsule_error = "未配置 LLM，使用原始事件降級膠囊"

        stage.capsule_source = "fallback"
        return self._generate_fallback_capsule(event, stage)

    @staticmethod
    def _generate_fallback_capsule(event: Event, stage: PipelineStage) -> Capsule:
        """只保留已知時間、分類與原文，不推測店家、金額、情緒或行為細節。"""
        capsule = Capsule(
            id=str(uuid4()),
            timestamp=event.timestamp,
            related_events=[event.id],
            raw_content=event.content,
            extraction_source="fallback",
            extraction_error=stage.capsule_error,
        )
        capsule.update_dimension("time", 1.0, [], event.timestamp)
        capsule.get_dimension("time").evidence = [event.timestamp]
        classification_type = stage.classification.event_type
        capsule.update_dimension(
            "event",
            stage.classification.confidence,
            [classification_type],
            event.content,
        )
        capsule.get_dimension("event").evidence = [event.content]
        return capsule

    def process_batch(self, events: List[Event]) -> List[PipelineStage]:
        """批量處理事件，保持原始順序"""
        stages = []
        for event in events:
            stage = self.process_event(event)
            stages.append(stage)
        logger.info(f"[Pipeline] 批量處理完成：{len(stages)} 個事件")
        return stages

    def get_pending_events(self) -> List[Event]:
        """從持久化佇列取得待處理事件，而不是只看本次程序的記憶體。"""
        self._pending_events = self.pending_store.all()
        return list(self._pending_events)

    def process_pending(self, event_id: str) -> PipelineStage:
        """處理待辦；失敗保留佇列，成功取得膠囊後才完成。"""
        event = next(
            (item for item in self.get_pending_events() if item.id == event_id),
            None,
        )
        if event is None:
            stage = PipelineStage(
                event=Event.create("keyboard", f"ID not found: {event_id}")
            )
            stage.error = "not_found"
            return stage

        logger.info(f"[Pipeline] 處理待處理事件：{event_id[:8]}")
        try:
            stage = self.process_event(
                event,
                _skip_store=True,
                _suppress_deferred=True,
            )
        except Exception as error:
            stage = PipelineStage(event=event)
            stage.error = f"pending_processing_error: {error}"

        if stage.error is not None or stage.capsule is None:
            self.pending_store.record_failure(
                event_id,
                stage.error or "未取得記憶膠囊",
            )
            self.get_pending_events()
            return stage

        try:
            self.pending_store.complete(event_id)
        except Exception as error:
            stage.error = f"pending_complete_error: {error}"
            return stage
        self.get_pending_events()
        return stage

    def process_all_pending(self) -> List[PipelineStage]:
        """依序整理全部待辦，單項失敗不清空其他待辦。"""
        events = self.get_pending_events()
        stages = [self.process_pending(event.id) for event in events]
        logger.info(f"[Pipeline] 批量處理待處理：{len(stages)} 個事件")
        return stages
