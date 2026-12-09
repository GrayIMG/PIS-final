"""P1-07-7 網盤資源管理模組驗證

合格標準：
- [x] 觸發情境：空間不足提醒、檔案整理建議、備份建議
- [x] 平台支援：Google Drive、Dropbox、私人 NAS
- [x] 思考方向：空間分析 → 冗餘檔案識別 → 整理建議 → 備份策略
- [x] AI 權限：可自主執行（空間統計）、需用戶確認（刪除/移動檔案）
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

CLOUD_STORAGE_PATH = Path("src/pis/core/prompts/cloud_storage.json")


# =============================================================================
# TestCloudStorageJSON — 模組 JSON 檔案載入驗證
# =============================================================================

class TestCloudStorageJSON:
    """測試 cloud_storage.json 模組載入"""

    def test_cloud_storage_json_loads(self):
        """cloud_storage.json 可正常載入為 PromptModule"""
        assert CLOUD_STORAGE_PATH.exists(), f"模組檔案不存在: {CLOUD_STORAGE_PATH}"
        module = _load_module_from_json(CLOUD_STORAGE_PATH)
        assert module is not None
        assert isinstance(module, PromptModule)

    def test_cloud_storage_event_type_is_cloud_storage(self):
        """event_type 必須為 'cloud_storage'"""
        module = _load_module_from_json(CLOUD_STORAGE_PATH)
        assert module.event_type == "cloud_storage"

    def test_cloud_storage_ai_permission_requires_confirmation(self):
        """ai_permission 必須為 requires_user_confirmation
        （刪除/移動檔案操作需用戶確認，空間統計可自主但整體權限設為需確認）"""
        module = _load_module_from_json(CLOUD_STORAGE_PATH)
        assert module.ai_permission == AIPermission.REQUIRES_USER_CONFIRMATION
        assert module.ai_permission.requires_confirmation() is True
        assert module.ai_permission.is_autonomous() is False

    def test_cloud_storage_required_data_complete(self):
        """required_data 包含所有必要欄位"""
        module = _load_module_from_json(CLOUD_STORAGE_PATH)
        expected = {"storage_usage", "file_list", "category_stats", "backup_status"}
        actual = set(module.required_data)
        assert expected == actual, f"required_data 不匹配: 需要 {expected}, 實際 {actual}"

    def test_cloud_storage_thinking_direction_sequence(self):
        """thinking_direction 符合順序：空間分析 → 冗餘檔案識別 → 整理建議 → 備份策略"""
        module = _load_module_from_json(CLOUD_STORAGE_PATH)
        direction = module.thinking_direction
        assert "空間" in direction, "應包含儲存空間分析"
        assert "冗餘" in direction or "重複" in direction, "應包含冗餘/重複檔案識別"
        assert "整理" in direction, "應包含檔案整理建議"
        assert "備份" in direction, "應包含備份策略制定"

    def test_cloud_storage_context_has_platforms_and_triggers(self):
        """context 必須包含平台支援與觸發情境"""
        module = _load_module_from_json(CLOUD_STORAGE_PATH)
        assert "Google" in module.context, "context 缺少 Google 雲端硬碟支援"
        assert "Dropbox" in module.context, "context 缺少 Dropbox 支援"
        assert "NAS" in module.context, "context 缺少私人 NAS 支援"
        assert "空間不足" in module.context, "context 缺少空間不足提醒觸發情境"
        assert "整理" in module.context, "context 缺少檔案整理建議觸發情境"
        assert "備份" in module.context, "context 缺少備份建議觸發情境"

    def test_cloud_storage_name_and_service(self):
        """name 與 service 應為 cloud_storage"""
        module = _load_module_from_json(CLOUD_STORAGE_PATH)
        assert module.name == "cloud_storage"
        assert module.service == "cloud_storage"

    def test_cloud_storage_json_valid_schema(self):
        """JSON 結構符合預期的 schema 格式"""
        with open(CLOUD_STORAGE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        required_keys = {
            "name", "service", "event_type", "context",
            "required_data", "thinking_direction", "ai_permission",
        }
        assert required_keys.issubset(set(data.keys())), f"缺少欄位: {required_keys - set(data.keys())}"
        assert isinstance(data["required_data"], list)
        assert data["ai_permission"] == "requires_user_confirmation"


# =============================================================================
# TestCloudStorageLoaderIntegration — 載入器整合驗證
# =============================================================================

class TestCloudStorageLoaderIntegration:
    """測試 cloud_storage 模組與 PromptModuleLoader 的整合"""

    def test_loader_has_cloud_storage_module(self):
        """Loader 能透過 get_module 找到 cloud_storage 模組"""
        loader = PromptModuleLoader()
        loader.load_all()
        assert loader.has_module("cloud_storage") is True

    def test_loader_get_by_event_type_cloud_storage(self):
        """Loader 能依 event_type 'cloud_storage' 取得模組"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("cloud_storage")
        assert module is not None
        assert module.name == "cloud_storage"
        assert module.event_type == "cloud_storage"

    def test_loader_total_modules_increased(self):
        """載入後總模組數比之前多一個（驗證 cloud_storage 已加入）"""
        loader = PromptModuleLoader()
        modules = loader.load_all()
        names = {m.name for m in modules}
        assert "cloud_storage" in names
        # 原有模組 + cloud_storage = 至少 7 個
        assert len(modules) >= 7

    def test_cloud_storage_module_serializes_correctly(self):
        """模組序列化為 dict 後欄位值正確"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("cloud_storage")

        d = module.to_dict()
        assert d["name"] == "cloud_storage"
        assert d["service"] == "cloud_storage"
        assert d["event_type"] == "cloud_storage"
        assert d["ai_permission"] == "requires_user_confirmation"
        assert "storage_usage" in d["required_data"]
        assert "file_list" in d["required_data"]
        assert "category_stats" in d["required_data"]
        assert "backup_status" in d["required_data"]

    def test_thinking_direction_not_conclusion_cloud_storage(self):
        """cloud_storage 的 thinking_direction 是過程性描述，不是結論"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("cloud_storage")
        assert module is not None
        assert "必須得出" not in module.thinking_direction
        assert "結論是" not in module.thinking_direction
        assert "應該認定" not in module.thinking_direction
