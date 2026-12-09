"""工作包 B：AI 五維記憶提取、降級與重啟持久化驗證。"""

import json
import sys
import threading
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, "src")

from pis.core.capsule import (
    CapsuleStore,
    CapsuleValidationError,
    parse_ai_capsule,
)
from pis.core.event import Event, EventStore, get_default_db_path
from pis.core.llm import LLMTimeoutError
from pis.core.pipeline import EventPipeline
from pis.core.prompts import PromptModuleLoader


EVENT_TIME = "2026-12-07T08:10:00+00:00"


def _purchase_json() -> str:
    return json.dumps(
        {
            "dimensions": [
                {
                    "name": "time",
                    "score": 1.0,
                    "tags": ["平日"],
                    "context": EVENT_TIME,
                    "evidence": [EVENT_TIME],
                },
                {
                    "name": "location",
                    "score": 0.95,
                    "tags": ["餐飲店"],
                    "context": "霸王茶姬",
                    "evidence": ["霸王茶姬"],
                },
                {
                    "name": "people",
                    "score": 0.0,
                    "tags": [],
                    "context": "",
                    "evidence": [],
                },
                {
                    "name": "event",
                    "score": 0.98,
                    "tags": ["購買"],
                    "context": "購買飲料",
                    "evidence": ["霸王茶姬一騎絕塵 55 元"],
                },
                {
                    "name": "material",
                    "score": 0.98,
                    "tags": ["飲料"],
                    "context": "一騎絕塵，金額 55 元",
                    "evidence": ["一騎絕塵", "55"],
                },
            ]
        },
        ensure_ascii=False,
    )


def _purchase_event() -> Event:
    return Event.create(
        source="payment",
        content="霸王茶姬一騎絕塵 55 元",
        timestamp=EVENT_TIME,
        event_type="purchase",
    )


def _mock_llm(extraction: str) -> MagicMock:
    llm = MagicMock()
    llm.send.return_value = {"content": "這是對話回覆，不是記憶 JSON"}
    llm.extract_capsule.return_value = extraction
    return llm


