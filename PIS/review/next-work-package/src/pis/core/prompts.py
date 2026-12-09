"""PIS 提示詞模組系統

設計原則：
- 提示詞模組只定義「思考方向」，不定義「必須得出什麼結論」
- 模組定義格式為 JSON，存放於 src/pis/core/prompts/ 目錄
- 模組載入器自動掃描目錄，支援熱更新
- 根據事件分類器輸出的 event_type 自動匹配對應提示詞模組
- AI 權限分級：三元分級（autonomous / requires_user_confirmation / forbidden）

與架構書的對應：
- §4.2 事件分類：自動判斷事件類型，觸發對應提示詞
- §9 核心設計決定：提示詞模組化，可獨立更新
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Optional

logger = logging.getLogger(__name__)


# =============================================================================
# 欄位名稱 → EventStore 查詢方法映射表
# =============================================================================
# 將 PromptModule.required_data 中的欄位名稱映射到 DataContext 可查詢的參數組合。
# 此映射表為唯讀設計，不允許寫入。未在此表中的欄位將返回 None。

_FIELD_TO_QUERY_MAPPING: dict[str, dict] = {
    "recent_events": {"method": "get_recent_events", "params": {"time_minutes": 60}},
    "location": {"method": "get_events_by_source", "params": {"source": "gps"}},
    "emergency_contacts": {"method": "get_recent_events", "params": {"source": "audio", "limit": 10}},
    "impact_strength": {"method": "get_recent_events", "params": {"source": "sensor", "limit": 1}},
    "user_consciousness": {"method": "get_recent_events", "params": {"source": "audio", "limit": 1}},
    "purchase_history": {"method": "get_events_by_source", "params": {"source": "payment"}},
    "contact_info": {"method": "get_recent_events", "params": {"source": "contact"}},
    "calendar_entries": {"method": "get_events_by_source", "params": {"source": "calendar"}},
    "recent_messages": {"method": "get_recent_events", "params": {"source": "keyboard"}},
    "audio_transcripts": {"method": "get_recent_events", "params": {"source": "audio"}},
    "gps_locations": {"method": "get_events_by_source", "params": {"source": "gps"}},
    "user_preference": {"method": "get_recent_events", "params": {"source": "payment", "limit": 10}},
}


# =============================================================================
# DataContext — EventStore 可訪問方法包裝器
# =============================================================================

class DataContext:
    """EventStore 可訪問方法的輕量包裝器

    封裝 EventStore 的查詢方法，自動施加 auth_scope 過濾，
    確保只返回符合權限範圍的事件。

    Args:
        event_store: EventStore 實例
        auth_scope: 認證範圍（"public" / "private" / "confidential"）

    Usage:
        ctx = DataContext(event_store, "private")
        events = ctx.get_recent_events(time_minutes=60)
        locations = ctx.get_events_by_source("gps")
        count = ctx.get_event_count()
    """

    def __init__(self, event_store: object, auth_scope: str = "private") -> None:
        """初始化 DataContext

        Args:
            event_store: EventStore 實例
            auth_scope: 認證範圍，預設 "private"
        """
        self._event_store = event_store
        self._auth_scope = auth_scope

    def get_recent_events(self, time_minutes: int = 60, limit: int = 50, source: str | None = None) -> list:
        """取得最近的事件列表

        呼叫 EventStore.query_by_time()，並依 auth_scope 過濾。
        可選按 source 過濾。

        Args:
            time_minutes: 時間範圍（分鐘），預設 60
            limit: 最大返回數量，預設 50
            source: 可選來源過濾

        Returns:
            Event 列表（按時間降序排列）
        """
        now = datetime.now(timezone.utc)
        from datetime import timedelta
        start = (now - timedelta(minutes=time_minutes)).isoformat()

        events = self._event_store.query_by_time(start=start, limit=limit)

        if source is not None:
            events = [e for e in events if e.source == source]

        if self._auth_scope == "private":
            return [e for e in events if e.auth_scope in ("private", "confidential")]
        elif self._auth_scope == "confidential":
            return [e for e in events if e.auth_scope == "confidential"]
        else:  # public — return all
            return list(events)

    def get_events_by_source(self, source: str, limit: int = 50) -> list:
        """按來源取得事件列表

        呼叫 EventStore.query_by_source()，並依 auth_scope 過濾。

        Args:
            source: 事件來源（如 "gps", "audio", "payment"）
            limit: 最大返回數量，預設 50

        Returns:
            Event 列表（按時間降序排列）
        """
        events = self._event_store.query_by_source(source=source, limit=limit)

        if self._auth_scope == "private":
            return [e for e in events if e.auth_scope in ("private", "confidential")]
        elif self._auth_scope == "confidential":
            return [e for e in events if e.auth_scope == "confidential"]
        else:
            return list(events)

    def get_event_count(self) -> int:
        """取得符合權限範圍的事件總數

        注意：目前 EventStore.count() 不支援逐筆過濾，
        因此此方法直接回傳 EventStore.count() 的結果。

        Returns:
            事件總數
        """
        return self._event_store.count()


# =============================================================================
# resolve_data_sources() — required_data → 查詢參數映射
# =============================================================================

def resolve_data_sources(module: "PromptModule", event_store: object) -> dict:
    """將模組的 required_data 映射為 DataContext 可查詢的資料

    讀取 _FIELD_TO_QUERY_MAPPING，將 module.required_data 中的每個欄位名稱
    轉換為對應的 DataContext 查詢參數，並立即執行查詢。

    Args:
        module: PromptModule 實例
        event_store: EventStore 實例

    Returns:
        {field_name: [events]} 字典。未映射的欄位值為 None。
    """
    data_ctx = DataContext(event_store)
    result: dict = {}

    for field_name in module.required_data:
        if field_name in _FIELD_TO_QUERY_MAPPING:
            query_params = _FIELD_TO_QUERY_MAPPING[field_name]
            method_name = query_params["method"]
            params = query_params["params"]

            method = getattr(data_ctx, method_name, None)
            if method is not None:
                result[field_name] = method(**params)
            else:
                logger.warning(
                    f"[resolve_data_sources] DataContext 找不到方法: {method_name}"
                )
                result[field_name] = None
        else:
            logger.debug(
                f"[resolve_data_sources] 欄位 {field_name!r} 不在映射表中，返回 None"
            )
            result[field_name] = None

    return result


CAPSULE_EXTRACTION_SYSTEM_PROMPT = """你是 PIS 的時空膠囊記憶提取器。你的唯一工作是從輸入事件提取可證實的記憶，不與使用者聊天。

