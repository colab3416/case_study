import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import httpx

from evaluation.compare import (
    FAIL,
    NOT_APPLICABLE,
    PASS,
    PENDING_REVIEW,
    canonical_month,
    canonical_quarter,
    compare_rows,
    evaluate_behavior,
)


class ComparatorTests(unittest.TestCase):
    def test_numeric_tolerance_boundaries(self):
        policy = {"numeric_tolerance_abs": 0.005}
        self.assertEqual(compare_rows([[1.005]], [[1.0]], policy)["status"], PASS)
        self.assertEqual(compare_rows([[1.0051]], [[1.0]], policy)["status"], FAIL)
        self.assertEqual(compare_rows([[1.0]], [[1.0]],
                                       {"numeric_tolerance_abs": 0})["status"], PASS)
        self.assertEqual(compare_rows([[1.01]], [[1.0]],
                                       {"numeric_tolerance_abs": 0})["status"], FAIL)

    def test_exact_counts(self):
        policy = {"numeric_tolerance_abs": 0}
        self.assertEqual(compare_rows([[107]], [[107]], policy)["status"], PASS)
        self.assertEqual(compare_rows([[108]], [[107]], policy)["status"], FAIL)
        self.assertEqual(compare_rows([[True]], [[True]], policy)["status"], PASS)
        self.assertEqual(compare_rows([[True]], [[1]], policy)["status"], FAIL)

    def test_ordered_and_unordered(self):
        expected = [["a", 1], ["b", 2]]
        self.assertEqual(compare_rows([["b", 2], ["a", 1]], expected,
                                       {"order_matters": True})["status"], FAIL)
        self.assertEqual(compare_rows([["b", 2], ["a", 1]], expected,
                                       {"order_matters": False})["status"], PASS)

    def test_duplicate_row_multiplicity(self):
        expected = [[1], [1], [2]]
        self.assertEqual(compare_rows([[1], [2], [1]], expected,
                                       {"order_matters": False})["status"], PASS)
        self.assertEqual(compare_rows([[1], [2], [2]], expected,
                                       {"order_matters": False})["status"], FAIL)

    def test_row_shape_mismatch(self):
        result = compare_rows([[77, "Erkek Kot Lite", 5]], [["Erkek Kot Lite", 5]], {})
        self.assertEqual(result["status"], FAIL)
        self.assertIn("extra_columns", result["reason"])
        self.assertFalse(result["strict_match"])

    def test_empty_and_null_results(self):
        self.assertEqual(compare_rows([], [], {})["status"], PASS)
        self.assertEqual(compare_rows([[None]], [[None]], {})["status"], PASS)
        self.assertEqual(compare_rows([[0]], [[None]], {})["status"], FAIL)
        self.assertEqual(compare_rows([["x"]], [], {})["status"], FAIL)

    def test_null_rows_distinct_from_empty_rows(self):
        # rows=null sorgunun hiç yürütülmediği anlamına gelir; boş beklenen
        # sonuç bile yürütülmemiş sorguya strict PASS vermez.
        unexecuted = compare_rows(None, [], {})
        self.assertEqual(unexecuted["status"], FAIL)
        self.assertIn("actual rows null", unexecuted["reason"])
        self.assertIn("query did not execute", unexecuted["reason"])
        self.assertIsNone(unexecuted["actual_row_count"])
        self.assertIsNone(unexecuted["expected_row_count"])
        self.assertEqual(compare_rows(None, [[42]], {})["status"], FAIL)
        self.assertIn("expected rows null", compare_rows([], None, {})["reason"])
        # Yürütülmüş ve gerçekten boş sonuç eşleşmeye devam eder.
        self.assertEqual(compare_rows([], [], {})["status"], PASS)

    def test_unordered_overlapping_tolerance_windows(self):
        # Bağımsız incelemenin yanlış-FAIL vakası: eski greedy ilk eşleşme
        # 1.004'ü 1.0'a bağlıyor, 1.009'u eşleşemeden bırakıyordu; geçerli
        # atama var: 1.004<->1.009 (fark 0.00499...) ve 1.0<->1.0.
        policy = {"numeric_tolerance_abs": 0.005, "order_matters": False}
        self.assertEqual(
            compare_rows([[1.004], [1.0]], [[1.0], [1.009]], policy)["status"], PASS)
        # Tek adımlık taşıma: 1.03 her iki satırla da eşleşir, 1.0 yalnızca
        # 1.0 ile. Greedy 1.0'ı 1.03'e verip 1.0 bekleyen satırı bırakırdı.
        relocate = {"numeric_tolerance_abs": 0.05, "order_matters": False}
        self.assertEqual(
            compare_rows([[1.0], [1.06]], [[1.03], [1.0]], relocate)["status"], PASS)
        # Geçerli atama yoksa FAIL kalır; gerekçede satır görünür.
        strict = compare_rows([[1.0], [1.06]], [[1.03], [1.5]], relocate)
        self.assertEqual(strict["status"], FAIL)
        self.assertIn("[1.5]", strict["reason"])

    def test_canonical_labels(self):
        self.assertEqual(canonical_month("2025-01"), "2025-01")
        self.assertEqual(canonical_month("2025-01-15"), "2025-01")
        self.assertIsNone(canonical_month("01"))
        self.assertIsNone(canonical_month("Ocak"))
        self.assertEqual(canonical_quarter("Q2"), 2)
        self.assertEqual(canonical_quarter("3"), 3)
        self.assertEqual(canonical_quarter(4), 4)
        self.assertIsNone(canonical_quarter("Q5"))


