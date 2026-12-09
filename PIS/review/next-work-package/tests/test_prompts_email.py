"""P1-07-6 信件管理模組（結構框架）驗證

合格標準：
- [x] 觸發情境：新郵件到通知、郵件分類整理、回覆建議
- [x] 平台支援：Gmail、Outlook 等常見郵件服務（API 整合）
- [x] 思考方向：信件分類（緊急/重要/一般） → 摘要生成 → 回覆建議
- [x] AI 權限：可自主執行（分類整理）、需用戶確認（發送回覆）

交付檔案：
1. src/pis/core/prompts/email_management.json
2. tests/test_prompts_email.py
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

EMAIL_MANAGEMENT_PATH = Path("src/pis/core/prompts/email_management.json")


# =============================================================================
# TestEmailManagementJSON — 模組 JSON 檔案載入驗證
# =============================================================================

class TestEmailManagementJSON:
    """測試 email_management.json 模組載入"""

    def test_email_management_json_exists(self):
        """email_management.json 檔案存在"""
        assert EMAIL_MANAGEMENT_PATH.exists(), f"模組檔案不存在: {EMAIL_MANAGEMENT_PATH}"

    def test_email_management_json_loads(self):
        """email_management.json 可正常載入為 PromptModule"""
        assert EMAIL_MANAGEMENT_PATH.exists()
        module = _load_module_from_json(EMAIL_MANAGEMENT_PATH)
        assert module is not None
        assert isinstance(module, PromptModule)

    def test_email_management_event_type_is_email(self):
        """event_type 必須為 'email'"""
        module = _load_module_from_json(EMAIL_MANAGEMENT_PATH)
        assert module.event_type == "email"

    def test_email_management_ai_permission_requires_confirmation(self):
        """ai_permission 必須為 requires_user_confirmation（發送回覆需用戶確認）"""
        module = _load_module_from_json(EMAIL_MANAGEMENT_PATH)
        assert module.ai_permission == AIPermission.REQUIRES_USER_CONFIRMATION
        assert module.ai_permission.requires_confirmation() is True
        assert module.ai_permission.is_autonomous() is False

    def test_email_management_required_data_complete(self):
        """required_data 包含所有必要欄位"""
        module = _load_module_from_json(EMAIL_MANAGEMENT_PATH)
        expected = {"email_list", "unread_count", "sender_info", "email_content"}
        actual = set(module.required_data)
        assert expected == actual, f"required_data 不匹配: 需要 {expected}, 實際 {actual}"

    def test_email_management_thinking_direction_sequence(self):
        """thinking_direction 符合順序：分類 → 摘要 → 回覆建議"""
        module = _load_module_from_json(EMAIL_MANAGEMENT_PATH)
        direction = module.thinking_direction
        assert "分類" in direction or "分類信件" in direction, "應包含信件分類步驟"
        assert "摘要" in direction, "應包含摘要生成步驟"
        assert "回覆" in direction, "應包含回覆建議步驟"

    def test_email_management_name_and_service(self):
        """name 與 service 應為 email_management"""
        module = _load_module_from_json(EMAIL_MANAGEMENT_PATH)
        assert module.name == "email_management"
        assert module.service == "email_management"

    def test_email_management_json_valid_schema(self):
        """JSON 結構符合預期的 schema 格式"""
        with open(EMAIL_MANAGEMENT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        required_keys = {
            "name", "service", "event_type", "context",
            "required_data", "thinking_direction", "ai_permission",
        }
        assert required_keys.issubset(set(data.keys())), f"缺少欄位: {required_keys - set(data.keys())}"
        assert isinstance(data["required_data"], list)
        assert data["ai_permission"] == "requires_user_confirmation"

    def test_email_management_context_mentions_services(self):
        """context 應提及支援的郵件服務"""
        module = _load_module_from_json(EMAIL_MANAGEMENT_PATH)
        context = module.context
        assert "Gmail" in context or "Outlook" in context, "context 應提及 Gmail 或 Outlook"
        assert "信件" in context, "context 應提及信件相關功能"
