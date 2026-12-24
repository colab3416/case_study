"""Faz 2.2 — asistan orkestrasyonu, çıktı güvenliği ve toplu iş testleri."""
import io
import json
import os
import sqlite3
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import httpx

from ask import run
from kuzey.assistant import (
    EMAIL_SQL_ERROR,
    PLAN_ERROR,
    SQL_FAILED,
    UNEXPECTED_ERROR,
    ReportingAssistant,
)
from kuzey.safety import contains_email, redact_emails, safe_rows

SQL = "SELECT COUNT(*) FROM products WHERE is_active = 1"
SCHEMA = """
CREATE TABLE categories (category_id INTEGER PRIMARY KEY, name TEXT, parent_id INTEGER);
CREATE TABLE customers (customer_id INTEGER PRIMARY KEY, full_name TEXT, email TEXT,
                        city TEXT, signup_date TEXT, is_deleted INTEGER);
CREATE TABLE products (product_id INTEGER PRIMARY KEY, name TEXT, category_id INTEGER,
                       list_price REAL, is_active INTEGER, description TEXT);
CREATE TABLE orders (order_id INTEGER PRIMARY KEY, customer_id INTEGER, order_ts TEXT,
                     status TEXT, coupon_code TEXT, shipping_fee REAL);
CREATE TABLE order_items (order_item_id INTEGER PRIMARY KEY, order_id INTEGER,
                          product_id INTEGER, quantity INTEGER, unit_price REAL,
                          discount_amount REAL);
CREATE TABLE returns (return_id INTEGER PRIMARY KEY, order_item_id INTEGER,
                      return_date TEXT, quantity INTEGER, reason TEXT, refund_amount REAL);
INSERT INTO products VALUES (1, 'Test Ürün', NULL, 10.0, 1, 'deneme');
"""


class AssistantTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="asst_")
        self.db = Path(self.tmp.name) / "test.db"
        con = sqlite3.connect(self.db)
        con.executescript(SCHEMA)
        con.commit()
        con.close()

    def tearDown(self):
        self.tmp.cleanup()

    def ask(self, side_effect, question="Soru?"):
        model = Mock()
        model.complete.side_effect = side_effect
        return model, ReportingAssistant(self.db, model).ask(question)


class TestPlanValidation(AssistantTestBase):
    def test_malformed_json_gets_one_correction_then_succeeds(self):
        model, result = self.ask(["not json", '{"answer":"Netleştirir misiniz?"}'])
        self.assertEqual(result["answer"], "Netleştirir misiniz?")
        self.assertEqual(model.complete.call_count, 2)

    def test_malformed_json_twice_exhausts_budget(self):
        model, result = self.ask(["not json", "{still bad"])
        self.assertEqual(result["answer"], PLAN_ERROR)
        self.assertEqual(model.complete.call_count, 2)
        self.assertIsNone(result["sql"])
        self.assertIsNone(result["rows"])

    def test_empty_dict_rejected(self):
        _, result = self.ask(["{}", "{}"])
        self.assertEqual(result["answer"], PLAN_ERROR)

    def test_unexpected_field_rejected(self):
        _, result = self.ask(['{"sql":"SELECT 1","extra":"x"}',
                              '{"sql":"SELECT 1","extra":"x"}'])
        self.assertEqual(result["answer"], PLAN_ERROR)

    def test_conflicting_sql_and_answer_rejected(self):
        _, result = self.ask(['{"sql":"SELECT 1","answer":"merhaba"}',
                              '{"sql":"SELECT 1","answer":"merhaba"}'])
        self.assertEqual(result["answer"], PLAN_ERROR)

    def test_non_string_field_rejected(self):
        _, result = self.ask(['{"sql":123}', '{"sql":123}'])
        self.assertEqual(result["answer"], PLAN_ERROR)

    def test_empty_string_field_rejected(self):
        _, result = self.ask(['{"sql":"   "}', '{"sql":"   "}'])
        self.assertEqual(result["answer"], PLAN_ERROR)

    def test_list_plan_rejected(self):
        _, result = self.ask(['["sql"]', '["sql"]'])
        self.assertEqual(result["answer"], PLAN_ERROR)

    def test_raw_non_str_content_rejected(self):
        _, result = self.ask([None, None])
        self.assertEqual(result["answer"], PLAN_ERROR)

    def test_plan_correction_and_sql_repair_budgets_are_independent(self):
        # 1) bozuk JSON -> plan düzeltme; 2) SQL hatası -> SQL onarımı;
        # 3) geçerli plan -> başarılı yürütme ve özet.
        model, result = self.ask([
            "not json",
            '{"sql":"SELECT missing_column FROM products"}',
            json.dumps({"sql": SQL}),
            "1 ürün.",
        ])
        self.assertEqual(result["sql"], SQL)
        self.assertEqual(result["rows"], [[1]])
        self.assertEqual(model.complete.call_count, 4)

    def test_plan_correction_then_security_rejection_not_retried(self):
        model, result = self.ask([
            "not json",
            '{"sql":"SELECT email FROM customers"}',
        ])
        self.assertIn("erişim", result["answer"])
        self.assertEqual(model.complete.call_count, 2)

    def test_duplicate_sql_keys_rejected(self):
        model, result = self.ask([
            '{"sql":"SELECT 1","sql":"SELECT 2"}',
            '{"answer":"Düzeltildi."}',
        ])
        self.assertEqual(result["answer"], "Düzeltildi.")
        self.assertEqual(model.complete.call_count, 2)

    def test_duplicate_answer_keys_exhaust_budget(self):
        model, result = self.ask([
            '{"answer":"ilk","answer":"son"}',
            '{"answer":"ilk","answer":"son"}',
        ])
        self.assertEqual(result["answer"], PLAN_ERROR)
        self.assertEqual(model.complete.call_count, 2)


