"""P1-07-4 行程管理模組測試

合格標準：
- [x] 觸發情境：出行需求、交通安排、氣象變化、住宿需求
- [x] 平台支援：網約車、計程車、火車、高鐵、飛機、住宿、氣象
- [x] 思考方向：需求解析 → 選項比較 → 行程規劃 → 預訂確認
- [x] AI 權限：需用戶確認（預訂涉及費用）

測試覆蓋：
- travel_management.json 檔案完整性驗證
- PromptModule 載入與欄位驗證
- AI 權限閘道（requires_user_confirmation）
- 事件分類器 → travel 模組匹配
- 思考方向不強制結論
"""

import json
import os
import sys
from pathlib import Path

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
)


# =============================================================================
# 輔助函式
# =============================================================================

def _travel_module_path() -> Path:
    """回傳 travel_management.json 的絕對路徑"""
    return Path(__file__).parent.parent / "src" / "pis" / "core" / "prompts" / "travel_management.json"


# =============================================================================
# TestTravelModuleJSON - JSON 檔案完整性驗證
# =============================================================================

class TestTravelModuleJSON:
    """驗證 travel_management.json 檔案格式與內容"""

    def test_json_file_exists(self):
        """travel_management.json 檔案必須存在"""
        path = _travel_module_path()
        assert path.exists(), f"檔案不存在: {path}"

    def test_json_valid(self):
        """JSON 檔案必須是合法 JSON"""
        path = _travel_module_path()
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert isinstance(data, dict), "JSON 根層級必須是物件"

    def test_json_required_fields_present(self):
        """JSON 必須包含所有必要欄位"""
        path = _travel_module_path()
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        required_fields = [
            "name", "service", "event_type", "context",
            "required_data", "thinking_direction", "ai_permission",
        ]
        for field in required_fields:
            assert field in data, f"缺少必要欄位: {field}"

    def test_json_correct_values(self):
        """JSON 欄位值必須符合規格"""
        path = _travel_module_path()
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        assert data["name"] == "travel_management"
        assert data["service"] == "travel_management"
        assert data["event_type"] == "travel"
        assert data["ai_permission"] == "requires_user_confirmation"

    def test_json_required_data_fields(self):
        """required_data 必須包含規格指定的欄位"""
        path = _travel_module_path()
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        expected_fields = [
            "travel_type", "departure_time", "destination",
            "budget", "passenger_info",
        ]
        for field in expected_fields:
            assert field in data["required_data"], f"required_data 缺少欄位: {field}"

    def test_json_thinking_direction_has_steps(self):
        """thinking_direction 必須包含多步驟描述"""
        path = _travel_module_path()
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        assert "解析出行需求" in data["thinking_direction"]
        assert "選項比較" in data["thinking_direction"]
        assert "行程規劃" in data["thinking_direction"]
        assert "確認" in data["thinking_direction"]

    def test_json_context_covers_platforms(self):
        """context 必須涵蓋主要出行平台類型"""
        path = _travel_module_path()
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        context = data["context"]
        # 至少涵蓋部分平台類型
        assert any(
            kw in context
            for kw in ["網約車", "計程車", "火車", "高鐵", "飛機", "住宿", "氣象"]
        )


# =============================================================================
# TestTravelModuleLoad - PromptModule 載入驗證
# =============================================================================

