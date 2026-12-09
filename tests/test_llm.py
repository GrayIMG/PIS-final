"""P1-01 LLM 連接器測試（HTTP / OpenAI 相容 API 版）

合格標準：
- 能連接 OpenAI 相容 HTTP 端點，發送消息並收到回覆
- 完整 messages 陣列（含 system）原樣送出，不被擷取或丟棄
- 回覆內容非空且為純文字
- 超時／連線失敗／空回覆各自拋出明確例外，不崩潰、不靜默
"""

import pytest
from unittest.mock import patch

import sys
sys.path.insert(0, "src")

import httpx

from pis.core.llm import (
    LLMAdapter,
    LLMConnectionError,
    LLMTimeoutError,
    LLMResponseError,
)


# =============================================================================
# 測試用假 HTTP 層
# =============================================================================

class FakeResponse:
    def __init__(self, data, status_code=200):
        self._data = data
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=None)

    def json(self):
        return self._data


class FakeAsyncClient:
    """模擬 httpx.AsyncClient，記錄送出的 payload 供斷言"""

    behavior = "ok"
    last_payload = None
    last_headers = None
    last_url = None
    call_count = 0

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, json=None, headers=None):
        FakeAsyncClient.call_count += 1
        FakeAsyncClient.last_payload = json
        FakeAsyncClient.last_headers = headers
        FakeAsyncClient.last_url = url
        if FakeAsyncClient.behavior == "timeout":
            raise httpx.TimeoutException("timeout")
        if FakeAsyncClient.behavior == "connect_error":
            raise httpx.ConnectError("refused")
        if FakeAsyncClient.behavior == "empty":
            return FakeResponse({"choices": [{"message": {"content": "  "}}]})
        if FakeAsyncClient.behavior == "empty_choices":
            return FakeResponse({"choices": []})
        return FakeResponse({"choices": [{"message": {"content": "你好，我是 PIS。"}}]})


@pytest.fixture(autouse=True)
def reset_fake():
    FakeAsyncClient.behavior = "ok"
    FakeAsyncClient.last_payload = None
    FakeAsyncClient.call_count = 0


# =============================================================================
# 初始化與設定
# =============================================================================

class TestLLMAdapterInit:
    def test_default_config(self):
        adapter = LLMAdapter()
        assert adapter.base_url == "http://127.0.0.1:18434/v1"
        assert adapter.api_key == "4jti7vJUKanhl3I9kwkWFk33esclYdVX"
        assert adapter.model == "Qwen3.6-35B-A3B-UD-Q4_K_M"
        assert adapter.timeout > 0
        assert adapter.max_retries == 2

    def test_custom_config(self):
        adapter = LLMAdapter(base_url="http://127.0.0.1:9999/v1", api_key="k",
                             model="m", timeout=3.0, max_retries=3)
        assert adapter.base_url == "http://127.0.0.1:9999/v1"
        assert adapter.model == "m"
        assert adapter.timeout == 3.0
        assert adapter.max_retries == 3

    def test_status_returns_dict(self):
        adapter = LLMAdapter()
        status = adapter.status()
        assert isinstance(status, dict)
        assert "base_url" in status
        assert "available" in status


# =============================================================================
# 對話：完整訊息送達
# =============================================================================

class TestChat:
    @pytest.mark.asyncio
    async def test_empty_messages_raises_instead_of_fake_answer(self):
        adapter = LLMAdapter()
        with pytest.raises(LLMResponseError, match="缺少含內容的 user 訊息"):
            await adapter.chat([])

    @pytest.mark.asyncio
    async def test_chat_success(self):
        with patch("httpx.AsyncClient", FakeAsyncClient):
            adapter = LLMAdapter()
            result = await adapter.chat([{"role": "user", "content": "你好"}])
        assert result["role"] == "assistant"
        assert result["content"] == "你好，我是 PIS。"
        assert result["content"].strip()

    @pytest.mark.asyncio
    async def test_chat_uses_llamacpp_directly_without_hermes_context(self):
        messages = [{"role": "user", "content": "你是誰？"}]
        with patch("httpx.AsyncClient", FakeAsyncClient):
            adapter = LLMAdapter()
            await adapter.chat(messages)

        assert FakeAsyncClient.last_url == (
            "http://127.0.0.1:18434/v1/chat/completions"
        )
        assert "X-Hermes-Session-Id" not in FakeAsyncClient.last_headers
        assert FakeAsyncClient.last_headers.get("Authorization") == "Bearer 4jti7vJUKanhl3I9kwkWFk33esclYdVX"
        assert FakeAsyncClient.last_payload["messages"] == messages
        assert FakeAsyncClient.last_payload["max_tokens"] == 512
        assert FakeAsyncClient.last_payload["chat_template_kwargs"] == {
            "enable_thinking": False
        }

    @pytest.mark.asyncio
    async def test_full_messages_forwarded_unchanged(self):
        """system 提示詞與多則訊息必須完整送出，不得只取第一則 user"""
        messages = [
            {"role": "system", "content": "你是 PIS。思考方向：分析消費。上下文：{...}"},
            {"role": "user", "content": "霸王茶姬 一騎絕塵 55元"},
        ]
        with patch("httpx.AsyncClient", FakeAsyncClient):
            adapter = LLMAdapter()
            await adapter.chat(messages)
        sent = FakeAsyncClient.last_payload["messages"]
        assert sent == messages
        assert sent[0]["role"] == "system"
        assert "思考方向" in sent[0]["content"]

    @pytest.mark.asyncio
    async def test_auth_header_sent(self):
        with patch("httpx.AsyncClient", FakeAsyncClient):
            adapter = LLMAdapter(api_key="secret")
            await adapter.chat([{"role": "user", "content": "hi"}])
        assert FakeAsyncClient.last_headers["Authorization"] == "Bearer secret"


# =============================================================================
# 異常路徑：明確例外，不靜默
# =============================================================================

class TestErrors:
    @pytest.mark.asyncio
    async def test_timeout_raises(self):
        FakeAsyncClient.behavior = "timeout"
        with patch("httpx.AsyncClient", FakeAsyncClient):
            adapter = LLMAdapter()
            with pytest.raises(LLMTimeoutError):
                await adapter.chat([{"role": "user", "content": "hi"}])

    @pytest.mark.asyncio
    async def test_connection_error_raises(self):
        FakeAsyncClient.behavior = "connect_error"
        with patch("httpx.AsyncClient", FakeAsyncClient):
            adapter = LLMAdapter()
            with pytest.raises(LLMConnectionError):
                await adapter.chat([{"role": "user", "content": "hi"}])

    @pytest.mark.asyncio
    async def test_empty_response_raises_without_retry(self):
        FakeAsyncClient.behavior = "empty"
        with patch("httpx.AsyncClient", FakeAsyncClient):
            adapter = LLMAdapter()
            with pytest.raises(LLMResponseError):
                await adapter.chat([{"role": "user", "content": "hi"}])
        assert FakeAsyncClient.call_count == 1

    @pytest.mark.asyncio
    async def test_empty_choices_is_response_error_not_connection_error(self):
        FakeAsyncClient.behavior = "empty_choices"
        with patch("httpx.AsyncClient", FakeAsyncClient):
            adapter = LLMAdapter()
            with pytest.raises(LLMResponseError, match="缺少有效"):
                await adapter.chat([{"role": "user", "content": "hi"}])
        assert FakeAsyncClient.call_count == 1