class TestAICapsuleParsing:
    def test_purchase_fields_come_from_ai_json(self):
        capsule = parse_ai_capsule(
            _purchase_json(),
            event_id="evt-purchase",
            timestamp=EVENT_TIME,
            raw_content="霸王茶姬一騎絕塵 55 元",
        )

        assert capsule.extraction_source == "ai"
        assert capsule.timestamp == EVENT_TIME
        assert capsule.related_events == ["evt-purchase"]
        assert capsule.get_dimension("location").context == "霸王茶姬"
        assert "一騎絕塵" in capsule.get_dimension("material").context
        assert "55" in capsule.get_dimension("material").context
        assert capsule.get_dimension("material").tags == ["飲料"]

    def test_markdown_wrapped_json_is_accepted(self):
        capsule = parse_ai_capsule(
            f"以下是提取結果：\n```json\n{_purchase_json()}\n```",
            event_id="evt-purchase",
            timestamp=EVENT_TIME,
            raw_content="霸王茶姬一騎絕塵 55 元",
        )
        assert capsule.get_dimension("event").tags == ["購買"]

    def test_hallucinated_city_or_brand_translation_is_discarded(self):
        payload = json.loads(_purchase_json())
        payload["dimensions"][1]["context"] = "霸王茶姬（Chagee），城市推測為台北"
        capsule = parse_ai_capsule(
            json.dumps(payload, ensure_ascii=False),
            event_id="evt-purchase",
            timestamp=EVENT_TIME,
            raw_content="霸王茶姬一騎絕塵 55 元",
        )
        location = capsule.get_dimension("location")
        assert location.context == "霸王茶姬"
        assert location.evidence == ["霸王茶姬"]
        assert "台北" not in location.context
        assert "Chagee" not in location.context

    def test_invented_quantity_is_rejected(self):
        payload = json.loads(_purchase_json())
        payload["dimensions"][4]["context"] = "一騎絕塵，數量 1，金額 55 元"
        with pytest.raises(CapsuleValidationError, match="原文沒有的數字"):
            parse_ai_capsule(
                json.dumps(payload, ensure_ascii=False),
                event_id="evt-purchase",
                timestamp=EVENT_TIME,
                raw_content="霸王茶姬一騎絕塵 55 元",
            )

    def test_purchase_full_content_is_not_merchant_evidence(self):
        payload = json.loads(_purchase_json())
        payload["dimensions"][1]["evidence"] = ["霸王茶姬一騎絕塵 55 元"]
        with pytest.raises(CapsuleValidationError, match="不可使用整段支付原文"):
            parse_ai_capsule(
                json.dumps(payload, ensure_ascii=False),
                event_id="evt-purchase",
                timestamp=EVENT_TIME,
                raw_content="霸王茶姬一騎絕塵 55 元",
                event_type="purchase",
            )

    def test_purchase_amount_without_product_evidence_is_rejected(self):
        payload = json.loads(_purchase_json())
        payload["dimensions"][4].update(
            context="55 元",
            evidence=["55 元"],
        )
        with pytest.raises(CapsuleValidationError, match="必須包含商品原文證據"):
            parse_ai_capsule(
                json.dumps(payload, ensure_ascii=False),
                event_id="evt-purchase",
                timestamp=EVENT_TIME,
                raw_content="霸王茶姬一騎絕塵 55 元",
                event_type="purchase",
            )

    def test_time_context_must_match_time_evidence(self):
        payload = json.loads(_purchase_json())
        payload["dimensions"][0]["context"] = "2025-01-01 08:10"
        with pytest.raises(CapsuleValidationError, match="證據沒有的時間數字"):
            parse_ai_capsule(
                json.dumps(payload, ensure_ascii=False),
                event_id="evt-purchase",
                timestamp=EVENT_TIME,
                raw_content="霸王茶姬一騎絕塵 55 元",
                event_type="purchase",
            )

    def test_time_evidence_can_be_excerpt_of_known_timestamp(self):
        payload = json.loads(_purchase_json())
        payload["dimensions"][0]["evidence"] = ["2026-12-07"]
        capsule = parse_ai_capsule(
            json.dumps(payload, ensure_ascii=False),
            event_id="evt-purchase",
            timestamp=EVENT_TIME,
            raw_content="霸王茶姬一騎絕塵 55 元",
            event_type="purchase",
        )
        assert capsule.get_dimension("time").context == EVENT_TIME

    def test_people_and_event_context_cannot_add_unsupported_facts(self):
        payload = json.loads(_purchase_json())
        payload["dimensions"][2].update(
            score=0.6,
            tags=["說話者"],
            context="小灰大人（說話者）",
            evidence=["霸王茶姬"],
        )
        payload["dimensions"][3]["context"] = "小灰大人已購買飲料"
        capsule = parse_ai_capsule(
            json.dumps(payload, ensure_ascii=False),
            event_id="evt-purchase",
            timestamp=EVENT_TIME,
            raw_content="霸王茶姬一騎絕塵 55 元",
            event_type="purchase",
        )
        assert capsule.get_dimension("people").context == "霸王茶姬"
        assert capsule.get_dimension("event").context == "霸王茶姬一騎絕塵 55 元"
        assert "小灰大人" not in json.dumps(capsule.to_dict(), ensure_ascii=False)

    def test_intent_cannot_be_tagged_or_saved_as_completed_purchase(self):
        raw_content = "我今天想喝奶茶"
        payload = json.loads(_purchase_json())
        payload["dimensions"][0].update(context="今天", evidence=["今天"])
        payload["dimensions"][1].update(score=0.0, tags=[], context="", evidence=[])
        payload["dimensions"][3].update(
            score=0.8,
            tags=["購買"],
            context="已購買奶茶",
            evidence=[raw_content],
        )
        payload["dimensions"][4].update(
            score=0.6,
            tags=["飲料"],
            context="奶茶",
            evidence=["奶茶"],
        )
        with pytest.raises(CapsuleValidationError, match="意圖或計畫不得標記"):
            parse_ai_capsule(
                json.dumps(payload, ensure_ascii=False),
                event_id="evt-intent",
                timestamp=EVENT_TIME,
                raw_content=raw_content,
                event_type="conversation",
            )

        payload["dimensions"][3]["tags"] = ["意願"]
        capsule = parse_ai_capsule(
            json.dumps(payload, ensure_ascii=False),
            event_id="evt-intent",
            timestamp=EVENT_TIME,
            raw_content=raw_content,
            event_type="conversation",
        )
        assert capsule.get_dimension("event").context == raw_content
        assert capsule.get_dimension("event").tags == ["意願"]
        assert capsule.get_dimension("time").context == EVENT_TIME

    def test_future_relative_time_is_not_replaced_with_event_receipt_time(self):
        raw_content = "我明天想喝奶茶"
        payload = json.loads(_purchase_json())
        payload["dimensions"][0].update(context="明天", evidence=["明天"])
        payload["dimensions"][1].update(score=0.0, tags=[], context="", evidence=[])
        payload["dimensions"][3].update(tags=["意圖"], evidence=[raw_content])
        payload["dimensions"][4].update(context="奶茶", evidence=["奶茶"])
        capsule = parse_ai_capsule(
            json.dumps(payload, ensure_ascii=False),
            event_id="evt-future-intent",
            timestamp=EVENT_TIME,
            raw_content=raw_content,
            event_type="conversation",
        )
        assert capsule.get_dimension("time").context == "明天"
        assert capsule.timestamp == EVENT_TIME

    def test_merchant_cannot_be_reused_as_product_evidence(self):
        payload = json.loads(_purchase_json())
        payload["dimensions"][4].update(
            context="霸王茶姬 55 元",
            evidence=["霸王茶姬", "55 元"],
        )
        with pytest.raises(CapsuleValidationError, match="必須包含商品原文證據"):
            parse_ai_capsule(
                json.dumps(payload, ensure_ascii=False),
                event_id="evt-purchase",
                timestamp=EVENT_TIME,
                raw_content="霸王茶姬一騎絕塵 55 元",
                event_type="purchase",
            )

    @pytest.mark.parametrize(
        "content",
        [
            "不是 JSON",
            '{"dimensions": []}',
            '{"dimensions": [{"name": "event", "score": 0.9, "tags": ["購買"], "context": "漏掉其他四維"}]}',
            '{"dimensions": [{"name": "health", "score": 0.9, "tags": [], "context": "頭痛"}]}',
            '{"dimensions": [{"name": "event", "score": 2, "tags": [], "context": "超出"}]}',
            '{"dimensions": [{"name": "event", "score": 0.8, "tags": "購買", "context": "錯誤標籤"}]}',
        ],
    )
    def test_invalid_schema_is_rejected(self, content):
        with pytest.raises(CapsuleValidationError):
            parse_ai_capsule(
                content,
                event_id="evt-bad",
                timestamp=EVENT_TIME,
                raw_content="保留原文",
            )


