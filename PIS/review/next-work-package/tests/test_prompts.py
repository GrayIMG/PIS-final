"""P1-07-1 提示詞模組系統測試

合格標準：
- [x] 模組載入器：JSON 格式模組定義、自動掃描加載、支援熱更新
- [x] 事件類型 → 提示詞模組匹配邏輯
- [x] AI 權限分級：可自主執行 / 需用戶確認 / 禁止執行（三元分級）
- [x] 提示詞模組只定義「思考方向」，不定義「必須得出什麼結論」
- [x] 測試覆蓋：模組加載、事件匹配、權限驗證
"""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch, mock_open

import pytest

sys.path.insert(0, "src")

from pis.core.event import Event
from pis.core.classify import EventClassifier
from pis.core.prompts import (
    AIPermission,
    PromptModule,
    PromptModuleLoader,
    _parse_permission,
    _load_module_from_json,
    _VALID_PERMISSIONS,
)


# =============================================================================
# TestAIPermission - 三元分級驗證
# =============================================================================

class TestAIPermission:
    """測試 AI 自主權限分級（三元分級）"""

    def test_permission_autonomous_is_autonomous(self):
        """autonomous 自主執行"""
        perm = AIPermission.AUTONOMOUS
        assert perm.is_autonomous() is True
        assert perm.requires_confirmation() is False
        assert perm.is_forbidden() is False

    def test_permission_requires_confirmation(self):
        """requires_user_confirmation 需要確認"""
        perm = AIPermission.REQUIRES_USER_CONFIRMATION
        assert perm.is_autonomous() is False
        assert perm.requires_confirmation() is True
        assert perm.is_forbidden() is False

    def test_permission_forbidden(self):
        """forbidden 禁止執行"""
        perm = AIPermission.FORBIDDEN
        assert perm.is_autonomous() is False
        assert perm.requires_confirmation() is False
        assert perm.is_forbidden() is True

    def test_can_execute_autonomous_always_true(self):
        """autonomous 無論是否確認都可執行"""
        assert AIPermission.AUTONOMOUS.can_execute(user_confirmed=False) is True
        assert AIPermission.AUTONOMOUS.can_execute(user_confirmed=True) is True

    def test_can_execute_requires_confirmation_need_ack(self):
        """requires_user_confirmation 未確認時不可執行"""
        perm = AIPermission.REQUIRES_USER_CONFIRMATION
        assert perm.can_execute(user_confirmed=False) is False
        assert perm.can_execute(user_confirmed=True) is True

    def test_can_execute_forbidden_never(self):
        """forbidden 永遠不可執行"""
        perm = AIPermission.FORBIDDEN
        assert perm.can_execute(user_confirmed=False) is False
        assert perm.can_execute(user_confirmed=True) is False

    def test_parse_permission_valid(self):
        """驗證合法權限值"""
        assert _parse_permission("autonomous") == AIPermission.AUTONOMOUS
        assert _parse_permission("requires_user_confirmation") == AIPermission.REQUIRES_USER_CONFIRMATION
        assert _parse_permission("forbidden") == AIPermission.FORBIDDEN

    def test_parse_permission_invalid(self):
        """驗證非法權限值拋出異常"""
        with pytest.raises(ValueError, match="無效的 AI 權限值"):
            _parse_permission("optional")
        with pytest.raises(ValueError, match="無效的 AI 權限值"):
            _parse_permission("admin")
        with pytest.raises(ValueError, match="無效的 AI 權限值"):
            _parse_permission("")


# =============================================================================
# TestPromptModule - 模組資料結構
# =============================================================================

class TestPromptModule:
    """測試提示詞模組資料結構"""

    def test_create_prompt_module(self):
        """創建模組實例"""
        module = PromptModule(
            name="collision",
            service="collision_response",
            event_type="collision",
            context="檢測到撞擊感測器觸發",
            required_data=["recent_events", "location", "emergency_contacts"],
            thinking_direction="1. 判斷撞擊強度 2. 檢查用戶狀態 3. 決定是否聯繫緊急聯絡人",
            ai_permission=AIPermission.REQUIRES_USER_CONFIRMATION,
        )
        assert module.name == "collision"
        assert module.service == "collision_response"
        assert module.event_type == "collision"
        assert module.ai_permission == AIPermission.REQUIRES_USER_CONFIRMATION

    def test_module_to_dict(self):
        """模組序列化為字典"""
        module = PromptModule(
            name="collision",
            service="collision_response",
            event_type="collision",
            context="檢測到撞擊",
            required_data=["recent_events"],
            thinking_direction="1. 判斷撞擊強度",
            ai_permission=AIPermission.REQUIRES_USER_CONFIRMATION,
        )
        d = module.to_dict()
        assert d["name"] == "collision"
        assert d["event_type"] == "collision"
        assert d["ai_permission"] == "requires_user_confirmation"
        assert isinstance(d["required_data"], list)

    def test_module_thinking_direction_not_conclusion(self):
        """模組只定義思考方向，不定義結論"""
        module = PromptModule(
            name="test",
            service="test_service",
            event_type="daily",
            context="測試",
            required_data=[],
            thinking_direction="1. 分析事件內容 2. 評估影響範圍 3. 提出建議方案",
            ai_permission=AIPermission.AUTONOMOUS,
        )
        # thinking_direction 應該是過程性描述，不是結論性陳述
        assert "分析" in module.thinking_direction
        assert "評估" in module.thinking_direction
        assert "建議" in module.thinking_direction
        # 不應包含「必須得出」或「結論是」此類強制性表述
        assert "必須得出" not in module.thinking_direction
        assert "結論是" not in module.thinking_direction


