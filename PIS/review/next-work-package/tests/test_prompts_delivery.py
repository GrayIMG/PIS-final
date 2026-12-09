"""P1-07-3 訂購外送模組測試

合格標準：
- [x] 觸發情境：用戶要求下單、飲食習慣提醒、用餐時間到
- [x] 平台支援：飲料店（15%、蜜雪冰城等）、餐廳（外帶/外送）、超市（7-11、全家等）、電商平台（蝦皮、PCHome 等）
- [x] 思考方向：用戶偏好分析 → 平台選擇 → 商品篩選 → 訂單確認 → 下單執行
- [x] AI 權限：需用戶確認（涉及消費金額）

測試要求：
- 驗證模組可從 JSON 載入
- 驗證 event_type = "delivery"
- 驗證 ai_permission = requires_user_confirmation
- 驗證 context 有平台列表
- 驗證 thinking_direction 有 5 個步驟
- 至少 5 個測試用例
- 全部測試通過
"""

import json
from pathlib import Path

import pytest

import sys

sys.path.insert(0, "src")

from pis.core.event import Event
from pis.core.classify import EventClassifier
from pis.core.prompts import (
    AIPermission,
    PromptModule,
    PromptModuleLoader,
    _load_module_from_json,
)


# =============================================================================
# JSON 檔案存在性與格式驗證
# =============================================================================

DELIVERY_JSON_PATH = Path(__file__).parent.parent / "src" / "pis" / "core" / "prompts" / "delivery_order.json"