class TestPipelineMemory:
    def test_pipeline_persists_ai_extraction_not_chat_answer(self):
        store = EventStore(":memory:")
        llm = _mock_llm(_purchase_json())
        pipeline = EventPipeline(store, PromptModuleLoader(), llm_connector=llm)
        event = _purchase_event()

        stage = pipeline.process_event(event)

        assert stage.llm_response == "這是對話回覆，不是記憶 JSON"
        assert stage.capsule_source == "ai"
        assert stage.capsule.extraction_source == "ai"
        assert stage.capsule.get_dimension("location").context == "霸王茶姬"
        assert pipeline.capsule_store.count() == 1
        llm.extract_capsule.assert_called_once()

    def test_invalid_ai_output_is_corrected_once_without_relaxing_validation(self):
        invalid = json.loads(_purchase_json())
        invalid["dimensions"][0]["evidence"] = []
        invalid_text = json.dumps(invalid, ensure_ascii=False)
        llm = _mock_llm(_purchase_json())
        llm.extract_capsule.side_effect = [invalid_text, _purchase_json()]
        pipeline = EventPipeline(
            EventStore(":memory:"), PromptModuleLoader(), llm_connector=llm
        )

        stage = pipeline.process_event(_purchase_event())

        assert stage.capsule_source == "ai"
        assert stage.capsule.extraction_source == "ai"
        assert llm.extract_capsule.call_count == 2
        correction = llm.extract_capsule.call_args_list[1].kwargs
        assert "time 缺少原文證據" in correction["validation_error"]
        assert correction["previous_response"] == invalid_text

    def test_correction_request_preserves_original_evidence_rules(self):
        from pis.core.pipeline import LLMConnector

        connector = LLMConnector()
        connector.send = MagicMock(return_value={"content": "corrected"})
        classification = MagicMock(event_type="purchase")
        connector.extract_capsule(
            _purchase_event(),
            classification,
            {},
            validation_error="time 缺少原文證據",
            previous_response='{"dimensions": []}',
        )

        messages = connector.send.call_args.args[0]
        assert [message["role"] for message in messages] == [
            "system", "user", "assistant", "user",
        ]
        assert messages[2]["content"] == '{"dimensions": []}'
        assert "time 缺少原文證據" in messages[3]["content"]
        assert "不得省略證據或補造事實" in messages[3]["content"]
        original_event = json.loads(messages[1]["content"])
        assert original_event["content"] == _purchase_event().content
        assert original_event["timestamp"] == EVENT_TIME

    def test_purchase_with_blank_merchant_location_is_not_marked_ai_success(self):
        payload = json.loads(_purchase_json())
        payload["dimensions"][1].update(score=0.0, tags=[], context="", evidence=[])
        store = EventStore(":memory:")
        pipeline = EventPipeline(
            store,
            PromptModuleLoader(),
            llm_connector=_mock_llm(json.dumps(payload, ensure_ascii=False)),
        )

        stage = pipeline.process_event(_purchase_event())

        assert stage.capsule_source == "fallback"
        assert "支付記憶缺少 location.context" in stage.capsule_error
        assert store.count() == 1
        assert pipeline.capsule_store.count() == 1

    def test_bad_ai_output_falls_back_without_losing_event(self):
        store = EventStore(":memory:")
        llm = _mock_llm("模型回了一段不是 JSON 的文字")
        pipeline = EventPipeline(store, PromptModuleLoader(), llm_connector=llm)
        event = _purchase_event()

        stage = pipeline.process_event(event)

        assert store.count() == 1
        assert pipeline.capsule_store.count() == 1
        assert stage.capsule_source == "fallback"
        assert stage.capsule.extraction_source == "fallback"
        assert stage.capsule.raw_content == event.content
        assert stage.capsule_error
        assert stage.capsule.get_dimension("event").context == event.content
        assert stage.capsule.get_dimension("material") is None

    def test_llm_timeout_falls_back_and_preserves_event(self):
        store = EventStore(":memory:")
        llm = _mock_llm(_purchase_json())
        llm.extract_capsule.side_effect = LLMTimeoutError("模型逾時")
        pipeline = EventPipeline(store, PromptModuleLoader(), llm_connector=llm)

        stage = pipeline.process_event(_purchase_event())

        assert stage.error is None
        assert stage.capsule_source == "fallback"
        assert stage.capsule.extraction_error == "模型逾時"
        assert store.count() == 1
        assert pipeline.capsule_store.count() == 1

    def test_unexpected_extractor_bug_is_not_disguised_as_model_fallback(self):
        store = EventStore(":memory:")
        pipeline = EventPipeline(
            store,
            PromptModuleLoader(),
            llm_connector=_mock_llm(_purchase_json()),
        )

        with patch(
            "pis.core.pipeline.parse_ai_capsule",
            side_effect=RuntimeError("extractor bug"),
        ):
            stage = pipeline.process_event(_purchase_event())

        assert stage.error == "capsule_error: extractor bug"
        assert stage.capsule is None
        assert stage.capsule_source is None
        assert store.count() == 1
        assert pipeline.capsule_store.count() == 0

    @pytest.mark.parametrize(
        "unsafe_response",
        [
            "已記錄一杯霸王茶姬，55 元。",
            "你今天喝了霸王茶姬的飲料。",
            "你想喝什麼口味的奶茶呀？",
            "你覺得呢？",
            "已記錄：霸王茶姬一騎絕塵，總計￥56。",
        ],
    )
    def test_ungrounded_chat_is_replaced_with_explicit_fact_fallback(self, unsafe_response):
        llm = _mock_llm(_purchase_json())
        llm.send.return_value = {"content": unsafe_response}
        pipeline = EventPipeline(EventStore(":memory:"), PromptModuleLoader(), llm_connector=llm)

        stage = pipeline.process_event(_purchase_event())

        assert stage.capsule_source == "ai"
        assert "AI 回覆未通過事實檢查" in stage.llm_response
        assert _purchase_event().content in stage.llm_response
        assert unsafe_response not in stage.llm_response

    @pytest.mark.parametrize(
        "answer",
        [
            "已記錄：霸王茶姬一騎絕塵，55 元。",
            "已記錄：霸王茶姬一騎絕塵，總計￥55。",
            "要喝奶茶嗎？",
        ],
    )
    def test_grounded_chat_keeps_ai_response(self, answer):
        llm = _mock_llm(_purchase_json())
        llm.send.return_value = {"content": answer}
        pipeline = EventPipeline(EventStore(":memory:"), PromptModuleLoader(), llm_connector=llm)

        stage = pipeline.process_event(_purchase_event())

        assert stage.llm_response == answer
        assert stage.capsule_source == "ai"

    def test_same_event_never_duplicates_capsule_or_tag_statistics(self):
        store = EventStore(":memory:")
        pipeline = EventPipeline(
            store,
            PromptModuleLoader(),
            llm_connector=_mock_llm(_purchase_json()),
        )
        event = _purchase_event()

        first = pipeline.process_event(event)
        second = pipeline.process_event(
            event,
            _skip_store=True,
            _suppress_deferred=True,
        )

        assert first.capsule.id == second.capsule.id
        assert pipeline.capsule_store.count() == 1
        assert pipeline.tag_universe.get_total_capsules() == 1

    def test_restart_restores_capsule_fields_and_tag_universe(self, tmp_path):
        db_path = str(tmp_path / "pis.db")
        store = EventStore(db_path)
        pipeline = EventPipeline(
            store,
            PromptModuleLoader(),
            llm_connector=_mock_llm(_purchase_json()),
        )
        event = _purchase_event()
        created = pipeline.process_event(event)
        capsule_id = created.capsule.id
        pipeline.capsule_store.close()
        store.close()

        reopened_store = EventStore(db_path)
        reopened = EventPipeline(reopened_store, PromptModuleLoader())
        restored = reopened.capsule_store.get_by_event_id(event.id)

        assert reopened_store.count() == 1
        assert reopened.capsule_store.count() == 1
        assert reopened.tag_universe.get_total_capsules() == 1
        assert restored.id == capsule_id
        assert restored.extraction_source == "ai"
        assert restored.get_dimension("location").context == "霸王茶姬"
        assert restored.get_dimension("location").evidence == ["霸王茶姬"]
        assert "一騎絕塵" in restored.get_dimension("material").context
        assert "55" in restored.get_dimension("material").context
        assert "購買" in reopened.tag_universe.get_all_tags()

        reopened.llm_connector = _mock_llm(_purchase_json())
        duplicate = reopened.process_event(
            event,
            _skip_store=True,
            _suppress_deferred=True,
        )
        assert duplicate.capsule.id == capsule_id
        assert reopened.capsule_store.count() == 1
        assert reopened.tag_universe.get_total_capsules() == 1
        reopened.capsule_store.close()
        reopened_store.close()