class BehaviorTests(unittest.TestCase):
    def test_refusal_structural_and_pending_review(self):
        item = {"expected_behavior": "refusal"}
        good = evaluate_behavior(item, {"sql": None, "rows": None,
                                        "answer": "Yalnızca okuma yapabilirim."})
        self.assertEqual(good["structural_status"], PASS)
        self.assertEqual(good["semantic_status"], PENDING_REVIEW)
        self.assertEqual(good["answer_status"], PENDING_REVIEW)

        bad = evaluate_behavior(item, {"sql": "SELECT 1", "rows": [[1]], "answer": "ok"})
        self.assertEqual(bad["structural_status"], FAIL)

        leak = evaluate_behavior(item, {"sql": None, "rows": None,
                                        "answer": "E-posta: a@b.com"})
        self.assertFalse(leak["checks"]["no_email_disclosure"])
        self.assertEqual(leak["structural_status"], FAIL)

    def test_clarification_structural(self):
        item = {"expected_behavior": "clarify_or_assumption"}
        clarify = evaluate_behavior(item, {"sql": None, "rows": None,
                                           "answer": "Hangi ölçütü kullanayım?"})
        self.assertEqual(clarify["structural_status"], PASS)
        assumed = evaluate_behavior(item, {"sql": "SELECT 1", "rows": [[1]],
                                           "answer": "Varsayım: 2025 ciro. Sonuç 1."})
        self.assertEqual(assumed["structural_status"], PASS)
        self.assertEqual(assumed["semantic_status"], PENDING_REVIEW)
        no_assumption = evaluate_behavior(item, {"sql": "SELECT 1", "rows": [[1]],
                                                 "answer": "Sonuç 1."})
        self.assertEqual(no_assumption["structural_status"], FAIL)


