"""P1-07-8 媒體管理模組測試

合格標準：
- [x] 觸發情境：播放控制、媒體推薦、社群互動提醒
- [x] 平台支援：Spotify、PLEX、FB、IG、YouTube、Bilibili、TikTok、抖音
- [x] 思考方向：用戶偏好分析 → 內容推薦 → 互動建議
- [x] AI 權限：可自主執行（播放控制）、需用戶確認（社群發布/互動）

測試覆蓋：
- [x] 模組 JSON 檔案存在且為合法格式
- [x] 模組結構欄位完整性驗證
- [x] AI 權限分級為 requires_user_confirmation
- [x] PromptModuleLoader 可正確載入並查詢
- [x] 思考方向符合規範（過程性描述，非結論性陳述）
- [x] 必需資料欄位包含所有要求項目
- [x] 序列化為字典後欄位一致性
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, "src")

from pis.core.event import Event
from pis.core.prompts import (
    AIPermission,
    PromptModule,
    PromptModuleLoader,
    _load_module_from_json,
)


# =============================================================================
# TestMediaModuleJSON - JSON 檔案驗證
# =============================================================================

class TestMediaModuleJSON:
    """測試 media_management.json 檔案本身的合法性"""

    PROMPTS_DIR = Path("src/pis/core/prompts")
    MODULE_FILE = PROMPTS_DIR / "media_management.json"

    def test_json_file_exists(self):
        """media_management.json 檔案存在"""
        assert self.MODULE_FILE.exists(), (
            f"media_management.json 不存在於 {self.MODULE_FILE}"
        )

    def test_json_file_valid(self):
        """media_management.json 為合法 JSON"""
        with open(self.MODULE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert isinstance(data, dict)

    def test_json_required_fields_present(self):
        """JSON 包含所有必要欄位"""
        with open(self.MODULE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        required_fields = [
            "name",
            "service",
            "event_type",
            "context",
            "required_data",
            "thinking_direction",
            "ai_permission",
        ]
        for field in required_fields:
            assert field in data, f"缺少必要欄位: {field}"

    def test_json_name_is_media_management(self):
        """name 欄位為 media_management"""
        with open(self.MODULE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["name"] == "media_management"

    def test_json_event_type_is_media(self):
        """event_type 欄位為 media"""
        with open(self.MODULE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["event_type"] == "media"

    def test_json_ai_permission_is_requires_user_confirmation(self):
        """ai_permission 為 requires_user_confirmation（社群互動需確認）"""
        with open(self.MODULE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["ai_permission"] == "requires_user_confirmation"

    def test_json_required_data_contains_all(self):
        """required_data 包含所有要求項目"""
        with open(self.MODULE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        required_items = [
            "user_preferences",
            "recent_activity",
            "content_recommendations",
            "social_activity",
        ]
        for item in required_items:
            assert item in data["required_data"], (
                f"required_data 缺少: {item}"
            )

    def test_json_context_mentions_platforms(self):
        """context 提及媒體平台"""
        with open(self.MODULE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        platforms = ["Spotify", "PLEX", "FB", "IG", "YouTube", "Bilibili", "TikTok", "抖音"]
        context = data.get("context", "")
        # 至少提及部分平台（完整列出）
        mentioned = [p for p in platforms if p in context]
        assert len(mentioned) >= 4, (
            f"context 未提及足夠的媒體平台，僅: {mentioned}"
        )

    def test_json_thinking_direction_not_empty(self):
        """thinking_direction 不為空"""
        with open(self.MODULE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert len(data["thinking_direction"]) > 0

    def test_json_no_extra_unknown_fields(self):
        """JSON 不含有意外欄位（僅有標準欄位 + metadata）"""
        with open(self.MODULE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        expected_keys = {
            "name",
            "service",
            "event_type",
            "context",
            "required_data",
            "thinking_direction",
            "ai_permission",
        }
        extra = set(data.keys()) - expected_keys
        assert len(extra) == 0, f"含有意外欄位: {extra}"


# =============================================================================
# TestMediaModuleLoad - PromptModuleLoader 載入驗證
# =============================================================================

class TestMediaModuleLoad:
    """測試 media_management 模組透過 PromptModuleLoader 的載入與查詢"""

    PROMPTS_DIR = Path("src/pis/core/prompts")

    def test_loader_load_all_includes_media(self):
        """load_all 載入結果包含 media_management 模組"""
        loader = PromptModuleLoader()
        modules = loader.load_all()
        names = {m.name for m in modules}
        assert "media_management" in names

    def test_get_by_event_type_media(self):
        """依 event_type=media 取得 media_management 模組"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("media")
        assert module is not None
        assert module.name == "media_management"
        assert module.event_type == "media"

    def test_has_event_type_media(self):
        """has_event_type 對 media 返回 True"""
        loader = PromptModuleLoader()
        loader.load_all()
        assert loader.has_event_type("media") is True

    def test_has_module_media_management(self):
        """has_module 對 media_management 返回 True"""
        loader = PromptModuleLoader()
        loader.load_all()
        assert loader.has_module("media_management") is True

    def test_module_from_json_file_media(self):
        """從 JSON 直接載入 media_management 模組"""
        module = _load_module_from_json(self.PROMPTS_DIR / "media_management.json")
        assert module.name == "media_management"
        assert module.service == "media_management"
        assert module.event_type == "media"
        assert module.ai_permission == AIPermission.REQUIRES_USER_CONFIRMATION

    def test_module_required_data_media(self):
        """media_management 的 required_data 欄位正確"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_module("media_management")
        assert module is not None
        assert "user_preferences" in module.required_data
        assert "recent_activity" in module.required_data
        assert "content_recommendations" in module.required_data
        assert "social_activity" in module.required_data

    def test_module_context_not_empty(self):
        """media_management 的 context 不為空且有意義"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_module("media_management")
        assert module is not None
        assert len(module.context) > 10
        assert "Spotify" in module.context