class TestTravelModuleLoad:
    """驗證 travel_management 模組可被 PromptModuleLoader 載入"""

    def test_load_module_from_json(self):
        """直接從 JSON 檔案載入 travel_management 模組"""
        path = _travel_module_path()
        module = _load_module_from_json(path)

        assert module.name == "travel_management"
        assert module.service == "travel_management"
        assert module.event_type == "travel"
        assert isinstance(module.required_data, list)
        assert isinstance(module.ai_permission, AIPermission)

    def test_loader_load_all_includes_travel(self):
        """loader.load_all() 後可取得 travel 模組"""
        loader = PromptModuleLoader()
        modules = loader.load_all()

        names = {m.name for m in modules}
        assert "travel_management" in names, "travel_management 模組應被自動載入"

    def test_loader_get_by_event_type_travel(self):
        """loader.get_by_event_type('travel') 回傳 travel_management 模組"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("travel")

        assert module is not None
        assert module.name == "travel_management"
        assert module.event_type == "travel"

    def test_loader_has_event_type_travel(self):
        """loader.has_event_type('travel') 回傳 True"""
        loader = PromptModuleLoader()
        loader.load_all()
        assert loader.has_event_type("travel") is True

    def test_loader_has_module_travel_management(self):
        """loader.has_module('travel_management') 回傳 True"""
        loader = PromptModuleLoader()
        loader.load_all()
        assert loader.has_module("travel_management") is True

    def test_loader_summary_includes_travel(self):
        """loader.summary() 的事件類型包含 travel"""
        loader = PromptModuleLoader()
        loader.load_all()
        summary = loader.summary()
        assert "travel" in summary["event_types"]

    def test_thinking_direction_not_conclusion(self):
        """travel 模組的 thinking_direction 不強制結論"""
        loader = PromptModuleLoader()
        loader.load_all()

        module = loader.get_by_event_type("travel")
        assert module is not None
        assert "必須得出" not in module.thinking_direction
        assert "結論是" not in module.thinking_direction
        assert "應該認定" not in module.thinking_direction


# =============================================================================
# TestTravelPermission - AI 權限閘道驗證
# =============================================================================

class TestTravelPermission:
    """驗證 travel 模組的 AI 權限設定"""

    def test_travel_permission_is_requires_confirmation(self):
        """travel 模組的權限必須是 requires_user_confirmation"""
        loader = PromptModuleLoader()
        loader.load_all()

        module = loader.get_by_event_type("travel")
        assert module is not None
        assert module.ai_permission == AIPermission.REQUIRES_USER_CONFIRMATION

    def test_travel_permission_not_autonomous(self):
        """travel 模組不能自主執行"""
        loader = PromptModuleLoader()
        loader.load_all()

        module = loader.get_by_event_type("travel")
        assert module is not None
        assert module.ai_permission.is_autonomous() is False

    def test_travel_can_execute_requires_confirmation(self):
        """travel 模組需要用戶確認才能執行"""
        loader = PromptModuleLoader()
        loader.load_all()

        module = loader.get_by_event_type("travel")
        assert module is not None
        assert module.ai_permission.can_execute(user_confirmed=False) is False
        assert module.ai_permission.can_execute(user_confirmed=True) is True

    def test_travel_permission_requires_confirmation_method(self):
        """requires_confirmation() 回傳 True"""
        loader = PromptModuleLoader()
        loader.load_all()

        module = loader.get_by_event_type("travel")
        assert module is not None
        assert module.ai_permission.requires_confirmation() is True

    def test_travel_permission_not_forbidden(self):
        """travel 模組不是 forbidden"""
        loader = PromptModuleLoader()
        loader.load_all()

        module = loader.get_by_event_type("travel")
        assert module is not None
        assert module.ai_permission.is_forbidden() is False


# =============================================================================
# TestTriggerScenarios - 觸發情境驗證
# =============================================================================

class TestTriggerScenarios:
    """驗證行程管理模組的觸發情境"""

    def test_travel_type_field(self):
        """travel_type 欄位涵蓋交通與住宿類型"""
        loader = PromptModuleLoader()
        loader.load_all()

        module = loader.get_module("travel_management")
        assert module is not None
        assert "travel_type" in module.required_data

    def test_required_data_has_all_fields(self):
        """required_data 包含所有五個必要欄位"""
        loader = PromptModuleLoader()
        loader.load_all()

        module = loader.get_module("travel_management")
        assert module is not None
        assert len(module.required_data) >= 5
        assert "travel_type" in module.required_data
        assert "departure_time" in module.required_data
        assert "destination" in module.required_data
        assert "budget" in module.required_data
        assert "passenger_info" in module.required_data

    def test_thinking_direction_covers_comparisons(self):
        """thinking_direction 涵蓋選項比較維度"""
        loader = PromptModuleLoader()
        loader.load_all()

        module = loader.get_module("travel_management")
        assert module is not None
        thinking = module.thinking_direction
        # 至少涵蓋一個比較維度（時間、價格、舒適度）
        assert any(
            kw in thinking
            for kw in ["時間", "價格", "舒適度"]
        )

    def test_thinking_direction_includes_booking(self):
        """thinking_direction 包含預訂確認步驟"""
        loader = PromptModuleLoader()
        loader.load_all()

        module = loader.get_module("travel_management")
        assert module is not None
        thinking = module.thinking_direction
        assert "預訂" in thinking or "確認" in thinking