# =============================================================================
# TestPromptModuleLoader - 模組載入器
# =============================================================================

class TestPromptModuleLoader:
    """測試提示詞模組載入器"""

    def test_loader_initialization(self):
        """載入器初始化"""
        loader = PromptModuleLoader()
        assert loader.prompts_dir is not None
        assert loader.is_loaded() is False
        assert len(loader.get_all_modules()) == 0

    def test_load_all_auto_scan(self):
        """自動掃描並載入 prompts/ 目錄"""
        loader = PromptModuleLoader()
        modules = loader.load_all()
        # 應載入至少 5 個模組（collision, fall_detection, purchase_analysis, etc.）
        assert len(modules) >= 5
        assert loader.is_loaded() is True

    def test_load_all_returns_loaded_modules(self):
        """load_all 返回的模組列表正確"""
        loader = PromptModuleLoader()
        modules = loader.load_all()
        names = {m.name for m in modules}
        assert "collision_response" in names
        assert "fall_detection" in names
        assert "purchase_analysis" in names

    def test_get_by_event_type_collision(self):
        """依碰撞事件類型取得 collision_response 模組"""
        loader = PromptModuleLoader()
        loader.load_all()

        collision = loader.get_by_event_type("collision")
        assert collision is not None
        assert collision.name == "collision_response"
        assert collision.event_type == "collision"

    def test_get_by_event_type_fall(self):
        """依跌倒事件類型取得 fall_detection 模組"""
        loader = PromptModuleLoader()
        loader.load_all()

        fall = loader.get_by_event_type("fall")
        assert fall is not None
        assert fall.name == "fall_detection"
        assert fall.event_type == "fall"

    def test_get_by_event_type_no_match(self):
        """不存在的事件類型返回 None"""
        loader = PromptModuleLoader()
        loader.load_all()
        result = loader.get_by_event_type("nonexistent")
        assert result is None

    def test_has_module(self):
        """檢查模組是否存在"""
        loader = PromptModuleLoader()
        loader.load_all()
        assert loader.has_module("collision_response") is True
        assert loader.has_module("nonexistent") is False

    def test_has_event_type(self):
        """檢查事件類型是否有對應模組"""
        loader = PromptModuleLoader()
        loader.load_all()
        assert loader.has_event_type("collision") is True
        assert loader.has_event_type("fall") is True
        assert loader.has_event_type("purchase") is True
        assert loader.has_event_type("conversation") is True
        assert loader.has_event_type("schedule") is True
        assert loader.has_event_type("daily") is False

    def test_get_all_event_types(self):
        """取得所有已註冊的事件類型"""
        loader = PromptModuleLoader()
        loader.load_all()
        event_types = loader.get_all_event_types()
        assert "collision" in event_types
        assert "fall" in event_types
        assert "purchase" in event_types
        assert "conversation" in event_types
        assert "schedule" in event_types

    def test_reload_hot_update(self):
        """熱更新：重新載入模組"""
        loader = PromptModuleLoader()
        loader.load_all()
        initial_count = len(loader.get_all_modules())

        # reload 應該重新掃描並載入
        reloaded = loader.reload()
        assert len(reloaded) == initial_count
        assert loader.is_loaded() is True

    def test_register_module_manual(self):
        """手動註冊模組"""
        loader = PromptModuleLoader()
        loader.load_all()
        initial_count = len(loader.get_all_modules())

        custom_module = PromptModule(
            name="custom_test",
            service="test_service",
            event_type="custom",
            context="自訂測試",
            required_data=["test_data"],
            thinking_direction="1. 分析測試數據",
            ai_permission=AIPermission.FORBIDDEN,
        )
        loader.register_module(custom_module)

        assert loader.has_module("custom_test") is True
        assert loader.has_event_type("custom") is True
        assert len(loader.get_all_modules()) == initial_count + 1

    def test_summary(self):
        """取得載入狀態摘要"""
        loader = PromptModuleLoader()
        summary = loader.summary()
        assert summary["loaded"] is False
        assert summary["total_modules"] == 0

        loader.load_all()
        summary = loader.summary()
        assert summary["loaded"] is True
        assert summary["total_modules"] >= 5
        assert isinstance(summary["event_types"], list)

    def test_module_from_json_file_collision(self):
        """從 JSON 檔案載入 collision_response 模組"""
        loader = PromptModuleLoader()
        loader.load_all()

        collision = loader.get_module("collision_response")
        assert collision is not None
        assert collision.name == "collision_response"
        assert collision.service == "collision_response"
        assert collision.event_type == "collision"
        assert collision.ai_permission == AIPermission.REQUIRES_USER_CONFIRMATION
        assert "emergency_contacts" in collision.required_data
        assert "location" in collision.required_data

    def test_module_from_json_file_fall(self):
        """從 JSON 檔案載入 fall_detection 模組"""
        loader = PromptModuleLoader()
        loader.load_all()

        fall = loader.get_module("fall_detection")
        assert fall is not None
        assert fall.name == "fall_detection"
        assert fall.service == "emergency_response"
        assert fall.event_type == "fall"
        assert fall.ai_permission == AIPermission.AUTONOMOUS
        assert "health_records" in fall.required_data

    def test_thinking_direction_not_conclusion(self):
        """提示詞模組只定義思考方向，不定義結論"""
        loader = PromptModuleLoader()
        loader.load_all()

        for module in loader.get_all_modules():
            # thinking_direction 應該是過程性描述
            assert len(module.thinking_direction) > 0, f"{module.name} 的 thinking_direction 不應為空"
            # 不應包含強制性結論語言
            assert "必須得出" not in module.thinking_direction, f"{module.name} 的 thinking_direction 不應包含「必須得出」"
            assert "結論是" not in module.thinking_direction, f"{module.name} 的 thinking_direction 不應包含「結論是」"
            assert "應該認定" not in module.thinking_direction, f"{module.name} 的 thinking_direction 不應包含「應該認定」"