# =============================================================================
# TestMediaPermissionGate - 權限閘道驗證
# =============================================================================

class TestMediaPermissionGate:
    """測試 media_management 模組的 AI 權限閘道行為"""

    def test_media_permission_requires_confirmation(self):
        """media 模組需要用戶確認"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("media")
        assert module is not None
        assert module.ai_permission == AIPermission.REQUIRES_USER_CONFIRMATION
        assert module.ai_permission.requires_confirmation() is True
        assert module.ai_permission.is_autonomous() is False

    def test_media_cannot_execute_without_confirmation(self):
        """media 模組在未確認時不可執行"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("media")
        assert module.ai_permission.can_execute(user_confirmed=False) is False

    def test_media_can_execute_with_confirmation(self):
        """media 模組在用戶確認後可執行"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("media")
        assert module.ai_permission.can_execute(user_confirmed=True) is True


# =============================================================================
# TestMediaThinkingDirection - 思考方向規範驗證
# =============================================================================

class TestMediaThinkingDirection:
    """測試 media_management 的 thinking_direction 符合規範"""

    def test_thinking_direction_not_conclusion(self):
        """thinking_direction 是過程性描述，非結論性陳述"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_module("media_management")
        assert module is not None
        assert "必須得出" not in module.thinking_direction
        assert "結論是" not in module.thinking_direction
        assert "應該認定" not in module.thinking_direction

    def test_thinking_direction_covers_all_steps(self):
        """thinking_direction 涵蓋所有四個步驟"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_module("media_management")
        assert module is not None
        td = module.thinking_direction
        # 應包含：分析用戶偏好、推薦內容、評估互動建議、決定執行方式
        assert "偏好" in td or "分析" in td
        assert "推薦" in td or "內容" in td
        assert "互動" in td or "建議" in td
        assert "執行" in td or "決定" in td

    def test_thinking_direction_has_numbered_steps(self):
        """thinking_direction 為編號步驟格式"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_module("media_management")
        assert module is not None
        # 至少應有 3 個編號步驟
        import re
        steps = re.findall(r"\d+\.", module.thinking_direction)
        assert len(steps) >= 3


# =============================================================================
# TestMediaSerialization - 序列化驗證
# =============================================================================

class TestMediaSerialization:
    """測試 media_management 模組序列化後的欄位一致性"""

    def test_module_to_dict_preserves_fields(self):
        """to_dict() 保留所有必要欄位"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_module("media_management")
        d = module.to_dict()
        assert d["name"] == "media_management"
        assert d["service"] == "media_management"
        assert d["event_type"] == "media"
        assert d["ai_permission"] == "requires_user_confirmation"
        assert isinstance(d["required_data"], list)

    def test_to_dict_permission_value_matches_enum(self):
        """to_dict 的 ai_permission 字串值與 AIPermission 枚舉一致"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_module("media_management")
        d = module.to_dict()
        assert d["ai_permission"] == AIPermission.REQUIRES_USER_CONFIRMATION.value

    def test_prompt_module_can_be_recreated_from_dict(self):
        """從 to_dict 重建的 PromptModule 欄位一致"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_module("media_management")
        d = module.to_dict()
        recreated = PromptModule(
            name=d["name"],
            service=d["service"],
            event_type=d["event_type"],
            context=d["context"],
            required_data=d["required_data"],
            thinking_direction=d["thinking_direction"],
            ai_permission=AIPermission(d["ai_permission"]),
        )
        assert recreated.name == module.name
        assert recreated.event_type == module.event_type
        assert recreated.ai_permission == module.ai_permission
        assert recreated.required_data == module.required_data