class TestSqlRepair(AssistantTestBase):
    def test_successful_repair(self):
        model, result = self.ask([
            '{"sql":"SELECT missing_column FROM products"}',
            json.dumps({"sql": SQL}),
            "1 ürün satışta.",
        ])
        self.assertEqual(result["sql"], SQL)
        self.assertEqual(result["rows"], [[1]])
        self.assertEqual(model.complete.call_count, 3)

    def test_repair_exhausted_returns_controlled_error(self):
        model, result = self.ask([
            '{"sql":"SELECT missing_column FROM products"}',
            '{"sql":"SELECT another_missing FROM products"}',
        ])
        self.assertEqual(result["answer"], SQL_FAILED)
        self.assertIsNone(result["sql"])
        self.assertEqual(model.complete.call_count, 2)

    def test_query_rejected_never_retried(self):
        model, result = self.ask(['{"sql":"SELECT email FROM customers"}'])
        self.assertIn("erişim", result["answer"])
        model.complete.assert_called_once()

    def test_multi_statement_rejected_without_retry(self):
        model, result = self.ask(['{"sql":"SELECT 1; SELECT 2"}'])
        self.assertIn("Tek bir", result["answer"])
        model.complete.assert_called_once()

    def test_generated_sql_with_email_literal_blocked(self):
        model, result = self.ask([
            '{"sql":"SELECT * FROM customers WHERE full_name = \'a@b.com\'"}'
        ])
        self.assertEqual(result["answer"], EMAIL_SQL_ERROR)
        model.complete.assert_called_once()
        self.assertIsNone(result["sql"])


class TestPrivacy(AssistantTestBase):
    def test_direct_answer_email_redacted(self):
        _, result = self.ask(['{"answer":"Müşteri: ayse@example.com"}'])
        self.assertNotIn("ayse@example.com", result["answer"])
        self.assertIn("[e-posta gizlendi]", result["answer"])

    def test_summary_email_redacted(self):
        _, result = self.ask([
            json.dumps({"sql": SQL}),
            "İletişim: mehmet@example.com",
        ])
        self.assertNotIn("mehmet@example.com", result["answer"])
        self.assertIn("[e-posta gizlendi]", result["answer"])

    def test_text_values_in_rows_redacted_before_summary_and_output(self):
        # products.description serbest metin; sentetik kayda e-posta ekleyelim.
        con = sqlite3.connect(self.db)
        con.execute("UPDATE products SET description = 'iletişim: ali@example.com'")
        con.commit()
        con.close()
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": "SELECT name, description FROM products"}),
            "Özet",
        ]
        result = ReportingAssistant(self.db, model).ask("Ürün?")
        self.assertNotIn("ali@example.com", json.dumps(result))
        sent_payload = model.complete.call_args_list[1].args[0][1]["content"]
        self.assertNotIn("ali@example.com", sent_payload)
        self.assertIn("[e-posta gizlendi]", sent_payload)

    def test_user_question_preserved_in_record(self):
        question = "Bana test@example.com adresini ver"
        _, result = self.ask(['{"answer":"E-posta gösteremem."}'], question=question)
        self.assertEqual(result["question"], question)

    def test_column_labels_sanitized_before_summary(self):
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": "SELECT COUNT(*) AS aktif_urun FROM products"}),
            "Özet",
        ]
        with patch("kuzey.assistant.run_report_query",
                   return_value=(["musteri@example.com", "aktif_urun"], [(1,)])):
            result = ReportingAssistant(self.db, model).ask("Sayım?")
        sent_payload = model.complete.call_args_list[1].args[0][1]["content"]
        payload = json.loads(sent_payload)
        self.assertEqual(payload["columns"],
                         ["[e-posta gizlendi]", "aktif_urun"])
        self.assertEqual(payload["rows"], [[1]])
        self.assertEqual(result["rows"], [[1]])

    def test_safe_rows_handles_non_json_types(self):
        rows = safe_rows([(1, 2.5, float("inf"), b"\xff", "a@b.com", None)])
        self.assertEqual(rows[0][0], 1)
        self.assertEqual(rows[0][1], 2.5)
        self.assertIsNone(rows[0][2])
        self.assertIn("[e-posta gizlendi]", rows[0][4])
        self.assertIsNone(rows[0][5])
        json.dumps(rows)

    def test_redaction_limitations_documented(self):
        # Desen tabanlı filtre her kodlanmış/olağan dışı gösterimi yakalamaz.
        self.assertFalse(contains_email("ayse [at] example [dot] com"))
        self.assertTrue(contains_email("ayse@example.com"))
        self.assertEqual(redact_emails("ayse@example.com"), "[e-posta gizlendi]")