只輸出一個 JSON 物件，不要 Markdown、註解或額外說明。格式如下：
{
  "dimensions": [
    {"name": "time", "score": 0.0, "tags": [], "context": "", "evidence": []},
    {"name": "location", "score": 0.0, "tags": [], "context": "", "evidence": []},
    {"name": "people", "score": 0.0, "tags": [], "context": "", "evidence": []},
    {"name": "event", "score": 0.0, "tags": [], "context": "", "evidence": []},
    {"name": "material", "score": 0.0, "tags": [], "context": "", "evidence": []}
  ]
}

規則：
1. dimensions 必須剛好包含五個物件，name 只能是 time、location、people、event、material 且各出現一次。沒有資訊的維度仍不得省略，必須保留 score=0、tags=[]、context=""、evidence=[]。
2. 每個有內容的維度都必須提供 evidence。evidence 是直接從輸入 content 複製的連續原文，不可改字、翻譯或補字；time 可改從輸入 timestamp 複製。無法提供證據時，該維度必須完全空白。
3. score 是該維度資訊的明確程度，必須是 0 到 1 的數字；tags 是使用繁體中文的寬泛分類字串陣列，不可把店名、商品名當標籤。
4. time 記錄日期與時間；若 content 沒有明確時間，time.context 直接複製 timestamp，不自行換算時區。location 只記錄原文的城市、區域、店名或地點；people 記錄人物、人數與可證實的情緒；event 記錄實際行為、意圖或計畫並明確區分；material 記錄物品名稱、數量與金額。people、event、material 的 context 只能組合 evidence 原文，不得加入原文沒有的姓名、稱謂、城市或行為。
5. location.context 只能由 evidence 中的地名或店名組成。本系統把支付商家視為消費地點：source=payment 且 content 有商家時，商家原文必須放在 location.context，禁止留空，即使沒有城市或地址也一樣。location.evidence 只能複製商家或地點名稱片段，不得複製整段 content，也不得把商品、金額混入地點。不得加入品牌英文、城市推測或任何原文沒有的資訊。
6. 商品、原文明確提供的數量與價格放 material.context。原文有商品時，material.context 必須同時保留商品名稱與金額，material.evidence 必須包含商品名稱的原文片段，不可只提供金額或商家名稱。所有數字必須出現在原文，未提供的杯數或數量不可寫 1，不得推測。
7. 支付示例：content=「商家甲商品乙 55 元」時，location.evidence=["商家甲"]、location.context="商家甲"；material.context 必須同時含「商品乙」與「55 元」，material.evidence 必須含「商品乙」與金額原文。不得把整段 content 當作地點。
8. 「討論不等於做」：想買、計畫、聊天提到，不得寫成已購買或已完成；應在 event.context 如實標明意圖或計畫。
9. 不補全未知資訊，不沿用上文無關資料，不輸出任何 JSON 以外的文字。"""


def build_capsule_extraction_messages(
    *,
    content: str,
    timestamp: str,
    source: str,
    event_type: str,
    resolved_data: dict | None = None,
) -> list[dict]:
    """建立工作包 B 的結構化記憶提取請求。"""
    event_payload = {
        "content": content,
        "timestamp": timestamp,
        "source": source,
        "event_type": event_type,
        "related_context": resolved_data or {},
    }
    return [
        {"role": "system", "content": CAPSULE_EXTRACTION_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(event_payload, ensure_ascii=False, default=str),
        },
    ]


class AIPermission(str, Enum):
    """AI 自主權限分級（三元分級）

    - autonomous: AI 可自主執行，無需用戶確認
    - requires_user_confirmation: 需用戶確認後才執行
    - forbidden: 禁止 AI 自動執行，必須人工介入
    """

    AUTONOMOUS = "autonomous"
    REQUIRES_USER_CONFIRMATION = "requires_user_confirmation"
    FORBIDDEN = "forbidden"

    def is_autonomous(self) -> bool:
        """是否可自主執行"""
        return self == self.AUTONOMOUS

    def requires_confirmation(self) -> bool:
        """是否需要用戶確認"""
        return self == self.REQUIRES_USER_CONFIRMATION

    def is_forbidden(self) -> bool:
        """是否被禁止"""
        return self == self.FORBIDDEN

    def can_execute(self, user_confirmed: bool = False) -> bool:
        """判斷是否可以執行

        Args:
            user_confirmed: 用戶是否已確認（僅適用於 requires_user_confirmation）

        Returns:
            True 如果權限允許執行
        """
        if self == self.AUTONOMOUS:
            return True
        elif self == self.REQUIRES_USER_CONFIRMATION:
            return user_confirmed
        else:  # FORBIDDEN
            return False


# 有效的權限值集合，用於驗證
_VALID_PERMISSIONS = {p.value for p in AIPermission}


@dataclass
class PromptModule:
    """提示詞模組定義

    每個模組定義處理特定事件類型的思考方向。
    模組只定義「如何思考」，不定義「必須得出什麼結論」。
    """

    name: str
    service: str
    event_type: str
    context: str
    required_data: list
    thinking_direction: str
    ai_permission: AIPermission
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """序列化為字典（用於 JSON 輸出）"""
        return {
            "name": self.name,
            "service": self.service,
            "event_type": self.event_type,
            "context": self.context,
            "required_data": self.required_data,
            "thinking_direction": self.thinking_direction,
            "ai_permission": self.ai_permission.value,
            **self.metadata,
        }

    def __repr__(self) -> str:
        return (
            f"PromptModule(name={self.name!r}, event_type={self.event_type!r}, "
            f"permission={self.ai_permission.value!r})"
        )


def _parse_permission(raw: str) -> AIPermission:
    """解析權限值，驗證合法性

    Args:
        raw: 原始權限字串

    Returns:
        AIPermission 枚舉值

    Raises:
        ValueError: 如果權值不在合法集合中
    """
    if raw not in _VALID_PERMISSIONS:
        raise ValueError(
            f"無效的 AI 權限值: {raw!r}。"
            f"允許值: {', '.join(sorted(_VALID_PERMISSIONS))}"
        )
    return AIPermission(raw)


def _load_module_from_json(file_path: Path) -> PromptModule:
    """從 JSON 檔案載入單一提示詞模組

    Args:
        file_path: JSON 檔案路徑

    Returns:
        PromptModule 實例

    Raises:
        ValueError: 如果 JSON 格式無效或缺少必要欄位
        FileNotFoundError: 如果檔案不存在
    """
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # 驗證必要欄位
    required_fields = [
        "name",
        "service",
        "event_type",
        "context",
        "required_data",
        "thinking_direction",
        "ai_permission",
    ]
    for field_name in required_fields:
        if field_name not in data:
            raise ValueError(f"提示詞模組缺少必要欄位: {field_name!r}")

    # 驗證 required_data 是列表
    if not isinstance(data["required_data"], list):
        raise ValueError(f"'required_data' 必須是列表，不是 {type(data['required_data']).__name__}")

    # 解析並驗證權限
    permission = _parse_permission(data["ai_permission"])

    # 提取額外的 metadata 欄位
    metadata_keys = {
        "name", "service", "event_type", "context",
        "required_data", "thinking_direction", "ai_permission",
    }
    extra = {k: v for k, v in data.items() if k not in metadata_keys}

    return PromptModule(
        name=data["name"],
        service=data["service"],
        event_type=data["event_type"],
        context=data["context"],
        required_data=data["required_data"],
        thinking_direction=data["thinking_direction"],
        ai_permission=permission,
        metadata=extra,
    )


class PromptModuleLoader:
    """提示詞模組載入器

    負責：
    1. 掃描 prompts/ 目錄，自動加載所有 .json 模組
    2. 支援熱更新（可重新掃描目錄）
    3. 提供事件類型 → 模組的匹配查詢
    4. 維護模組載入狀態

    使用方式：
        loader = PromptModuleLoader()
        # 自動掃描 prompts/ 目錄並載入
        modules = loader.load_all()

        # 根據事件類型取得對應模組
        module = loader.get_by_event_type("emergency")

        # 檢查模組是否存在
        if loader.has_module("emergency"):
            ...

        # 熱更新：重新掃描目錄
        loader.reload()
    """

    def __init__(self, prompts_dir: str | Path | None = None):
        """初始化模組載入器

        Args:
            prompts_dir: 提示詞模組目錄路徑。預設為 src/pis/core/prompts/
        """
        if prompts_dir is None:
            prompts_dir = Path(__file__).parent / "prompts"
        self.prompts_dir = Path(prompts_dir)
        self._modules: dict[str, PromptModule] = {}  # name -> module
        self._by_event_type: dict[str, PromptModule] = {}  # event_type -> module
        self._loaded = False
        self._corrections: list = []

    def load_all(self) -> list[PromptModule]:
        """掃描 prompts/ 目錄並載入所有 JSON 模組

        Returns:
            成功載入的 PromptModule 列表

        Side effect:
            - 清空並重建內部模組索引
            - 更新 _loaded 旗標
        """
        self._modules.clear()
        self._by_event_type.clear()

        if not self.prompts_dir.is_dir():
            logger.warning(f"[PromptModuleLoader] 提示詞目錄不存在: {self.prompts_dir}")
            self._loaded = False
            return []

        json_files = sorted(self.prompts_dir.glob("*.json"))
        loaded = []

        for json_file in json_files:
            try:
                module = _load_module_from_json(json_file)
                self._modules[module.name] = module
                self._by_event_type[module.event_type] = module
                loaded.append(module)
                logger.info(
                    f"[PromptModuleLoader] 載入模組: {module.name} "
                    f"(event_type={module.event_type}, permission={module.ai_permission.value})"
                )
            except (ValueError, json.JSONDecodeError, OSError) as e:
                logger.error(
                    f"[PromptModuleLoader] 載入模組失敗 {json_file.name}: {e}"
                )

        self._loaded = True
        logger.info(
            f"[PromptModuleLoader] 載入完成: {len(loaded)} 個模組 "
            f"({len(self._by_event_type)} 個事件類型)"
        )
        return loaded

    def reload(self) -> list[PromptModule]:
        """熱更新：重新掃描並載入所有模組

        等同於重新執行 load_all()。
        適合在模組 JSON 檔案發生變更後手動觸發。

        Returns:
            重新載入的 PromptModule 列表
        """
        logger.info("[PromptModuleLoader] 執行熱更新")
        return self.load_all()

    def get_module(self, name: str) -> Optional[PromptModule]:
        """依模組名稱取得模組

        Args:
            name: 模組名稱

        Returns:
            PromptModule 實例，若不存在則返回 None
        """
        return self._modules.get(name)

    def get_by_event_type(self, event_type: str) -> Optional[PromptModule]:
        """依事件類型取得對應模組

        事件分類器輸出的 event_type 會自動對應到模組。

        Args:
            event_type: 事件類型（如 "emergency", "purchase", "conversation"）

        Returns:
            PromptModule 實例，若無對應模組則返回 None
        """
        return self._by_event_type.get(event_type)

    def has_module(self, name: str) -> bool:
        """檢查模組是否存在

        Args:
            name: 模組名稱

        Returns:
            True 如果模組存在
        """
        return name in self._modules

    def has_event_type(self, event_type: str) -> bool:
        """檢查事件類型是否有對應模組

        Args:
            event_type: 事件類型

        Returns:
            True 如果有對應模組
        """
        return event_type in self._by_event_type

    def get_all_modules(self) -> list[PromptModule]:
        """取得所有已載入的模組

        Returns:
            所有 PromptModule 列表
        """
        return list(self._modules.values())

    def get_all_event_types(self) -> list[str]:
        """取得所有已註冊的事件類型

        Returns:
            事件類型列表
        """
        return list(self._by_event_type.keys())

    def register_module(self, module: PromptModule) -> None:
        """手動註冊模組（用於測試或動態添加）

        Args:
            module: 要註冊的 PromptModule 實例
        """
        self._modules[module.name] = module
        self._by_event_type[module.event_type] = module
        self._loaded = True
        logger.info(
            f"[PromptModuleLoader] 手動註冊: {module.name} "
            f"(event_type={module.event_type})"
        )

    def is_loaded(self) -> bool:
        """檢查是否已載入模組

        Returns:
            True 如果已執行過 load_all()
        """
        return self._loaded

    def summary(self) -> dict:
        """取得載入狀態摘要

        Returns:
            包含載入狀態、模組數、事件類型數的字典
        """
        return {
            "loaded": self._loaded,
            "total_modules": len(self._modules),
            "event_types": sorted(self._by_event_type.keys()),
            "modules": [m.name for m in self._modules.values()],
        }

    # =====================================================================
    # record_correction() — 用戶反饋迴圈
    # =====================================================================

    def record_correction(self, module_name: str, user_feedback: str, corrected_tags: list) -> None:
        """記錄用戶糾正並更新標籤宇宙

        每次用戶對模組輸出提出糾正時，記錄該次校正的完整資訊。
        此方法僅儲存記錄，不即時修改 PromptModule 或 JSON 檔案。

        Args:
            module_name: 被糾正的提示詞模組名稱
            user_feedback: 用戶的糾正內容（如「這不是我的行程，我討厭這家餐廳」）
            corrected_tags: 用戶糾正後的標籤列表（如 ["討厭餐廳", "不喜歡"]）
        """
        record = {
            "module_name": module_name,
            "feedback": user_feedback,
            "tags": corrected_tags,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self._corrections.append(record)
        logger.info(
            f"[PromptModuleLoader] 記錄校正: module={module_name}, "
            f"tags={corrected_tags}"
        )

    def get_correction_history(self, module_name: str) -> list:
        """回查特定模組的校正記錄

        Args:
            module_name: 模組名稱

        Returns:
            該模組的所有校正記錄列表（按時間順序）
        """
        return [r for r in self._corrections if r["module_name"] == module_name]
