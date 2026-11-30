"""P0-2: Refusal 策略单元测试 —— no_match 结构化拒绝原因

验收标准：
1. BOQ 为空 → code=BOQ_EMPTY
2. EO 无文本 → code=EO_NO_TEXT
3. 关键词无交集 → code=NO_KEYWORD
4. 正常有交集 → code=UNKNOWN（兜底）
5. _log_refusal 正确追加到 stats['refusals']
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class TestDiagnoseNoMatch:
    """_diagnose_no_match 返回正确的拒绝原因码"""

    def _make_eo(self, block_name="FAN-01", layer_name="E-Lighting", tag="Fan"):
        eo = SimpleNamespace(
            id=42,
            block_name=block_name,
            layer_name=layer_name,
            tag=tag,
        )
        return eo

    @patch("app.binding.matcher.enriched_eo_text", return_value="")
    def test_boq_empty(self, _mock_eo_text):
        from app.binding.matcher import _diagnose_no_match

        eo = self._make_eo()
        result = _diagnose_no_match(project_id=1, eo=eo, boq_items=[])
        assert result["code"] == "BOQ_EMPTY"
        assert "无 BOQ" in result["reason"]

    @patch("app.binding.matcher.enriched_eo_text", return_value="")
    def test_eo_no_text(self, _mock_eo_text):
        from app.binding.matcher import _diagnose_no_match

        eo = self._make_eo(block_name="", layer_name="", tag="")
        fake_boq = [SimpleNamespace(id=1, code="BOQ-001", description="风扇")]
        result = _diagnose_no_match(project_id=1, eo=eo, boq_items=fake_boq)
        # EO 无文本时即使 boq 非空也返回 EO_NO_TEXT（先于关键词检查）
        assert result["code"] == "EO_NO_TEXT"
        assert "block_name=" in result["detail"]

    @patch("app.binding.matcher.boq_searchable", return_value="完全无关文本XYZ")
    @patch("app.binding.matcher.enriched_eo_text", return_value="FAN 通风设备")
    def test_no_keyword(self, _mock_eo_text, _mock_boq_search):
        from app.binding.matcher import _diagnose_no_match

        eo = self._make_eo()
        fake_boq = [SimpleNamespace(id=1, code="BOQ-001", description="无关")]
        result = _diagnose_no_match(project_id=1, eo=eo, boq_items=fake_boq)
        assert result["code"] == "NO_KEYWORD"
        assert "关键词" in result["reason"]

    @patch("app.binding.matcher.boq_searchable", return_value="FAN 通风 风扇")
    @patch("app.binding.matcher.enriched_eo_text", return_value="FAN 通风设备")
    def test_has_keyword(self, _mock_eo_text, _mock_boq_search):
        from app.binding.matcher import _diagnose_no_match

        eo = self._make_eo()
        fake_boq = [SimpleNamespace(id=1, code="BOQ-001", description="FAN 风扇")]
        result = _diagnose_no_match(project_id=1, eo=eo, boq_items=fake_boq)
        # 有交集 → UNKNOWN（兜底，不是真正的 no_match）
        assert result["code"] == "UNKNOWN"

    @patch("app.binding.matcher.boq_searchable", return_value="完全无关文本XYZ")
    @patch("app.binding.matcher.enriched_eo_text", return_value="FAN 通风设备")
    def test_no_keyword_multiple_boq(self, _mock_eo_text, _mock_boq_search):
        """多条 BOQ 均无交集"""
        from app.binding.matcher import _diagnose_no_match

        eo = self._make_eo()
        fake_boq = [
            SimpleNamespace(id=1, code="BOQ-001", description="无关A"),
            SimpleNamespace(id=2, code="BOQ-002", description="无关B"),
        ]
        result = _diagnose_no_match(project_id=1, eo=eo, boq_items=fake_boq)
        assert result["code"] == "NO_KEYWORD"
        assert "2 条 BOQ" in result["detail"]


class TestLogRefusal:
    """_log_refusal 正确追加记录到 stats['refusals']"""

    def test_appends_to_stats(self):
        from app.binding.matcher import _log_refusal

        eo = SimpleNamespace(id=42, tag="Fan", block_name="FAN-01", layer_name="E-Light")
        stats: dict = {}
        diagnosis = {"code": "BOQ_EMPTY", "reason": "无 BOQ", "detail": "空"}
        _log_refusal(stats, eo, diagnosis)

        assert "refusals" in stats
        assert len(stats["refusals"]) == 1
        r = stats["refusals"][0]
        assert r["eo_id"] == 42
        assert r["code"] == "BOQ_EMPTY"
        assert r["eo_tag"] == "Fan"

    def test_multiple_appends(self):
        from app.binding.matcher import _log_refusal

        stats: dict = {}
        for i in range(3):
            eo = SimpleNamespace(id=i, tag=f"EO-{i}", block_name=f"B-{i}", layer_name=f"L-{i}")
            _log_refusal(stats, eo, {"code": "UNKNOWN", "reason": "test", "detail": ""})
        assert len(stats["refusals"]) == 3
        assert stats["refusals"][2]["eo_id"] == 2


# ============================================================
# P1-2: 评测闭环增强（by_discipline + spec_match + accuracy）
# ============================================================


class TestEvaluationEnhanced:
    """get_evaluation_report 返回增强字段"""

    @pytest.mark.asyncio
    async def test_evaluation_returns_new_fields(self):
        from webapi.services.binding import get_evaluation_report

        empty = MagicMock()
        empty.scalar.return_value = 0
        empty.__iter__ = lambda self: iter([])
        db = MagicMock()
        # 模拟空数据库：5 次 execute 调用（stats/by_discipline/spec_match/eo_count 都返回空）
        db.execute = AsyncMock(return_value=empty)
        result = await get_evaluation_report(db=db, project_id=1)
        assert "total_eo" in result
        assert "by_discipline" in result
        assert "spec_match_distribution" in result
        assert "accuracy" in result
        assert isinstance(result["by_discipline"], dict)
        assert isinstance(result["spec_match_distribution"], dict)


# ============================================================
# P2-1: 规格硬冲突处理（CONFLICT → 降分 + 标记）
# ============================================================


class TestSpecConflictDowngrade:
    """CONFLICT 候选自动降分至 0.1"""

    @patch("app.binding.matcher.calibrate", return_value={"final_confidence": 0.85})
    @patch("app.binding.matcher.match_spec")
    @patch("app.binding.matcher.db")
    def test_conflict_downgrades_confidence(self, mock_db, mock_match, mock_cal):
        from app.binding.matcher import SpecMatchStatus, _write_final

        # 模拟 CONFLICT
        sm = MagicMock()
        sm.status = SpecMatchStatus.CONFLICT
        sm.needs_review = True
        mock_match.return_value = sm

        # mock db
        mock_db.get_boq_items.return_value = [SimpleNamespace(id=1, description="FAN 220V", code="BOQ-001")]
        mock_db.create_binding_candidate.return_value = 1

        eo = SimpleNamespace(id=10, tag="FAN", block_name="FAN-01", layer_name="E-Light")
        stats: dict = {}
        created: list = []

        wrote = _write_final(
            project_id=1,
            eo=eo,
            final=[(1, 0.85, "规则匹配", "rule", None)],
            rejected=set(),
            stats=stats,
            created=created,
        )

        assert wrote == 1
        # 校准结果 0.85 被 CONFLICT 降至 0.1
        call_kwargs = mock_db.create_binding_candidate.call_args
        assert call_kwargs[1]["confidence"] <= 0.1 or call_kwargs.kwargs.get("confidence", 1) <= 0.1
        # reason 包含 [CONFLICT] 标记
        assert "[CONFLICT]" in call_kwargs[1].get("reason", "") or "[CONFLICT]" in call_kwargs.kwargs.get("reason", "")

    @patch("app.binding.matcher.calibrate", return_value={"final_confidence": 0.7})
    @patch("app.binding.matcher.match_spec")
    @patch("app.binding.matcher.db")
    def test_compatible_no_downgrade(self, mock_db, mock_match, mock_cal):
        from app.binding.matcher import SpecMatchStatus, _write_final

        # 模拟 COMPATIBLE（非 CONFLICT）
        sm = MagicMock()
        sm.status = SpecMatchStatus.COMPATIBLE
        sm.needs_review = False
        mock_match.return_value = sm

        mock_db.get_boq_items.return_value = [SimpleNamespace(id=1, description="FAN", code="BOQ-001")]
        mock_db.create_binding_candidate.return_value = 1

        eo = SimpleNamespace(id=10, tag="FAN", block_name="FAN-01", layer_name="E-Light")
        stats: dict = {}
        created: list = []

        wrote = _write_final(
            project_id=1,
            eo=eo,
            final=[(1, 0.7, "规则匹配", "rule", None)],
            rejected=set(),
            stats=stats,
            created=created,
        )

        assert wrote == 1
        call_kwargs = mock_db.create_binding_candidate.call_args
        # COMPATIBLE 不降分，confidence 应 ≥ 0.7
        conf = call_kwargs[1].get("confidence", call_kwargs.kwargs.get("confidence", 0))
        assert conf >= 0.6
        # reason 不含 [CONFLICT]
        reason = call_kwargs[1].get("reason", call_kwargs.kwargs.get("reason", ""))
        assert "[CONFLICT]" not in reason


# ============================================================
# P1-1: CIR 统一 Schema（QuantityRecord）
# ============================================================


class TestQuantityRecord:
    """QuantityRecord 数据结构正确性"""

    def test_to_dict(self):
        from app.boq.quantity_record import ProvenanceStep, QuantityRecord

        qr = QuantityRecord(
            object_id=42,
            value=3.14,
            unit="m",
            method="rule",
            confidence=0.85,
            provenance=[ProvenanceStep(step="规则命中", method="rule", confidence=0.9)],
            source_sheet_id=7,
            source_entity_ids=[101, 102],
        )
        d = qr.to_dict()
        assert d["object_id"] == 42
        assert d["value"] == 3.14
        assert len(d["provenance"]) == 1
        assert d["provenance"][0]["step"] == "规则命中"
        assert d["source_sheet_id"] == 7

    def test_from_binding_candidate(self):
        from app.boq.quantity_record import QuantityRecord

        candidate = {
            "engineering_object_id": 10,
            "confidence": 0.72,
            "method": "llm",
            "reason": "LLM 精排匹配",
        }
        qr = QuantityRecord.from_binding_candidate(candidate)
        assert qr.object_id == 10
        assert qr.confidence == 0.72
        assert qr.method == "llm"
        assert len(qr.provenance) == 1
        assert qr.provenance[0].step == "LLM 精排"

    def test_from_object(self):
        from types import SimpleNamespace

        from app.boq.quantity_record import QuantityRecord

        candidate = SimpleNamespace(
            engineering_object_id=5,
            confidence=0.9,
            method="rule",
            reason="历史确认",
        )
        qr = QuantityRecord.from_binding_candidate(candidate)
        assert qr.object_id == 5
        assert qr.provenance[0].method == "rule"