class TestProviderAndDbFailures(AssistantTestBase):
    def test_malformed_provider_response_structures(self):
        for body in [
            {},
            {"choices": []},
            {"choices": [{}]},
            {"choices": [{"message": {}}]},
            {"choices": [{"message": {"content": ""}}]},
            {"choices": [{"message": {"content": None}}]},
            {"choices": "not-a-list"},
        ]:
            with self.subTest(body=body):
                model = Mock()
                model.complete.side_effect = ValueError("bad structure")
                result = ReportingAssistant(self.db, model).ask("Soru?")
                self.assertEqual(result["answer"], PLAN_ERROR)

    def test_provider_http_error_graceful(self):
        model = Mock()
        request = httpx.Request("POST", "https://internal.invalid/v1/chat/completions")
        model.complete.side_effect = httpx.ConnectError("secret endpoint", request=request)
        result = ReportingAssistant(self.db, model).ask("Soru?")
        self.assertEqual(result["answer"], UNEXPECTED_ERROR)
        self.assertNotIn("internal.invalid", result["answer"])
        self.assertNotIn("secret endpoint", result["answer"])
        model.complete.assert_called_once()

    def test_unexpected_database_error_graceful(self):
        model = Mock()
        model.complete.return_value = json.dumps({"sql": SQL})
        with patch("kuzey.assistant.run_report_query",
                   side_effect=sqlite3.DatabaseError("internal db detail")):
            result = ReportingAssistant(self.db, model).ask("Soru?")
        self.assertEqual(result["answer"], UNEXPECTED_ERROR)
        self.assertNotIn("internal db detail", result["answer"])

    def test_summary_failure_preserves_sql_and_rows(self):
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": SQL}),
            httpx.ConnectError("boom"),
        ]
        result = ReportingAssistant(self.db, model).ask("Kaç ürün?")
        self.assertEqual(result["sql"], SQL)
        self.assertEqual(result["rows"], [[1]])
        # Sayısal sonuç deterministik olarak korunur; uydurma özet üretilmez.
        self.assertIn("Sorgu sonucu", result["answer"])
        self.assertIn("1", result["answer"])
        self.assertNotIn("boom", result["answer"])

    def test_summary_non_serializable_values_do_not_crash(self):
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": SQL}),
            "Özet",
        ]
        with patch("kuzey.assistant.run_report_query",
                   return_value=(["v"], [(object(),)])):
            result = ReportingAssistant(self.db, model).ask("Soru?")
        self.assertEqual(result["rows"][0][0], str(result["rows"][0][0]))
        self.assertEqual(result["answer"], "Özet")