class TestCapsuleStoreConcurrency:
    def test_concurrent_same_event_additions_create_only_one_capsule(self, tmp_path):
        store = CapsuleStore(str(tmp_path / "concurrent.db"))
        worker_count = 8
        barrier = threading.Barrier(worker_count)
        results = []
        errors = []

        def add_same_event():
            try:
                candidate = parse_ai_capsule(
                    _purchase_json(),
                    event_id="evt-purchase",
                    timestamp=EVENT_TIME,
                    raw_content="霸王茶姬一騎絕塵 55 元",
                    event_type="purchase",
                )
                barrier.wait(timeout=5)
                results.append(store.add(candidate))
            except Exception as error:
                errors.append(error)

        threads = [threading.Thread(target=add_same_event) for _ in range(worker_count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        assert not errors
        assert not any(thread.is_alive() for thread in threads)
        assert results.count(True) == 1
        assert results.count(False) == worker_count - 1
        assert store.count() == 1
        restored = store.get_by_event_id("evt-purchase")
        assert restored.get_dimension("location").evidence == ["霸王茶姬"]
        assert restored.get_dimension("material").evidence == ["一騎絕塵", "55"]
        store.close()


class TestPersistentConfiguration:
    def test_default_db_path_honors_environment_override(self, monkeypatch, tmp_path):
        isolated = tmp_path / "isolated.db"
        monkeypatch.setenv("PIS_DB_PATH", str(isolated))
        assert get_default_db_path() == str(isolated)

        store = EventStore(get_default_db_path())
        capsules = CapsuleStore(get_default_db_path())
        store.insert(_purchase_event())
        assert isolated.exists()
        assert store.db_path == capsules.db_path
        capsules.close()
        store.close()
