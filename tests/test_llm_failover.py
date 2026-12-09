"""主要／備用 LLAMACPP 自動切換測試。"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from pis.core.llm import LLMConnectionError, LLMResponseError
from pis.core.pipeline import LLMConnector


PRIMARY = "http://127.0.0.1:18434/v1"
BACKUP = "http://192.168.0.135:8686/v1"
BACKUP_MODEL = r"C:\AI-Models\GLM-4.7-Flash.gguf"


def fake_adapter(url, model, available_model, chat_result=None, chat_error=None):
    adapter = MagicMock()
    adapter.base_url = url
    adapter.model = model
    adapter.api_key = ""
    adapter.available_model = MagicMock(return_value=available_model)
    if chat_error:
        adapter.chat = AsyncMock(side_effect=chat_error)
    else:
        adapter.chat = AsyncMock(return_value=chat_result or {"content": "純模型回覆"})
    return adapter


def test_default_backup_is_direct_llamacpp_without_key():
    connector = LLMConnector()
    assert connector.fallback_base_urls == [BACKUP]
    assert connector.adapter.base_url == PRIMARY
    assert connector.fallback_adapters[0].api_key == "4jti7vJUKanhl3I9kwkWFk33esclYdVX"
    assert "8642" not in connector.fallback_adapters[0].base_url


def test_primary_success_does_not_call_backup():
    primary = fake_adapter(PRIMARY, "primary", "primary")
    backup = fake_adapter(BACKUP, "placeholder", BACKUP_MODEL)
    connector = LLMConnector(primary, [backup])
    result = connector.send([{"role": "user", "content": "你好"}])
    assert result["content"] == "純模型回覆"
    primary.chat.assert_awaited_once()
    backup.chat.assert_not_awaited()
    backup.available_model.assert_not_called()
    assert connector.adapter is primary
    assert connector.using_fallback is False


def test_primary_failure_switches_to_backup_and_discovers_model():
    primary = fake_adapter(
        PRIMARY, "primary", None, chat_error=LLMConnectionError("primary offline")
    )
    backup = fake_adapter(BACKUP, "wrong-placeholder", BACKUP_MODEL)
    connector = LLMConnector(primary, [backup])
    messages = [
        {"role": "system", "content": "PIS 系統提示"},
        {"role": "user", "content": "請回答"},
    ]
    result = connector.send(messages)
    assert result["content"] == "純模型回覆"
    assert backup.model == BACKUP_MODEL
    backup.chat.assert_awaited_once_with(messages)
    assert connector.adapter is backup
    assert connector.using_fallback is True

    # 成功切換後先用目前可用的備用端點，不讓每次對話都等待主要端點失敗。
    connector.send([{"role": "user", "content": "下一句"}])
    assert primary.chat.await_count == 1
    assert backup.chat.await_count == 2


def test_response_failure_can_use_backup():
    primary = fake_adapter(
        PRIMARY, "primary", "primary", chat_error=LLMResponseError("empty")
    )
    backup = fake_adapter(BACKUP, "placeholder", BACKUP_MODEL)
    connector = LLMConnector(primary, [backup])
    assert connector.send([{"role": "user", "content": "你好"}])["content"] == "純模型回覆"


def test_both_fail_raises_real_error():
    primary = fake_adapter(
        PRIMARY, "primary", None, chat_error=LLMConnectionError("primary offline")
    )
    backup = fake_adapter(
        BACKUP, "placeholder", None, chat_error=LLMConnectionError("backup offline")
    )
    connector = LLMConnector(primary, [backup])
    with pytest.raises(LLMConnectionError, match="backup offline"):
        connector.send([{"role": "user", "content": "你好"}])


def test_availability_selects_backup_and_actual_model():
    primary = fake_adapter(PRIMARY, "primary", None)
    backup = fake_adapter(BACKUP, "placeholder", BACKUP_MODEL)
    connector = LLMConnector(primary, [backup])
    assert connector.is_available() is True
    assert connector.adapter is backup
    assert connector.adapter.model == BACKUP_MODEL


def test_explicit_adapter_does_not_add_network_fallback_in_unit_tests():
    primary = fake_adapter(PRIMARY, "primary", "primary")
    connector = LLMConnector(primary)
    assert connector.fallback_base_urls == []
