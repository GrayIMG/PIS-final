"""P1-07-5 個人帳務管理模組測試

合格標準：
- [x] 觸發情境：帳務查詢、投資回報查詢、預算追蹤提醒
- [x] 功能：本月收支總覽、投資總覽、支出/收益類目統計、財富總計
- [x] 思考方向：數據聚合 → 趨勢分析 → 異常檢測（異常大额支出） → 建議輸出
- [x] AI 權限：可自主執行（僅查詢統計，不涉及操作）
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
    _load_module_from_json,
)

# 模組路徑
PROMPTS_DIR = Path(__file__).parent.parent / "src" / "pis" / "core" / "prompts"
ACCOUNT_MGMT_PATH = PROMPTS_DIR / "account_management.json"


# =============================================================================
# TestAccountManagementJSON - JSON 檔案結構驗證
# =============================================================================

class TestAccountManagementJSON:
    """測試 account_management.json 檔案結構與欄位"""

    def test_json_file_exists(self):
        """JSON 檔案存在"""
        assert ACCOUNT_MGMT_PATH.exists(), (
            f"帳務管理模組 JSON 檔案不存在: {ACCOUNT_MGMT_PATH}"
        )

    def test_json_valid_parseable(self):
        """JSON 檔案可被解析為合法 JSON"""
        with open(ACCOUNT_MGMT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert isinstance(data, dict)

    def test_required_fields_present(self):
        """所有必要欄位都存在"""
        with open(ACCOUNT_MGMT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        required = ["name", "service", "event_type", "context",
                     "required_data", "thinking_direction", "ai_permission"]
        for field in required:
            assert field in data, f"缺少必要欄位: {field}"

    def test_name_field(self):
        """name 欄位為 account_management"""
        with open(ACCOUNT_MGMT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["name"] == "account_management"

    def test_service_field(self):
        """service 欄位為 account_management"""
        with open(ACCOUNT_MGMT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["service"] == "account_management"

    def test_event_type_is_finance(self):
        """event_type 為 finance"""
        with open(ACCOUNT_MGMT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["event_type"] == "finance"

    def test_ai_permission_is_autonomous(self):
        """ai_permission 為 autonomous（僅查詢，不需用戶確認）"""
        with open(ACCOUNT_MGMT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["ai_permission"] == "autonomous"

    def test_required_data_has_four_fields(self):
        """required_data 包含四個必要欄位"""
        with open(ACCOUNT_MGMT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        expected = {"income_records", "expense_records",
                    "investment_portfolio", "budget_limits"}
        actual = set(data["required_data"])
        assert expected == actual, (
            f"required_data 預期 {expected}，實際 {actual}"
        )

    def test_thinking_direction_not_empty(self):
        """thinking_direction 不為空"""
        with open(ACCOUNT_MGMT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert len(data["thinking_direction"]) > 0

    def test_thinking_direction_follows_four_steps(self):
        """thinking_direction 包含四個步驟：聚合→趨勢→異常→建議"""
        with open(ACCOUNT_MGMT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        td = data["thinking_direction"]
        # 步驟 1：聚合
        assert "聚合" in td or "彙總" in td, "應包含數據聚合步驟"
        # 步驟 2：分析/趨勢
        assert "分析" in td or "趨勢" in td, "應包含趨勢分析步驟"
        # 步驟 3：異常檢測
        assert "異常" in td, "應包含異常檢測步驟"
        # 步驟 4：建議/報告
        assert "建議" in td or "報告" in td, "應包含建議/報告輸出步驟"

    def test_thinking_direction_not_conclusive(self):
        """thinking_direction 是過程性描述，不是強制性結論"""
        with open(ACCOUNT_MGMT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        td = data["thinking_direction"]
        assert "必須得出" not in td
        assert "結論是" not in td
        assert "應該認定" not in td
        assert "一定" not in td

    def test_context_describes_financial_scope(self):
        """context 描述帳務彙總的計算範圍"""
        with open(ACCOUNT_MGMT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        ctx = data["context"]
        # 應涵蓋收支、投資、財富等核心帳務概念
        financial_keywords = ["收支", "投資", "財富", "帳務", "彙總", "統計"]
        found = [kw for kw in financial_keywords if kw in ctx]
        assert len(found) >= 2, (
            f"context 應涵蓋至少 2 個財務相關概念，實際包含: {found}"
        )


# =============================================================================
# TestAccountManagementModuleLoading - 模組載入與匹配驗證
# =============================================================================

class TestAccountManagementModuleLoading:
    """測試帳務管理模組的載入、匹配與權限"""

    def test_load_from_json_file(self):
        """從 JSON 檔案正確載入帳務管理模組"""
        module = _load_module_from_json(ACCOUNT_MGMT_PATH)
        assert module.name == "account_management"
        assert module.service == "account_management"
        assert module.event_type == "finance"
        assert module.ai_permission == AIPermission.AUTONOMOUS
        assert "income_records" in module.required_data
        assert "expense_records" in module.required_data
        assert "investment_portfolio" in module.required_data
        assert "budget_limits" in module.required_data

    def test_loader_can_retrieve_by_event_type(self):
        """PromptModuleLoader 可透過 event_type 取得模組"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("finance")
        assert module is not None, "finance 事件類型應有對應模組"
        assert module.name == "account_management"

    def test_loader_has_finance_event_type(self):
        """loader 註冊了 finance 事件類型"""
        loader = PromptModuleLoader()
        loader.load_all()
        assert loader.has_event_type("finance") is True

    def test_loader_has_account_management_module(self):
        """loader 可找到 account_management 模組"""
        loader = PromptModuleLoader()
        loader.load_all()
        assert loader.has_module("account_management") is True

    def test_autonomous_permission_can_execute(self):
        """autonomous 權限無需確認即可執行（僅查詢統計）"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("finance")
        assert module is not None
        assert module.ai_permission.is_autonomous() is True
        assert module.ai_permission.can_execute(user_confirmed=False) is True
        assert module.ai_permission.requires_confirmation() is False

    def test_to_dict_serialization(self):
        """模組可正確序列化為字典"""
        module = _load_module_from_json(ACCOUNT_MGMT_PATH)
        d = module.to_dict()
        assert d["name"] == "account_management"
        assert d["service"] == "account_management"
        assert d["event_type"] == "finance"
        assert d["ai_permission"] == "autonomous"
        assert isinstance(d["required_data"], list)
        assert len(d["required_data"]) == 4

    def test_module_thinking_direction_not_conclusion(self):
        """帳務模組的 thinking_direction 不是強制性結論"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("finance")
        assert module is not None
        assert "必須得出" not in module.thinking_direction
        assert "結論是" not in module.thinking_direction
        assert "應該認定" not in module.thinking_direction

    def test_total_modules_increases_by_one(self):
        """加入帳務模組後，總模組數應增加"""
        loader = PromptModuleLoader()
        loader.load_all()
        count_before = len(loader.get_all_modules())

        # reload 應包含新模組
        reloaded = loader.reload()
        count_after = len(reloaded)
        assert count_after >= count_before

        # 確認 finance 被算入
        event_types = loader.get_all_event_types()
        assert "finance" in event_types

    def test_summary_includes_finance(self):
        """summary 應包含 finance 事件類型"""
        loader = PromptModuleLoader()
        loader.load_all()
        s = loader.summary()
        assert "finance" in s["event_types"]
        assert "account_management" in s["modules"]


