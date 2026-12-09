"""首次使用、個人資料隱私與跨程序持久化測試。"""

import sys
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, "src")

from pis.core.event import EventStore
from pis.core.pipeline import EventPipeline
from pis.core.profile import ProfileStore
from pis.core.prompts import PromptModuleLoader
from pis.ui.chat import create_app


@pytest.fixture
def pipeline(tmp_path):
    llm = MagicMock()
    llm.send.return_value = {"content": "一般聊天回覆"}
    return EventPipeline(
        EventStore(str(tmp_path / "profile-test.db")),
        PromptModuleLoader(),
        llm_connector=llm,
    )


def receive_until(websocket, expected_type, limit=10):
    for _ in range(limit):
        message = websocket.receive_json()
        if message["type"] == expected_type:
            return message
    raise AssertionError(f"沒有收到 {expected_type}")


def test_naming_and_skip_are_saved_without_exposing_private_info(tmp_path):
    db_path = str(tmp_path / "profile.db")
    store = ProfileStore(db_path)
    first = store.current_message()
    assert first["step"] == "naming"
    assert first["options"] == ["跳過"]

    second = store.handle("你就叫小星。")
    assert second["step"] == "basic_info"
    assert second["profile"]["assistant_name"] == "小星"
    completed = store.handle("跳過")
    assert completed["onboarding_completed"] is True
    assert completed["options"] == []
    assert "basic_info" not in completed["profile"]
    store.close()

    reopened = ProfileStore(db_path)
    profile = reopened.get()
    assert profile.assistant_name == "小星"
    assert profile.basic_info == ""
    assert profile.onboarding_completed is True
    assert reopened.current_message()["onboarding_completed"] is True
    reopened.close()


def test_restart_resumes_at_basic_info_and_saves_free_text(tmp_path):
    db_path = str(tmp_path / "profile.db")
    store = ProfileStore(db_path)
    store.handle("小安")
    store.close()

    resumed = ProfileStore(db_path)
    current = resumed.current_message()
    assert current["step"] == "basic_info"
    assert current["profile"]["assistant_name"] == "小安"
    done = resumed.handle("叫我林先生，平日上午工作。")
    assert done["onboarding_completed"] is True
    assert resumed.get().basic_info == "叫我林先生，平日上午工作。"
    resumed.close()


def test_invalid_input_does_not_advance_or_truncate_profile(tmp_path):
    store = ProfileStore(str(tmp_path / "profile.db"))
    invalid = store.handle("x" * 21)
    assert invalid["error"] == "invalid_assistant_name"
    assert store.get().onboarding_step == "naming"
    store.handle("PIS")
    too_long = store.handle("資" * 501)
    assert too_long["error"] == "basic_info_too_long"
    assert store.get().onboarding_step == "basic_info"
    assert store.get().basic_info == ""
    store.close()


def test_websocket_onboarding_then_normal_chat_and_reopen(pipeline, tmp_path):
    db_path = str(tmp_path / "profile.db")
    profiles = ProfileStore(db_path)
    app = create_app(pipeline, profiles=profiles)
    with TestClient(app) as client:
        with client.websocket_connect("/chat") as websocket:
            receive_until(websocket, "system")
            profile = receive_until(websocket, "profile")
            assert profile["profile"]["onboarding_completed"] is False
            naming = receive_until(websocket, "onboarding")
            assert naming["step"] == "naming"
            websocket.send_json({"type": "option", "value": "跳過"})
            basic = receive_until(websocket, "onboarding")
            assert basic["step"] == "basic_info"
            websocket.send_json({"type": "message", "content": "跳過"})
            assert receive_until(websocket, "onboarding")["onboarding_completed"] is True
            websocket.send_json({"type": "message", "content": "你好"})
            response = receive_until(websocket, "response")
            assert response["content"] == "一般聊天回覆"
        health = client.get("/health").json()
        assert health["onboarding_completed"] is True
        assert "basic_info" not in health
        with client.websocket_connect("/chat") as websocket:
            receive_until(websocket, "system")
            profile = receive_until(websocket, "profile")
            assert profile["profile"]["onboarding_completed"] is True
            assert profile["profile"]["assistant_name"] == "PIS"
    profiles.close()


def test_websocket_reconnect_keeps_incomplete_step(pipeline):
    store = ProfileStore(":memory:")
    app = create_app(pipeline, profiles=store)
    with TestClient(app) as client:
        with client.websocket_connect("/chat") as websocket:
            receive_until(websocket, "onboarding")
            websocket.send_json({"type": "message", "content": "小雨"})
            assert receive_until(websocket, "onboarding")["step"] == "basic_info"
        with client.websocket_connect("/chat") as websocket:
            message = receive_until(websocket, "onboarding")
            assert message["step"] == "basic_info"
            assert message["profile"]["assistant_name"] == "小雨"
    store.close()
