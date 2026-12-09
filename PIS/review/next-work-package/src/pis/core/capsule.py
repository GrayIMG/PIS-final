"""PIS 時空膠囊、AI 結構化解析與 SQLite 持久化。

五維欄位依架構書 §4.4：時間、地點、人物、事件、物質。
AI 只負責從事件提取資訊；解析失敗時由管道建立明確標記的降級膠囊，
原始事件仍會保留，不把固定模板冒充成 AI 記憶。
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional
from uuid import uuid4

logger = logging.getLogger(__name__)

DIMENSION_NAMES = ("time", "location", "people", "event", "material")

_DIMENSION_ALIASES = {
    "time": "time",
    "時間": "time",
    "時間類": "time",
    "location": "location",
    "地點": "location",
    "地點類": "location",
    "位置": "location",
    "people": "people",
    "人物": "people",
    "人物類": "people",
    "event": "event",
    "事件": "event",
    "事件類": "event",
    "material": "material",
    "物質": "material",
    "物質類": "material",
}


class CapsuleValidationError(ValueError):
    """AI 回覆不符合膠囊 JSON 契約。"""


@dataclass
class Dimension:
    """膠囊五維欄位之一。"""

    name: str
    score: float = 0.0
    tags: List[str] = field(default_factory=list)
    context: str = ""
    # AI 提取時必須附上原始事件的連續字串，供持久化前驗證與日後追查。
    evidence: List[str] = field(default_factory=list)


@dataclass
class Capsule:
    """單一事件的時空膠囊。

    extraction_source 為 ``ai`` 或 ``fallback``；後者表示 LLM 未配置、
    離線或輸出格式無效，內容僅是保留事實的降級記錄。
    """

    id: str
    timestamp: str
    dimensions: List[Dimension] = field(default_factory=list)
    related_events: List[str] = field(default_factory=list)
    raw_content: str = ""
    extraction_source: str = "fallback"
    extraction_error: Optional[str] = None

    def get_dimension(self, name: str) -> Optional[Dimension]:
        canonical_name = _DIMENSION_ALIASES.get(name, name)
        for dim in self.dimensions:
            if _DIMENSION_ALIASES.get(dim.name, dim.name) == canonical_name:
                return dim
        return None

    def update_dimension(self, name: str, score: float, tags: List[str], context: str):
        canonical_name = _DIMENSION_ALIASES.get(name, name)
        clamped_score = max(0.0, min(1.0, score))
        for dim in self.dimensions:
            if _DIMENSION_ALIASES.get(dim.name, dim.name) == canonical_name:
                dim.score = clamped_score
                dim.tags = tags
                dim.context = context
                logger.info(
                    "[Capsule] 更新維度 %s: score=%.2f, tags=%s",
                    canonical_name,
                    clamped_score,
                    tags,
                )
                return

        self.dimensions.append(
            Dimension(
                name=canonical_name,
                score=clamped_score,
                tags=tags,
                context=context,
            )
        )
        logger.info(
            "[Capsule] 新增維度 %s: score=%.2f, tags=%s",
            canonical_name,
            clamped_score,
            tags,
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "timestamp": self.timestamp,
            "dimensions": [
                {
                    "name": dim.name,
                    "score": dim.score,
                    "tags": dim.tags,
                    "context": dim.context,
                    "evidence": dim.evidence,
                }
                for dim in self.dimensions
            ],
            "related_events": self.related_events,
            "raw_content": self.raw_content,
            "extraction_source": self.extraction_source,
            "extraction_error": self.extraction_error,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Capsule":
        """從持久化資料還原膠囊。"""
        return cls(
            id=data["id"],
            timestamp=data["timestamp"],
            dimensions=[
                Dimension(
                    name=dim["name"],
                    score=float(dim["score"]),
                    tags=list(dim["tags"]),
                    context=dim["context"],
                    evidence=list(dim.get("evidence", [])),
                )
                for dim in data["dimensions"]
            ],
            related_events=list(data.get("related_events", [])),
            raw_content=data.get("raw_content", ""),
            extraction_source=data.get("extraction_source", "fallback"),
            extraction_error=data.get("extraction_error"),
        )


def _decode_json_object(content: str) -> dict:
    """從純 JSON 或包在說明文字／Markdown 中的 JSON 取出物件。"""
    if not isinstance(content, str) or not content.strip():
        raise CapsuleValidationError("AI 記憶提取回覆為空或不是字串")

    decoder = json.JSONDecoder()
    for index, char in enumerate(content):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(content[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and "dimensions" in value:
            return value

    raise CapsuleValidationError("AI 回覆中找不到含 dimensions 的 JSON 物件")


def parse_ai_capsule(
    content: str,
    *,
    event_id: str,
    timestamp: str,
    raw_content: str,
    event_type: str | None = None,
) -> Capsule:
    """驗證 AI JSON 並建立膠囊；任何契約錯誤都明確拋出例外。"""
    data = _decode_json_object(content)
    raw_dimensions = data["dimensions"]
    if not isinstance(raw_dimensions, list) or not raw_dimensions:
        raise CapsuleValidationError("dimensions 必須是非空陣列")
    if len(raw_dimensions) > len(DIMENSION_NAMES):
        raise CapsuleValidationError("dimensions 超過五維上限")

    dimensions: list[Dimension] = []
    seen: set[str] = set()
    for raw_dim in raw_dimensions:
        if not isinstance(raw_dim, dict):
            raise CapsuleValidationError("每個維度都必須是 JSON 物件")

        name = raw_dim.get("name")
        canonical_name = _DIMENSION_ALIASES.get(name)
        if canonical_name is None:
            raise CapsuleValidationError(f"不允許的維度名稱：{name!r}")
        if canonical_name in seen:
            raise CapsuleValidationError(f"維度重複：{canonical_name}")
        seen.add(canonical_name)

        score = raw_dim.get("score")
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise CapsuleValidationError(f"{canonical_name}.score 必須是數字")
        if not 0.0 <= score <= 1.0:
            raise CapsuleValidationError(f"{canonical_name}.score 必須介於 0 與 1")

        raw_tags = raw_dim.get("tags")
        if not isinstance(raw_tags, list) or any(not isinstance(tag, str) for tag in raw_tags):
            raise CapsuleValidationError(f"{canonical_name}.tags 必須是字串陣列")
        tags = list(dict.fromkeys(tag.strip() for tag in raw_tags if tag.strip()))

        context = raw_dim.get("context")
        if not isinstance(context, str):
            raise CapsuleValidationError(f"{canonical_name}.context 必須是字串")
        context = context.strip()

        raw_evidence = raw_dim.get("evidence")
        if not isinstance(raw_evidence, list) or any(
            not isinstance(quote, str) for quote in raw_evidence
        ):
            raise CapsuleValidationError(f"{canonical_name}.evidence 必須是字串陣列")
        evidence = list(dict.fromkeys(quote.strip() for quote in raw_evidence if quote.strip()))

        has_information = bool(context or tags or score > 0)
        if has_information and not evidence:
            raise CapsuleValidationError(f"{canonical_name} 缺少原文證據")
        for quote in evidence:
            if quote not in raw_content and not (
                canonical_name == "time" and quote in timestamp
            ):
                raise CapsuleValidationError(
                    f"{canonical_name} 證據不是事件原文或時間：{quote!r}"
                )

        if canonical_name == "time":
            # 「今天／現在」等相對描述保存為事件當下的完整時間戳，
            # 重啟後不再依賴另一個「今天」。其他相對時間（例如明天）
            # 沒有足夠依據換算，必須保留原文，不能冒充精確時間。
            try:
                event_time = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            except (AttributeError, ValueError) as error:
                raise CapsuleValidationError("事件時間不是有效的 ISO 8601 時間") from error
            if event_time.tzinfo is None:
                event_time = event_time.astimezone()
            timestamp = event_time.isoformat()
            time_source = " ".join(
                [timestamp, *(quote for quote in evidence if quote in raw_content)]
            )
            evidenced_numbers = set(re.findall(r"\d+(?:\.\d+)?", time_source))
            for number in re.findall(r"\d+(?:\.\d+)?", context):
                if number not in evidenced_numbers:
                    raise CapsuleValidationError(
                        f"time 含證據沒有的時間數字：{number}"
                    )
            relative_now_markers = ("今天", "今日", "現在", "剛才")
            timestamp_excerpt_only = bool(evidence) and all(
                quote in timestamp for quote in evidence
            )
            relative_now_only = bool(evidence) and all(
                quote in relative_now_markers for quote in evidence
            ) and any(marker in context for marker in relative_now_markers)
            if (
                not context
                or context in timestamp
                or timestamp_excerpt_only
                or relative_now_only
            ):
                context = timestamp
        else:
            # 先拒絕模型自由描述中憑空增加的數字。
            raw_numbers = set(re.findall(r"\d+(?:\.\d+)?", raw_content))
            for number in re.findall(r"\d+(?:\.\d+)?", context):
                if number not in raw_numbers:
                    raise CapsuleValidationError(
                        f"{canonical_name} 含原文沒有的數字：{number}"
                    )
            if context:
                # 保存內容只由可追溯原文組成，排除無關姓名、城市、
                # 品牌翻譯，以及把意圖改寫成已完成行為等自由發揮。
                context = "、".join(evidence)

        dimensions.append(
            Dimension(
                name=canonical_name,
                score=float(score),
                tags=tags,
                context=context,
                evidence=evidence,
            )
        )

    missing = set(DIMENSION_NAMES) - seen
    if missing:
        raise CapsuleValidationError(
            "AI 回覆缺少必要維度：" + ", ".join(sorted(missing))
        )

    by_name = {dim.name: dim for dim in dimensions}
    intent_only = (
        event_type != "purchase"
        and re.search(r"想(?:要)?|計畫|打算|準備|考慮", raw_content)
        and not re.search(r"已(?:經)?|買了|購買了|喝了|吃了|完成了", raw_content)
    )
    if intent_only:
        completed_markers = (
            "購買", "消費", "購物", "喝", "吃", "飲用", "使用", "完成",
            "purchase", "bought", "drank", "ate", "completed",
        )
        intent_markers = ("意圖", "意願", "計畫", "打算", "想要", "想喝", "想吃")
        for tag in by_name["event"].tags:
            if any(marker in tag for marker in intent_markers):
                continue
            if any(marker in tag.lower() for marker in completed_markers):
                raise CapsuleValidationError(
                    f"意圖或計畫不得標記為已完成的行為：{tag}"
                )

    if event_type == "purchase":
        for required_name in ("location", "event", "material"):
            if not by_name[required_name].context:
                raise CapsuleValidationError(
                    f"支付記憶缺少 {required_name}.context，不得以空白欄位假裝完成"
                )
        location = by_name["location"]
        if any(quote.strip() == raw_content.strip() for quote in location.evidence):
            raise CapsuleValidationError(
                "支付地點證據必須只包含商家或地點片段，不可使用整段支付原文"
            )

        raw_numbers = set(re.findall(r"\d+(?:\.\d+)?", raw_content))
        material = by_name["material"]
        if raw_numbers and not any(
            number in material.context for number in raw_numbers
        ):
            raise CapsuleValidationError("支付記憶的 material 未保留原文金額")

        # 商品證據不能只是金額或商家名稱；必須是能追溯原文、
        # 且確實出現在 material.context 的商品片段。
        money_pattern = (
            r"(?:NT\$|US\$|TWD|USD|NTD|[$¥￥€£])?\s*"
            r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*"
            r"(?:元|塊|美元|美金|日圓|日幣)?"
        )
        product_evidence = [
            quote
            for quote in material.evidence
            if not re.fullmatch(money_pattern, quote, flags=re.IGNORECASE)
            and all(quote not in location_quote for location_quote in location.evidence)
            and quote not in location.context
            and quote in material.context
        ]
        if not product_evidence:
            raise CapsuleValidationError(
                "支付記憶的 material 必須包含商品原文證據，不可只有金額或商家名稱"
            )

    return Capsule(
        id=str(uuid4()),
        timestamp=timestamp,
        dimensions=dimensions,
        related_events=[event_id],
        raw_content=raw_content,
        extraction_source="ai",
    )


class CapsuleStore:
    """以 SQLite 保存膠囊，並以 event_id 唯一限制避免同事件重複建檔。"""

    def __init__(self, db_path: str = ":memory:"):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(
            self.db_path,
            timeout=30.0,
            check_same_thread=False,
        )
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self._init_db()

    def _init_db(self) -> None:
        with self._lock:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS capsules (
                    id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    event_id TEXT UNIQUE,
                    dimensions_json TEXT NOT NULL,
                    related_events_json TEXT NOT NULL,
                    raw_content TEXT NOT NULL,
                    extraction_source TEXT NOT NULL,
                    extraction_error TEXT
                )
                """
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_capsule_timestamp ON capsules(timestamp)"
            )
            self.conn.commit()

    def add(self, capsule: Capsule) -> bool:
        """新增膠囊；同一事件已存在時回傳 False，不覆寫既有記憶。"""
        event_id = capsule.related_events[0] if len(capsule.related_events) == 1 else None
        try:
            with self._lock:
                self.conn.execute(
                    """
                    INSERT INTO capsules (
                        id, timestamp, event_id, dimensions_json, related_events_json,
                        raw_content, extraction_source, extraction_error
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        capsule.id,
                        capsule.timestamp,
                        event_id,
                        json.dumps(capsule.to_dict()["dimensions"], ensure_ascii=False),
                        json.dumps(capsule.related_events, ensure_ascii=False),
                        capsule.raw_content,
                        capsule.extraction_source,
                        capsule.extraction_error,
                    ),
                )
                self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            logger.info("[CapsuleStore] 事件已有膠囊：%s", event_id)
            return False

    def get_by_event_id(self, event_id: str) -> Optional[Capsule]:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM capsules WHERE event_id = ?", (event_id,)
            ).fetchone()
        return self._row_to_capsule(row) if row else None

    def get(self, capsule_id: str) -> Optional[Capsule]:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM capsules WHERE id = ?", (capsule_id,)
            ).fetchone()
        return self._row_to_capsule(row) if row else None

    def all(self) -> list[Capsule]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM capsules ORDER BY timestamp ASC"
            ).fetchall()
        return [self._row_to_capsule(row) for row in rows]

    def query_by_time(
        self,
        start: str | None = None,
        end: str | None = None,
        limit: int = 100,
    ) -> list[Capsule]:
        query = "SELECT * FROM capsules WHERE 1=1"
        params: list = []
        if start:
            query += " AND timestamp >= ?"
            params.append(start)
        if end:
            query += " AND timestamp <= ?"
            params.append(end)
        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self.conn.execute(query, params).fetchall()
        return [self._row_to_capsule(row) for row in rows]

    def count(self) -> int:
        with self._lock:
            return self.conn.execute("SELECT COUNT(*) FROM capsules").fetchone()[0]

    def clear(self) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM capsules")
            self.conn.commit()

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    @staticmethod
    def _row_to_capsule(row: tuple) -> Capsule:
        return Capsule.from_dict(
            {
                "id": row[0],
                "timestamp": row[1],
                "dimensions": json.loads(row[3]),
                "related_events": json.loads(row[4]),
                "raw_content": row[5],
                "extraction_source": row[6],
                "extraction_error": row[7],
            }
        )