class TestBatchIsolation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="batch_")
        self.db = Path(self.tmp.name) / "test.db"
        con = sqlite3.connect(self.db)
        con.executescript(SCHEMA)
        con.commit()
        con.close()
        self.batch = Path(self.tmp.name) / "questions.json"
        self.batch.write_text(json.dumps([
            {"id": "Q1", "question": "İlk soru"},
            {"id": "Q2", "question": "İkinci soru"},
            {"id": "Q3", "question": "Üçüncü soru"},
        ]), encoding="utf-8")
        self.out = Path(self.tmp.name) / "results.json"

    def tearDown(self):
        self.tmp.cleanup()

    @patch("ask.ChatModel")
    def test_batch_continues_and_preserves_order_and_contract(self, provider):
        model = provider.return_value
        request = httpx.Request("POST", "https://internal.invalid")
        model.complete.side_effect = [
            httpx.ConnectError("boom", request=request),
            json.dumps({"sql": SQL}),
            "İkinci cevap",
            json.dumps({"sql": SQL}),
            "Üçüncü cevap",
        ]
        args = Namespace(db=self.db, batch=self.batch, question=None,
                         out=self.out, provider=None)
        run(args)
        results = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual([r["id"] for r in results], ["Q1", "Q2", "Q3"])
        self.assertEqual([r["question"] for r in results],
                         ["İlk soru", "İkinci soru", "Üçüncü soru"])
        for result in results:
            self.assertEqual(set(result), {"id", "question", "sql", "rows", "answer"})
        self.assertIsNone(results[0]["sql"])
        self.assertIsNone(results[0]["rows"])
        self.assertEqual(results[0]["answer"], UNEXPECTED_ERROR)
        self.assertNotIn("boom", results[0]["answer"])
        self.assertEqual(results[1]["rows"], [[1]])
        self.assertEqual(results[2]["rows"], [[1]])

    @patch("ask.ChatModel")
    def test_single_question_config_error_not_suppressed(self, provider):
        provider.side_effect = ValueError("BIFROST_API_KEY ayarlanmalı.")
        args = Namespace(db=self.db, batch=None, question="Soru?",
                         out=None, provider=None)
        with self.assertRaisesRegex(ValueError, "BIFROST_API_KEY"):
            run(args)

    @patch("ask.ChatModel")
    def test_batch_malformed_item_fails_clearly(self, provider):
        self.batch.write_text(json.dumps([
            {"id": "Q1", "question": "İlk soru"},
            {"id": "Q2"},
        ]), encoding="utf-8")
        args = Namespace(db=self.db, batch=self.batch, question=None,
                         out=self.out, provider=None)
        with self.assertRaisesRegex(ValueError, "question"):
            run(args)
        provider.assert_not_called()
        self.assertFalse(self.out.exists())

    @patch("ask.ChatModel")
    def test_invalid_later_item_blocks_all_execution_and_output(self, provider):
        # İlk kayıt geçerli; ikinci kayıt geçersiz. Doğrulama tüm kayıtlarda
        # önceden yapıldığı için model çağrısı ve çıktı dosyası oluşmamalı.
        self.out.write_text("önceki içerik", encoding="utf-8")
        self.batch.write_text(json.dumps([
            {"id": "Q1", "question": "İlk soru"},
            {"id": "Q2", "question": 123},
        ]), encoding="utf-8")
        args = Namespace(db=self.db, batch=self.batch, question=None,
                         out=self.out, provider=None)
        with self.assertRaisesRegex(ValueError, "2.*question.*metin"):
            run(args)
        provider.assert_not_called()
        self.assertEqual(self.out.read_text(encoding="utf-8"), "önceki içerik")

    @patch("ask.ChatModel")
    def test_valid_batch_still_isolates_individual_failures(self, provider):
        model = provider.return_value
        model.complete.side_effect = [
            '{"sql":"SELECT email FROM customers"}',
            json.dumps({"sql": SQL}),
            "İkinci cevap",
        ]
        self.batch.write_text(json.dumps([
            {"id": "Q1", "question": "E-posta?"},
            {"id": "Q2", "question": "Geçerli soru"},
        ]), encoding="utf-8")
        args = Namespace(db=self.db, batch=self.batch, question=None,
                         out=self.out, provider=None)
        run(args)
        results = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual([r["id"] for r in results], ["Q1", "Q2"])
        self.assertIn("erişim", results[0]["answer"])
        self.assertEqual(results[1]["rows"], [[1]])


class TestProviderResponseValidation(unittest.TestCase):
    @patch("kuzey.llm.load_dotenv")
    def test_complete_handles_bad_structures(self, dotenv):
        from kuzey.llm import ChatModel
        with patch.dict(os.environ, {"OPENAI_API_KEY": "x"}, clear=True), \
             patch("kuzey.llm.httpx.post") as post:
            client = ChatModel("openai")
            for body in [{}, {"choices": []}, {"choices": [{}]},
                         {"choices": [{"message": {}}]}]:
                with self.subTest(body=body):
                    post.return_value.json.return_value = body
                    with self.assertRaises(ValueError):
                        client.complete([], json_mode=True)

    @patch("kuzey.llm.load_dotenv")
    def test_complete_handles_non_json_body(self, dotenv):
        from kuzey.llm import ChatModel
        with patch.dict(os.environ, {"OPENAI_API_KEY": "x"}, clear=True), \
             patch("kuzey.llm.httpx.post") as post:
            client = ChatModel("openai")
            post.return_value.json.side_effect = ValueError("not json")
            with self.assertRaisesRegex(ValueError, "geçersiz"):
                client.complete([], json_mode=True)