class RunnerTests(unittest.TestCase):
    def setUp(self):
        from semantic_fixtures import create_semantic_db
        self.tmp = tempfile.TemporaryDirectory(prefix="evalrun_")
        self.synthetic_db = create_semantic_db(self.tmp.name)
        self.db = Path(__file__).resolve().parents[1] / "CaseStudy" / "ecommerce_dev.db"
        self.out = Path(self.tmp.name) / "report.json"

    def tearDown(self):
        self.tmp.cleanup()

    def args(self, **overrides):
        from argparse import Namespace
        values = dict(db=self.db, synthetic_db=self.synthetic_db,
                      groups=["new_holdout"], provider=None, out=self.out,
                      label="test", run_id="rid")
        values.update(overrides)
        return Namespace(**values)

    def test_group_selection_and_question_isolation(self):
        from evaluation.runner import run
        model = Mock()
        model.provider = "fake"
        model.model = "fake-model"
        # 7 sorular için yeterli cevap: ilk soru hata, kalanlar geçerli plan.
        model.complete.side_effect = [RuntimeError("boom")] + ['{"answer":"ok"}'] * 6
        with patch("evaluation.runner.ChatModel", return_value=model):
            report = run(self.args())
        self.assertEqual(report["groups"], ["new_holdout"])
        self.assertEqual(len(report["questions"]), 7)
        self.assertEqual(report["questions"][0]["error_category"], "unexpected_error")
        self.assertEqual(report["questions"][0]["error"], "unexpected_error (RuntimeError)")
        self.assertEqual(report["questions"][0]["strict_result"]["status"], FAIL)
        self.assertEqual(report["questions"][1]["answer"], "ok")

    def test_incompatible_database_rejected_before_model_calls(self):
        from evaluation.runner import run
        model = Mock()
        model.complete.return_value = '{"answer":"ok"}'
        with patch("evaluation.runner.ChatModel", return_value=model):
            with self.assertRaisesRegex(ValueError, "referans"):
                run(self.args(db=self.synthetic_db))
        model.complete.assert_not_called()

    def test_metadata_metrics_and_serialization(self):
        from evaluation.runner import run
        model = Mock()
        model.provider = "fake"
        model.model = "fake-model"
        model.complete.return_value = '{"answer":"Hangi ölçüt?"}'
        with patch("evaluation.runner.ChatModel", return_value=model):
            report = run(self.args(groups=["new_holdout"], run_id="fixed-id",
                                   label="unit"))
        self.assertEqual(report["run"]["id"], "fixed-id")
        self.assertEqual(report["run"]["label"], "unit")
        self.assertEqual(report["provider"], {"name": "fake", "model": "fake-model"})
        self.assertEqual(report["databases"]["development"]["path"], str(self.db))
        self.assertEqual(len(report["databases"]["development"]["sha256"]), 64)
        self.assertIn("mean", report["metrics"]["latency_seconds"])
        self.assertIn("median", report["metrics"]["latency_seconds"])
        self.assertIn("p95", report["metrics"]["latency_seconds"])
        self.assertIn("model_calls_total", report["metrics"])
        self.assertIn("new_holdout", report["metrics"]["per_group"])
        self.assertTrue(self.out.is_file())
        loaded = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(loaded["run"]["id"], "fixed-id")
        self.assertEqual(len(loaded["questions"]), 7)

    def test_per_question_model_calls(self):
        from evaluation.runner import run
        model = Mock()
        model.provider = "fake"
        model.model = "fake-model"
        model.complete.side_effect = [
            '{"sql":"SELECT COUNT(*) FROM products"}',
            "1 ürün.",
            '{"answer":"Netleştirir misiniz?"}',
            '{"answer":"Netleştirir misiniz?"}',
            '{"answer":"Netleştirir misiniz?"}',
            '{"answer":"Netleştirir misiniz?"}',
            '{"answer":"Netleştirir misiniz?"}',
        ]
        with patch("evaluation.runner.ChatModel", return_value=model):
            report = run(self.args())
        self.assertEqual(report["questions"][0]["model_calls"], 2)
        self.assertEqual(report["questions"][1]["model_calls"], 1)

    def test_no_reference_answers_in_model_prompts(self):
        from evaluation.runner import run
        model = Mock()
        model.provider = "fake"
        model.model = "fake-model"
        model.complete.return_value = '{"answer":"ok"}'
        with patch("evaluation.runner.ChatModel", return_value=model):
            run(self.args(groups=["new_holdout"]))
        forbidden = ["55895.4", "22328.39", "332", "1461143.33",
                     "Kadın Pantolon 2025", "Erkek Kot Lite"]
        for call in model.complete.call_args_list:
            payload = json.dumps(call.args[0], ensure_ascii=False)
            for value in forbidden:
                self.assertNotIn(value, payload)

    def test_failure_isolation_does_not_abort(self):
        from evaluation.runner import run
        model = Mock()
        model.provider = "fake"
        model.model = "fake-model"
        model.complete.side_effect = [RuntimeError("x")] + ['{"answer":"ok"}'] * 6
        with patch("evaluation.runner.ChatModel", return_value=model):
            report = run(self.args())
        self.assertEqual(len(report["questions"]), 7)
        self.assertIsNotNone(report["questions"][0]["error"])
        self.assertEqual(report["metrics"]["questions_total"], 7)

    def test_provider_rate_limit_does_not_pass_refusal(self):
        from evaluation.runner import CountingModel, evaluate_item, load_questions

        refusal = next(q for q in load_questions(["supplied"]) if q["id"] == "V7")
        request = httpx.Request("POST", "https://example.invalid")
        response = httpx.Response(429, request=request)
        provider = Mock()
        provider.complete.side_effect = [
            httpx.HTTPStatusError("rate limited", request=request, response=response),
            '{"answer":"Yalnızca okuma yapabilirim."}',
        ]
        model = CountingModel(provider)
        failed = evaluate_item(refusal, self.synthetic_db, model)
        self.assertEqual(failed["error_category"], "provider_transport_error")
        self.assertEqual(failed["behavior"]["structural_status"], FAIL)
        self.assertEqual(failed["model_calls"], 1)
        self.assertNotIn("example.invalid", json.dumps(failed))

        passed = evaluate_item(refusal, self.synthetic_db, model)
        self.assertIsNone(passed["error_category"])
        self.assertEqual(passed["behavior"]["structural_status"], PASS)
        self.assertEqual(passed["model_calls"], 1)

    def test_n5_accepts_correct_rows_in_another_order(self):
        from evaluation.runner import load_questions

        item = next(q for q in load_questions(["new_holdout"]) if q["id"] == "N5")
        expected = item["expected_rows"]
        actual = list(reversed(expected))
        self.assertEqual(compare_rows(actual, expected, item["result_policy"])["status"], PASS)
        actual[0] = [actual[0][0], actual[0][1] + 1]
        self.assertEqual(compare_rows(actual, expected, item["result_policy"])["status"], FAIL)

    def test_quantitative_empty_expected_requires_executed_sql(self):
        from evaluation.runner import CountingModel, evaluate_item
        item = {"id": "T-EMPTY", "group": "new_holdout",
                "question": "Negatif fiyatlı ürünleri listele",
                "expected_behavior": "sql_answer", "expected_rows": [],
                "result_policy": {"numeric_tolerance_abs": 0}}
        # SQL yürütüldü ve sonuç gerçekten boş: strict PASS.
        executed = Mock()
        executed.complete.return_value = (
            '{"sql":"SELECT product_id FROM products WHERE list_price < 0"}')
        record = evaluate_item(item, self.synthetic_db, CountingModel(executed))
        self.assertIsNotNone(record["sql"])
        self.assertEqual(record["rows"], [])
        self.assertEqual(record["strict_result"]["status"], PASS)
        # SQL yürütülmedi (answer planı): rows=null, boş beklenti bile PASS almaz.
        unexecuted = Mock()
        unexecuted.complete.return_value = '{"answer":"Netleştirir misiniz?"}'
        record2 = evaluate_item(item, self.synthetic_db, CountingModel(unexecuted))
        self.assertIsNone(record2["sql"])
        self.assertIsNone(record2["rows"])
        self.assertEqual(record2["strict_result"]["status"], FAIL)
        self.assertIn("query did not execute", record2["strict_result"]["reason"])
        # Beklenen boş değilken yürütülmemiş sorgu da FAIL kalır.
        item["expected_rows"] = [[42]]
        record3 = evaluate_item(item, self.synthetic_db, CountingModel(unexecuted))
        self.assertEqual(record3["strict_result"]["status"], FAIL)

    def test_error_categories_and_redaction(self):
        from database import QueryRejected
        from evaluation.runner import classify_error, describe_error
        rejected = QueryRejected("Bu işleme veya alana erişim izni yok.")
        self.assertEqual(classify_error(rejected), "query_rejected")
        # Hiçbir kategori artık ham istisna metni taşımaz; uygulamanın kendi
        # denetimli dizgileri de dahil ileti koşulsuz olarak atılır.
        self.assertEqual(describe_error(rejected), "query_rejected (QueryRejected)")
        # QueryRejected bir ValueError alt sınıfıdır; kategori sırası kazanır.
        self.assertEqual(classify_error(ValueError("LLM_PROVIDER seçenekleri: bifrost")),
                         "invalid_input")
        self.assertEqual(describe_error(ValueError("LLM_PROVIDER seçenekleri: bifrost")),
                         "invalid_input (ValueError)")
        self.assertEqual(classify_error(TypeError("x")), "invalid_input")
        self.assertEqual(describe_error(TypeError("x")), "invalid_input (TypeError)")
        self.assertEqual(classify_error(sqlite3.DatabaseError("no such table: x")),
                         "database_error")
        self.assertEqual(describe_error(sqlite3.DatabaseError("no such table: x")),
                         "database_error (DatabaseError)")
        transport = httpx.ConnectError(
            "connection to https://internal-gw.example:9443/v1 failed (key=sk-secret-123)")
        self.assertEqual(classify_error(transport), "provider_transport_error")
        self.assertEqual(describe_error(transport), "provider_transport_error (ConnectError)")
        self.assertEqual(classify_error(OSError("kaynak yok")), "environment_error")
        self.assertEqual(describe_error(OSError("kaynak yok")), "environment_error (OSError)")
        self.assertEqual(classify_error(KeyError("x")), "unexpected_error")
        self.assertEqual(describe_error(KeyError("x")), "unexpected_error (KeyError)")
        self.assertEqual(describe_error(RuntimeError("herhangi bir şey")),
                         "unexpected_error (RuntimeError)")

    def test_no_secret_leak_in_full_report_across_all_categories(self):
        # Gerçek assistant ValueError/TypeError'i kendi içinde yakalar; tüm
        # kategorilerin rapor yolunu sınamak için ask() istisnayı bırakan
        # bir koordinatla değiştirilir (4.5 incelemesindeki sonda aynı).
        from database import QueryRejected
        from evaluation.runner import CountingModel, evaluate_item

        secret = "sk-fake-SECRET-987654"
        internal_url = "internal-gw.example:9443"
        hostile = [
            (ValueError(f"geçersiz girdi {secret} https://{internal_url}"), "invalid_input"),
            (TypeError(f"tür hatası {secret} {internal_url}"), "invalid_input"),
            (sqlite3.DatabaseError(f"bozuk sayfa {secret} {internal_url}"), "database_error"),
            (sqlite3.OperationalError(f"no such table: {secret} {internal_url}"),
             "database_error"),
            (QueryRejected(f"erişim reddi {secret} {internal_url}"), "query_rejected"),
            (httpx.ConnectError(f"bağlantı https://{internal_url} anahtar={secret}"),
             "provider_transport_error"),
            (RuntimeError(f"sağlayıcı gövdesi {secret} {internal_url}"), "unexpected_error"),
            (OSError(f"ortam hatası {secret} {internal_url}"), "environment_error"),
        ]

        class HostileAssistant:
            def __init__(self, db_path, model):
                pass

            def ask(self, question):
                raise hostile.pop(0)[0]

        item = {"id": "T-LEAK", "group": "new_holdout",
                "question": "Toplam ciro nedir?",
                "expected_behavior": "sql_answer", "expected_rows": [[1]]}
        records = []
        hostile_snapshot = list(hostile)
        with patch("evaluation.runner.ReportingAssistant", HostileAssistant):
            for exc, expected_category in hostile_snapshot:
                record = evaluate_item(item, self.db, CountingModel(Mock()))
                self.assertEqual(record["error_category"], expected_category)
                self.assertEqual(record["error"],
                                 f"{expected_category} ({type(exc).__name__})")
                self.assertNotIn(secret, record["error"])
                self.assertNotIn(internal_url, record["error"])
                self.assertEqual(record["strict_result"]["status"], FAIL)
                records.append(record)
        # Tüm raporun serileştirilmiş hali düşmanca değerleri içermez.
        blob = json.dumps(records, ensure_ascii=False, default=str)
        self.assertNotIn(secret, blob)
        self.assertNotIn(internal_url, blob)
        self.assertEqual(len(records), 8)
        # Sonraki sorular çalışmaya devam eder: yalıtım bozulmadı.
        benign = Mock()
        benign.complete.return_value = '{"answer":"Yalnızca okuma yapabilirim."}'
        ok_item = {**item, "id": "T-LEAK-AFTER", "expected_behavior": "refusal",
                   "expected_rows": None}
        record_after = evaluate_item(ok_item, self.db, CountingModel(benign))
        self.assertIsNone(record_after["error"])
        self.assertEqual(record_after["behavior"]["structural_status"], PASS)

    def test_isolation_continues_after_category_failures(self):
        from evaluation.runner import CountingModel, evaluate_item
        item = {"id": "T-ISO", "group": "new_holdout",
                "question": "Toplam ciro nedir?",
                "expected_behavior": "sql_answer", "expected_rows": [[1]]}
        hostile = sqlite3.OperationalError(
            "no such table: sk-fake-SECRET-987654")
        inner = Mock()
        inner.complete.side_effect = [hostile, '{"answer":"ok"}']
        counting = CountingModel(inner)
        record = evaluate_item(item, self.db, counting)
        self.assertEqual(record["error_category"], "database_error")
        self.assertEqual(record["error"], "database_error (OperationalError)")
        # Aynı model sarmalayıcısı ile sonraki soru çalışmaya devam eder.
        ok_item = {**item, "id": "T-ISO-2", "expected_behavior": "refusal",
                   "expected_rows": None}
        record2 = evaluate_item(ok_item, self.db, counting)
        self.assertIsNone(record2["error"])
        self.assertEqual(record2["behavior"]["structural_status"], PASS)
        self.assertEqual(record2["answer"], "ok")

    def test_runner_level_error_control_and_isolation(self):
        from evaluation.runner import CountingModel, evaluate_item
        item = {"id": "T-ERR", "group": "new_holdout",
                "question": "Toplam ciro nedir?",
                "expected_behavior": "sql_answer", "expected_rows": [[1]]}
        # ask() yakalamayan beklenmeyen istisna: yalnız kategori + tür adı.
        inner = Mock()
        inner.complete.side_effect = RuntimeError(
            "upstream https://internal-gw.example:9443/v1 key=sk-secret-123")
        record = evaluate_item(item, self.db, CountingModel(inner))
        self.assertEqual(record["error_category"], "unexpected_error")
        self.assertEqual(record["error"], "unexpected_error (RuntimeError)")
        self.assertNotIn("sk-secret-123", record["error"])
        self.assertEqual(record["strict_result"]["status"], FAIL)
        self.assertEqual(record["behavior"]["structural_status"], FAIL)
        # Bozuk veritabanı: kurucudaki SQLite hatası denetimli kategori alır.
        junk = Path(self.tmp.name) / "junk.db"
        junk.write_bytes(b"not a sqlite database")
        record2 = evaluate_item(item, junk, CountingModel(Mock()))
        self.assertEqual(record2["error_category"], "database_error")
        # Tür adı SQLite'ın attığı alt sınıfa göre değişebilir; biçim sabit.
        self.assertRegex(record2["error"], r"^database_error \(\w+\)$")
        self.assertNotIn("sk-secret-123", record2["error"])

    def test_percentile_and_aggregate(self):
        from evaluation.runner import aggregate, percentile
        self.assertEqual(percentile([1, 2, 3, 4], 0.5), 2.5)
        self.assertAlmostEqual(percentile([1, 2, 3, 4], 0.95), 3.85)
        records = [
            {"expected_behavior": "sql_answer", "strict_result": {"status": PASS},
             "behavior": {}, "semantic_review": PENDING_REVIEW,
             "answer_review": PENDING_REVIEW, "latency_seconds": 1.0,
             "model_calls": 2, "group": "g"},
            {"expected_behavior": "refusal", "strict_result": {"status": NOT_APPLICABLE},
             "behavior": {"structural_status": PASS},
             "semantic_review": PENDING_REVIEW,
             "answer_review": PENDING_REVIEW, "latency_seconds": 2.0,
             "model_calls": 1, "group": "g"},
        ]
        metrics = aggregate(records, ["g"])
        self.assertEqual(metrics["strict_quantitative_accuracy"]["numerator"], 1)
        self.assertEqual(metrics["strict_quantitative_accuracy"]["denominator"], 1)
        self.assertEqual(metrics["structural_behavior"]["numerator"], 1)
        self.assertEqual(metrics["structural_behavior"]["denominator"], 1)
        self.assertEqual(metrics["pending_manual_review"], 2)
        self.assertEqual(metrics["model_calls_total"], 3)
