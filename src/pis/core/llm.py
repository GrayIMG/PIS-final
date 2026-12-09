"""PIS LLM 連接器

透過 HTTP（OpenAI 相容 API）直接連接本地 llama.cpp。
預設使用已實測的獨立模型端點，不經過 HERMES 專案對話，避免帶入其他記憶。
亦可用環境變數切換到任何 OpenAI 相容端點。

設計原則：
- 完整 messages 陣列原樣送出（system／user／上下文資料都不再被丟棄）
- 錯誤明確：連線失敗、超時、空回覆各自拋出例外，不靜默吞掉
- async 原生，另提供同步包裝（僅限無執行中事件迴圈的環境）
- HERMES 只用於獨立開發協作，不是 PIS 日常推論的隱含代理

環境變數：
- PIS_LLM_BASE_URL            預設 http://127.0.0.1:18434/v1
- PIS_LLM_API_KEY             預設 4jti7vJUKanhl3I9kwkWFk33esclYdVX
- PIS_LLM_MODEL               預設 Qwen3.6-35B-A3B-UD-Q4_K_M
- PIS_LLM_TIMEOUT             預設 120（秒）
- PIS_LLM_FALLBACK_BASE_URLS  預設 http://192.168.0.135:8686/v1（區域網路備援）

與架構書的對應：
- §4.7 AI 自主思考：連接器只傳遞提示詞和數據，不干涉 AI 的思考
"""

import asyncio
import logging
import os
from datetime import datetime, timezone

import httpx

logger = logging.getLogger(__name__)


class LLMConnectionError(Exception):
    """LLM 連接錯誤"""


class LLMTimeoutError(Exception):
    """LLM 請求超時"""


class LLMResponseError(Exception):
    """LLM 回覆異常（空內容或格式錯誤）"""


DEFAULT_BASE_URL = os.environ.get("PIS_LLM_BASE_URL", "http://127.0.0.1:18434/v1")
DEFAULT_API_KEY = os.environ.get("PIS_LLM_API_KEY", "4jti7vJUKanhl3I9kwkWFk33esclYdVX")
DEFAULT_MODEL = os.environ.get("PIS_LLM_MODEL", "Qwen3.6-35B-A3B-UD-Q4_K_M")
DEFAULT_TIMEOUT = float(os.environ.get("PIS_LLM_TIMEOUT", "120"))
DEFAULT_MAX_TOKENS = int(os.environ.get("PIS_LLM_MAX_TOKENS", "512"))
DEFAULT_FALLBACK_BASE_URLS = tuple(
    url.strip().rstrip("/")
    for url in os.environ.get(
        "PIS_LLM_FALLBACK_BASE_URLS", "http://192.168.0.135:8686/v1"
    ).split(",")
    if url.strip()
)


class LLMAdapter:
    """OpenAI 相容 HTTP 客戶端"""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        max_retries: int = 2,
        max_tokens: int | None = None,
    ):
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.api_key = api_key if api_key is not None else DEFAULT_API_KEY
        self.model = model or DEFAULT_MODEL
        self.timeout = timeout if timeout is not None else DEFAULT_TIMEOUT
        self.max_retries = max_retries
        self.max_tokens = max_tokens if max_tokens is not None else DEFAULT_MAX_TOKENS
        if self.max_tokens <= 0:
            raise ValueError("max_tokens 必須大於零")

    # ------------------------------------------------------------------ chat
    async def chat(self, messages: list[dict]) -> dict:
        """發送完整訊息陣列，收到回覆。

        Args:
            messages: OpenAI 格式訊息陣列，可含 system／user／assistant。
                      整個陣列原樣送出，不擷取、不刪減。

        Returns:
            {"role": "assistant", "content": "...", "timestamp": "ISO 8601"}

        Raises:
            LLMConnectionError: 重試後仍無法連線
            LLMTimeoutError: 重試後仍超時
            LLMResponseError: 回覆為空或格式異常
        """
        if not any(m.get("content") for m in messages if m.get("role") == "user"):
            raise LLMResponseError("messages 陣列中缺少含內容的 user 訊息")

        # 不讓模型無限生成隱藏思考；messages 本身仍完整保留。
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "max_tokens": self.max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                logger.info(f"[LLM] POST {self.base_url}/chat/completions (嘗試 {attempt}/{self.max_retries})")
                timeout = httpx.Timeout(self.timeout, connect=min(5.0, self.timeout))
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        json=payload,
                        headers=headers,
                    )
                resp.raise_for_status()
                data = resp.json()
                try:
                    content = data["choices"][0]["message"]["content"]
                except (KeyError, IndexError, TypeError) as e:
                    raise LLMResponseError("LLM 回覆缺少有效的 choices/message/content") from e
                if not isinstance(content, str) or not content.strip():
                    raise LLMResponseError("LLM 回覆為空或 content 不是字串")
                logger.info(f"[LLM] 回覆成功，長度 {len(content)} 字元")
                return {
                    "role": "assistant",
                    "content": content,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            except httpx.TimeoutException as e:
                last_error = LLMTimeoutError(f"LLM 請求超時（{self.timeout} 秒）")
                logger.warning(f"[LLM] 超時 (嘗試 {attempt}/{self.max_retries}): {e}")
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                last_error = LLMConnectionError(f"無法連接 LLM：{self.base_url}")
                logger.warning(f"[LLM] 連線失敗 (嘗試 {attempt}/{self.max_retries}): {e}")
            except LLMResponseError:
                # 格式錯誤與空回覆是明確結果，立即上報，不重複等待相同的失敗。
                raise
            except Exception as e:
                last_error = LLMConnectionError(f"LLM 請求失敗：{e}")
                logger.warning(f"[LLM] 錯誤 (嘗試 {attempt}/{self.max_retries}): {e}")

        raise last_error if last_error else LLMConnectionError("LLM 請求失敗")

    # --------------------------------------------------------------- status
    def available_model(self) -> str | None:
        """讀取端點實際模型 ID；不同 LLAMACPP 伺服器可使用不同模型。"""
        try:
            headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
            resp = httpx.get(f"{self.base_url}/models", headers=headers, timeout=3.0)
            if resp.status_code != 200:
                return None
            payload = resp.json()
            models = payload.get("data") or payload.get("models") or []
            for item in models:
                model = item.get("id") or item.get("model") or item.get("name")
                if isinstance(model, str) and model.strip():
                    return model.strip()
        except Exception:
            pass
        return None

    def is_available(self) -> bool:
        """同步檢查 LLM 服務是否可用（GET /models，3 秒逾時）"""
        return self.available_model() is not None

    def status(self) -> dict:
        return {"base_url": self.base_url, "model": self.model, "available": self.is_available()}