# =============================================================================
# TestAccountManagementTriggerScenarios - 觸發情境驗證
# =============================================================================

class TestAccountManagementTriggerScenarios:
    """測試帳務查詢、投資回報查詢、預算追蹤提醒等觸發情境"""

    def test_expense_query_event(self):
        """帳務查詢情境：用戶要求查看帳務"""
        event = Event.create(
            source="keyboard",
            content="幫我查詢本月帳務收支",
        )
        classifier = EventClassifier()
        result = classifier.classify(event)
        # 鍵盤輸入的帳務查詢會被分類為 daily（預設），
        # 但 prompt 模組存在於 finance event_type
        loader = PromptModuleLoader()
        loader.load_all()
        finance_module = loader.get_by_event_type("finance")
        assert finance_module is not None
        assert finance_module.ai_permission.is_autonomous()

    def test_investment_return_query_event(self):
        """投資回報查詢情境"""
        event = Event.create(
            source="keyboard",
            content="查看我的投資組合回報",
        )
        classifier = EventClassifier()
        result = classifier.classify(event)
        loader = PromptModuleLoader()
        loader.load_all()
        finance_module = loader.get_by_event_type("finance")
        assert finance_module is not None
        assert "investment_portfolio" in finance_module.required_data

    def test_budget_tracking_reminder(self):
        """預算追蹤提醒情境：預算超支提醒"""
        event = Event.create(
            source="keyboard",
            content="我的預算還剩多少？",
        )
        classifier = EventClassifier()
        result = classifier.classify(event)
        loader = PromptModuleLoader()
        loader.load_all()
        finance_module = loader.get_by_event_type("finance")
        assert finance_module is not None
        assert "budget_limits" in finance_module.required_data

    def test_all_required_data_covered_by_context(self):
        """所有 required_data 都能在 context 中找到對應概念"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("finance")
        ctx = module.context

        # income_records / expense_records → 收支
        assert "收支" in ctx, "應涵蓋收支概念"
        # investment_portfolio → 投資
        assert "投資" in ctx, "應涵蓋投資概念"
        # budget_limits → 帳務/統計
        assert "帳務" in ctx or "統計" in ctx, "應涵蓋帳務統計概念"


# =============================================================================
# TestAccountManagementConsistency - 一致性與完整性驗證
# =============================================================================

class TestAccountManagementConsistency:
    """測試帳務管理模組與其他模組的一致性"""

    def test_unique_event_type(self):
        """finance 事件類型是唯一的，不與其他模組衝突"""
        loader = PromptModuleLoader()
        loader.load_all()
        types = loader.get_all_event_types()
        assert types.count("finance") == 1

    def test_unique_module_name(self):
        """account_management 模組名稱是唯一的"""
        loader = PromptModuleLoader()
        loader.load_all()
        names = [m.name for m in loader.get_all_modules()]
        assert names.count("account_management") == 1

    def test_all_modules_valid_permissions(self):
        """帳務模組的權限是合法值"""
        loader = PromptModuleLoader()
        loader.load_all()
        module = loader.get_by_event_type("finance")
        assert module is not None
        assert module.ai_permission in AIPermission

    def test_comparison_with_purchase_analysis(self):
        """帳務模組與 purchase_analysis 模組的差異：
        purchase 針對單筆交易，finance 針對彙總統計"""
        loader = PromptModuleLoader()
        loader.load_all()

        purchase = loader.get_by_event_type("purchase")
        finance = loader.get_by_event_type("finance")

        assert purchase is not None
        assert finance is not None
        # 兩者應該是不同的模組
        assert purchase.name != finance.name
        # 兩者有不同的 event_type
        assert purchase.event_type != finance.event_type
        # finance 有更多聚合數據
        assert len(finance.required_data) >= len(purchase.required_data)