class TestDeliveryOrderJSONFile:
    """驗證 delivery_order.json 檔案的存在性與格式"""

    def test_json_file_exists(self):
        """delivery_order.json 檔案存在"""
        assert DELIVERY_JSON_PATH.exists(), f"delivery_order.json 不存在於 {DELIVERY_JSON_PATH}"

    def test_json_is_valid(self):
        """delivery_order.json 是有效的 JSON 格式"""
        with open(DELIVERY_JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert isinstance(data, dict), "JSON 解析結果應為字典"

    def test_json_has_all_required_fields(self):
        """JSON 包含所有必要欄位"""
        with open(DELIVERY_JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        required_fields = [
            "name", "service", "event_type", "context",
            "required_data", "thinking_direction", "ai_permission",
        ]
        for field in required_fields:
            assert field in data, f"缺少必要欄位: {field}"


# =============================================================================
# TestDeliveryModuleLoading - 模組載入驗證
# =============================================================================

class TestDeliveryModuleLoading:
    """驗證 delivery_order 模組從 JSON 載入"""

    def test_load_from_json_file(self):
        """直接從 JSON 檔案載入模組"""
        module = _load_module_from_json(DELIVERY_JSON_PATH)
        assert module is not None
        assert module.name == "delivery_order"

    def test_load_all_includes_delivery(self):
        """load_all() 包含 delivery_order 模組"""
        loader = PromptModuleLoader()
        modules = loader.load_all()
        names = {m.name for m in modules}
        assert "delivery_order" in names, "load_all() 應包含 delivery_order 模組"

    def test_event_type_is_delivery(self):
        """event_type is delivery"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("delivery")
        assert module is not None, "event_type='delivery' 應有對應模組"
        assert module.event_type == "delivery", f"event_type 應為 'delivery'，實際為 '{module.event_type}'"

    def test_ai_permission_requires_confirmation(self):
        """ai_permission = requires_user_confirmation"""
        module = _load_module_from_json(DELIVERY_JSON_PATH)
        assert module.ai_permission == AIPermission.REQUIRES_USER_CONFIRMATION, \
            f"ai_permission 應為 'requires_user_confirmation'，實際為 '{module.ai_permission.value}'"

    def test_context_contains_platforms(self):
        """context 包含平台列表（飲料店、餐廳、超市、電商）"""
        module = _load_module_from_json(DELIVERY_JSON_PATH)
        context = module.context
        assert "15%" in context, "context 應包含「15%」平台"
        assert "蜜雪冰城" in context, "context 應包含「蜜雪冰城」平台"
        assert "7-11" in context, "context 應包含「7-11」平台"
        assert "全家" in context, "context 應包含「全家」平台"
        assert "蝦皮" in context, "context 應包含「蝦皮」平台"
        assert "PCHome" in context, "context 應包含「PCHome」平台"
        assert "飲料" in context, "context 應提及飲料店類別"
        assert "餐廳" in context, "context 應提及餐廳類別"
        assert "超市" in context, "context 應提及超市類別"
        assert "電商" in context, "context 應提及電商平台類別"

    def test_thinking_direction_has_5_steps(self):
        """thinking_direction 有 5 個步驟"""
        module = _load_module_from_json(DELIVERY_JSON_PATH)
        direction = module.thinking_direction

        # 數步驟：以「1.」「2.」「3.」「4.」「5.」標記
        step_markers = ["1.", "2.", "3.", "4.", "5."]
        found_steps = [marker for marker in step_markers if marker in direction]
        assert len(found_steps) == 5, \
            f"thinking_direction 應有 5 個步驟，找到 {len(found_steps)} 個: {found_steps}"

        # 驗證步驟內容
        assert "偏好" in direction, "步驟 1 應涉及用戶偏好分析"
        assert "平台" in direction, "步驟 2 應涉及平台選擇"
        assert "商品" in direction or "篩選" in direction, "步驟 3 應涉及商品篩選"
        assert "確認" in direction or "價格" in direction, "步驟 4 應涉及訂單確認"
        assert "下單" in direction, "步驟 5 應涉及執行下單"

    def test_required_data_has_5_fields(self):
        """required_data 包含 5 個必要欄位"""
        module = _load_module_from_json(DELIVERY_JSON_PATH)
        assert len(module.required_data) == 5, \
            f"required_data 應有 5 個欄位，實際有 {len(module.required_data)} 個"
        expected = ["user_preference", "restaurant_info", "order_items", "delivery_address", "payment_info"]
        for field in expected:
            assert field in module.required_data, f"required_data 應包含 '{field}'"

    def test_permission_gate_delivery_requires_confirmation(self):
        """delivery 模組的權限閘道：未確認不可執行，已確認可執行"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("delivery")
        assert module is not None

        # 未確認時不可執行
        assert module.ai_permission.can_execute(user_confirmed=False) is False, \
            "未確認時應不可執行"

        # 已確認時可執行
        assert module.ai_permission.can_execute(user_confirmed=True) is True, \
            "已確認時應可執行"

    def test_module_from_json_file_delivery(self):
        """從 JSON 檔案載入 delivery_order 模組的完整欄位驗證"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_module("delivery_order")

        assert module is not None
        assert module.name == "delivery_order"
        assert module.service == "delivery_order"
        assert module.event_type == "delivery"
        assert module.ai_permission == AIPermission.REQUIRES_USER_CONFIRMATION
        assert len(module.required_data) == 5
        assert "user_preference" in module.required_data
        assert "payment_info" in module.required_data
        assert len(module.thinking_direction) > 0

    def test_has_event_type_delivery(self):
        """has_event_type('delivery') 返回 True"""
        loader = PromptModuleLoader()
        loader.load_all()
        assert loader.has_event_type("delivery") is True, "應有 delivery 事件類型"

    def test_all_modules_have_valid_permission(self):
        """所有模組（含 delivery）的權限值都是合法的"""
        loader = PromptModuleLoader()
        loader.load_all()
        for module in loader.get_all_modules():
            assert isinstance(module.ai_permission, AIPermission), \
                f"{module.name} 的 ai_permission 應為 AIPermission 枚舉"

    def test_thinking_direction_not_conclusion(self):
        """delivery 模組的 thinking_direction 只定義過程，不是結論"""
        module = _load_module_from_json(DELIVERY_JSON_PATH)
        direction = module.thinking_direction
        assert "必須得出" not in direction
        assert "結論是" not in direction
        assert "應該認定" not in direction