# =============================================================================
# TestEventClassifierIntegration - 與分類器整合
# =============================================================================

class TestEventClassifierIntegration:
    """測試分類器輸出與提示詞模組匹配的整合"""

    def test_emergency_event_matches_emergency_prompt(self):
        """緊急事件（含撞擊/跌倒關鍵字）匹配到 emergency 提示詞模組"""
        event = Event.create(
            source="audio",
            content="撞擊！好痛！",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "emergency"

        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type(result.event_type)
        assert module is not None
        assert module.event_type == "emergency"

    def test_collision_prompt_module_exists(self):
        """collision_response 提示詞模組可被載入"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("collision")
        assert module is not None
        assert module.name == "collision_response"
        assert module.ai_permission == AIPermission.REQUIRES_USER_CONFIRMATION

    def test_fall_prompt_module_exists(self):
        """fall_detection 提示詞模組可被載入"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("fall")
        assert module is not None
        assert module.name == "fall_detection"
        assert module.ai_permission == AIPermission.AUTONOMOUS

    def test_match_purchase_event_to_prompt(self):
        """消費事件匹配到 purchase_analysis 模組"""
        event = Event.create(
            source="payment",
            content="霸王茶姬 55元",
        )
        result = EventClassifier().classify(event)
        assert result.event_type == "purchase"

        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type(result.event_type)
        assert module is not None
        assert module.name == "purchase_analysis"

    def test_no_prompt_for_unsupported_event_type(self):
        """未註冊的事件類型返回 None"""
        event = Event.create(
            source="gps",
            content="位於台北市信義區",
        )
        result = EventClassifier().classify(event)
        # daily 沒有對應模組 → None
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type(result.event_type)
        assert module is None


# =============================================================================
# TestPermissionGate - 權限閘道
# =============================================================================

class TestPermissionGate:
    """測試權限閘道：是否允許 AI 自動執行"""

    def test_autonomous_module_no_confirmation_needed(self):
        """autonomous 模組無需確認即可執行"""
        loader = PromptModuleLoader()
        loader.load_all()

        purchase = loader.get_by_event_type("purchase")
        assert purchase is not None
        assert purchase.ai_permission.is_autonomous() is True
        assert purchase.ai_permission.can_execute(user_confirmed=False) is True

    def test_requires_confirmation_module_needs_ack(self):
        """collision 模組需要用戶確認"""
        loader = PromptModuleLoader()
        loader.load_all()

        collision = loader.get_by_event_type("collision")
        assert collision is not None
        assert collision.ai_permission.requires_confirmation() is True
        assert collision.ai_permission.can_execute(user_confirmed=False) is False
        assert collision.ai_permission.can_execute(user_confirmed=True) is True

    def test_all_modules_have_valid_permission(self):
        """所有模組的權限值都是合法的"""
        loader = PromptModuleLoader()
        loader.load_all()

        for module in loader.get_all_modules():
            assert isinstance(module.ai_permission, AIPermission)
            assert module.ai_permission.value in _VALID_PERMISSIONS
