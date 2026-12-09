"""P1-07-3 提示詞模組：record_correction 反饋迴圈測試

驗證用戶糾正 → 更新標籤的反饋迴圈。

合格標準：
- [x] record_correction 正確記錄校正
- [x] get_correction_history 正確回查記錄
- [x] 每次校正包含 timestamp
- [x] 多次校正常存
"""

import sys
from datetime import timezone

import pytest

sys.path.insert(0, "src")

from pis.core.prompts import (
    AIPermission,
    PromptModule,
    PromptModuleLoader,
)


# =============================================================================
# TestRecordCorrection — 基本校正功能
# =============================================================================

class TestRecordCorrection:
    """測試 record_correction 基本功能"""

    def test_record_single_correction(self):
        """記錄單次校正"""
        loader = PromptModuleLoader()
        loader.record_correction(
            module_name="collision_response",
            user_feedback="這不是撞擊，是減速震動",
            corrected_tags=["減速", "非撞擊"],
        )

        history = loader.get_correction_history("collision_response")
        assert len(history) == 1
        record = history[0]
        assert record["module_name"] == "collision_response"
        assert record["feedback"] == "這不是撞擊，是減速震動"
        assert record["tags"] == ["減速", "非撞擊"]

    def test_get_correction_history(self):
        """回查特定模組的校正記錄"""
        loader = PromptModuleLoader()

        # 記錄多個模組的校正
        loader.record_correction(
            module_name="collision_response",
            user_feedback="校正 1",
            corrected_tags=["tag_a"],
        )
        loader.record_correction(
            module_name="fall_detection",
            user_feedback="校正 2",
            corrected_tags=["tag_b"],
        )

        collision_history = loader.get_correction_history("collision_response")
        fall_history = loader.get_correction_history("fall_detection")
        other_history = loader.get_correction_history("nonexistent")

        assert len(collision_history) == 1
        assert collision_history[0]["feedback"] == "校正 1"
        assert len(fall_history) == 1
        assert fall_history[0]["feedback"] == "校正 2"
        assert len(other_history) == 0

    def test_multiple_corrections(self):
        """多次校正正確累積"""
        loader = PromptModuleLoader()

        loader.record_correction(
            module_name="schedule",
            user_feedback="行程已變更",
            corrected_tags=["行程變更", "已更新"],
        )
        loader.record_correction(
            module_name="schedule",
            user_feedback="取消會議",
            corrected_tags=["取消", "空檔"],
        )
        loader.record_correction(
            module_name="schedule",
            user_feedback="延遲 30 分鐘",
            corrected_tags=["延遲", "調整"],
        )

        history = loader.get_correction_history("schedule")
        assert len(history) == 3

        # 按插入順序排列
        assert history[0]["feedback"] == "行程已變更"
        assert history[1]["feedback"] == "取消會議"
        assert history[2]["feedback"] == "延遲 30 分鐘"

        # 所有校正的 tags 都正確
        assert history[0]["tags"] == ["行程變更", "已更新"]
        assert history[1]["tags"] == ["取消", "空檔"]
        assert history[2]["tags"] == ["延遲", "調整"]


# =============================================================================
# TestRecordCorrectionPersistence — 校正持久性
# =============================================================================

class TestRecordCorrectionPersistence:
    """測試校正記錄的持久性與完整性"""

    def test_correction_has_timestamp(self):
        """校正記錄包含 ISO 8601 時間戳"""
        loader = PromptModuleLoader()
        loader.record_correction(
            module_name="test_module",
            user_feedback="test feedback",
            corrected_tags=["tag1", "tag2"],
        )

        history = loader.get_correction_history("test_module")
        assert len(history) == 1

        record = history[0]
        assert "timestamp" in record
        # 時間戳應為有效的 ISO 8601 字串
        timestamp = record["timestamp"]
        assert "T" in timestamp  # ISO 8601 格式
        assert timestamp.endswith("+00:00") or timestamp.endswith("Z")

    def test_correct_tags_stored(self):
        """用戶提供的修正標籤正確儲存"""
        loader = PromptModuleLoader()

        test_cases = [
            ("module_a", "feedback 1", ["標籤一", "標籤二"]),
            ("module_b", "feedback 2", ["單一標籤"]),
            ("module_c", "feedback 3", ["標籤x", "標籤y", "標籤z"]),
        ]

        for module_name, feedback, tags in test_cases:
            loader.record_correction(
                module_name=module_name,
                user_feedback=feedback,
                corrected_tags=tags,
            )

        for module_name, expected_feedback, expected_tags in test_cases:
            history = loader.get_correction_history(module_name)
            assert len(history) == 1
            assert history[0]["feedback"] == expected_feedback
            assert history[0]["tags"] == expected_tags

    def test_corrections_separate_by_module(self):
        """不同模組的校正記錄互不干擾"""
        loader = PromptModuleLoader()

        loader.record_correction(
            module_name="module_alpha",
            user_feedback="alpha feedback",
            corrected_tags=["alpha_tag"],
        )
        loader.record_correction(
            module_name="module_beta",
            user_feedback="beta feedback",
            corrected_tags=["beta_tag"],
        )

        alpha = loader.get_correction_history("module_alpha")
        beta = loader.get_correction_history("module_beta")

        assert len(alpha) == 1
        assert len(beta) == 1
        assert alpha[0]["module_name"] == "module_alpha"
        assert beta[0]["module_name"] == "module_beta"
        assert alpha[0]["feedback"] != beta[0]["feedback"]

    def test_empty_history_for_unregistered_module(self):
        """未註冊過校正的模組回傳空列表"""
        loader = PromptModuleLoader()
        history = loader.get_correction_history("any_module")
        assert history == []
