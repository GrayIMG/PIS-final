"""P1-07-2 車禍處理模組（結構框架）驗證

合格標準：
- [x] 觸發情境：撞擊感測、跌倒檢測、車禍關鍵字（手機車端）
- [x] 思考方向：撞擊強度判斷 → 用戶狀態確認 → 緊急聯絡人通知
- [x] AI 權限：緊急聯絡人通知 → 需用戶確認
- [x] 電腦版僅保留模組結構（陀螺儀/感測器依賴手機車端，無法實作）
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, "src")

from pis.core.prompts import (
    AIPermission,
    PromptModule,
    PromptModuleLoader,
    _load_module_from_json,
)

COLLISION_RESPONSE_PATH = Path("src/pis/core/prompts/collision_response.json")


# =============================================================================
# TestCollisionResponseJSON — 模組 JSON 檔案載入驗證
# =============================================================================

class TestCollisionResponseJSON:
    """測試 collision_response.json 模組載入"""

    def test_collision_response_json_loads(self):
        """collision_response.json 可正常載入為 PromptModule"""
        assert COLLISION_RESPONSE_PATH.exists(), f"模組檔案不存在: {COLLISION_RESPONSE_PATH}"
        module = _load_module_from_json(COLLISION_RESPONSE_PATH)
        assert module is not None
        assert isinstance(module, PromptModule)

    def test_collision_response_event_type_is_collision(self):
        """event_type 必須為 'collision'"""
        module = _load_module_from_json(COLLISION_RESPONSE_PATH)
        assert module.event_type == "collision"

    def test_collision_response_ai_permission_requires_confirmation(self):
        """ai_permission 必須為 requires_user_confirmation（緊急聯絡人通知需用戶確認）"""
        module = _load_module_from_json(COLLISION_RESPONSE_PATH)
        assert module.ai_permission == AIPermission.REQUIRES_USER_CONFIRMATION
        assert module.ai_permission.requires_confirmation() is True
        assert module.ai_permission.is_autonomous() is False

    def test_collision_response_context_has_mobile_desktop_markers(self):
        """context 必須包含手機端功能標記與電腦版限制說明"""
        module = _load_module_from_json(COLLISION_RESPONSE_PATH)
        assert "手機端功能" in module.context, "context 缺少手機端功能標記"
        assert "電腦版僅保留模組結構" in module.context, "context 缺少電腦版限制說明"
        assert "無法實作感測器數據" in module.context, "context 缺少感測器限制說明"

    def test_collision_response_required_data_complete(self):
        """required_data 包含所有必要欄位"""
        module = _load_module_from_json(COLLISION_RESPONSE_PATH)
        expected = {"impact_strength", "user_consciousness", "emergency_contacts", "location"}
        actual = set(module.required_data)
        assert expected == actual, f"required_data 不匹配: 需要 {expected}, 實際 {actual}"

    def test_collision_response_thinking_direction_sequence(self):
        """thinking_direction 符合順序：撞擊強度 → 用戶狀態 → 緊急聯絡人 → 通知方式"""
        module = _load_module_from_json(COLLISION_RESPONSE_PATH)
        direction = module.thinking_direction
        assert "撞擊強度" in direction, "應包含撞擊強度判斷"
        assert "用戶意識狀態" in direction, "應包含用戶意識狀態確認"
        assert "緊急聯絡人" in direction, "應包含緊急聯絡人評估"
        assert "通知方式" in direction, "應包含通知方式決定"

    def test_collision_response_name_and_service(self):
        """name 與 service 應為 collision_response"""
        module = _load_module_from_json(COLLISION_RESPONSE_PATH)
        assert module.name == "collision_response"
        assert module.service == "collision_response"

    def test_collision_response_json_valid_schema(self):
        """JSON 結構符合預期的 schema 格式"""
        with open(COLLISION_RESPONSE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        required_keys = {
            "name", "service", "event_type", "context",
            "required_data", "thinking_direction", "ai_permission",
        }
        assert required_keys.issubset(set(data.keys())), f"缺少欄位: {required_keys - set(data.keys())}"
        assert isinstance(data["required_data"], list)
        assert data["ai_permission"] == "requires_user_confirmation"
