"""Faz 3.4 — tablo güvenliği, varsayım bağlamı, boş sonuç, sayısal duyarlılık."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from semantic_fixtures import create_semantic_db

from kuzey.assistant import ReportingAssistant
from kuzey.formatting import format_result


class TableSafetyTests(unittest.TestCase):
    def test_pipe_newline_and_backslash_are_escaped(self):
        rows = [["a|b", "line1\nline2", "c:\\tmp\\x"]]
        answer = format_result(["col|one", "col\ntwo", "path\\col"], rows)
        data_line = [line for line in answer.splitlines()
                     if line.startswith("| a")][0]
        self.assertIn("a\\|b", data_line)
        self.assertIn("line1 line2", data_line)
        self.assertIn("c:\\\\tmp\\\\x", data_line)
        # Başlık da kaçışlanır.
        self.assertIn("col\\|one", answer)
        self.assertIn("col two", answer)
        self.assertIn("path\\\\col", answer)
        # Tablo satır yapısı bozulmaz: her satır aynı sayıda ayraç taşır.
        table_lines = [line for line in answer.splitlines() if line.startswith("|")]
        counts = {line.count("|") - line.count("\\|") for line in table_lines}
        self.assertEqual(len(counts), 1)

    def test_structured_rows_preserved_by_caller(self):
        raw = [["a|b", 1.25]]
        answer = format_result(["text", "value"], raw)
        self.assertEqual(raw, [["a|b", 1.25]])
        self.assertIn("a\\|b", answer)


class NumericPrecisionTests(unittest.TestCase):
    def test_small_nonzero_not_displayed_as_zero(self):
        answer = format_result(["oran"], [[0.004]])
        cell = [line for line in answer.splitlines() if line.startswith("| 0")][0]
        self.assertNotEqual(cell.strip("| "), "0,00")
        self.assertIn("0,004", answer)

    def test_money_uses_cent_level_only_when_explicit(self):
        money = format_result(["ciro_tl"], [[1234.5]])
        ratio = format_result(["oran"], [[1234.5]])
        self.assertIn("1.234,50", money)
        self.assertIn("1.234,5", ratio)
        self.assertNotIn("1.234,50", ratio)

    def test_small_money_value_not_lost_to_rounding(self):
        answer = format_result(["ciro_tl"], [[0.004]])
        self.assertIn("0,004", answer)
        self.assertNotIn("| 0,00 |", answer)

    def test_high_precision_non_monetary_value(self):
        answer = format_result(["katsayi"], [[1.23456789]])
        self.assertIn("1,23456789", answer)

    def test_large_integer_grouping(self):
        self.assertIn("1.234.567", format_result(["adet"], [[1234567]]))

    def test_english_money_aliases_use_cents(self):
        answer = format_result(["revenue", "total_amount", "price"], [[1234.5, 1.2, 0.5]])
        self.assertIn("1.234,50", answer)
        self.assertIn("1,20", answer)
        self.assertIn("0,50", answer)


class AssistantTargetedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fix34_")
        self.db = create_semantic_db(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_empty_result_has_no_llm_summary_call(self):
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": "SELECT * FROM products WHERE is_active = 99"}),
        ]
        result = ReportingAssistant(self.db, model).ask("Var olmayan ürün?")
        self.assertEqual(model.complete.call_count, 1)
        self.assertEqual(result["rows"], [])
        self.assertIn("satır döndürmedi", result["answer"])

    def test_assumption_in_scalar_payload_and_displayed_once(self):
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": "SELECT COUNT(*) AS adet FROM orders",
                        "assumption": "Sipariş tarihi kohortu esas alındı."}),
            "2 sipariş.",
        ]
        result = ReportingAssistant(self.db, model).ask("Net ciro?")
        payload = json.loads(model.complete.call_args_list[1].args[0][1]["content"])
        self.assertEqual(payload["assumption"], "Sipariş tarihi kohortu esas alındı.")
        self.assertEqual(result["answer"].count("Varsayım:"), 1)
        self.assertIn("2 sipariş.", result["answer"])

    def test_stale_assumption_not_reused_after_repair(self):
        # İlk plan SQL hatası verir ve varsayım taşır. Onarım sonrası yeni plan
        # varsayımsızdır; eski varsayım nihai cevapta görünmemelidir.
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": "SELECT missing_column FROM products",
                        "assumption": "ESKİ VARSAYIM"}),
            json.dumps({"sql": "SELECT COUNT(*) AS aktif_urun FROM products WHERE is_active=1"}),
            "1 aktif ürün.",
        ]
        result = ReportingAssistant(self.db, model).ask("Kaç ürün?")
        self.assertEqual(result["rows"], [[1]])
        self.assertNotIn("ESKİ VARSAYIM", result["answer"])
        self.assertEqual(result["answer"], "1 aktif ürün.")

    def test_empty_result_with_assumption_deterministic(self):
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": "SELECT * FROM products WHERE is_active = 99",
                        "assumption": "Yalnızca aktif ürünler."}),
        ]
        result = ReportingAssistant(self.db, model).ask("Ürün?")
        self.assertEqual(model.complete.call_count, 1)
        self.assertIn("Varsayım: Yalnızca aktif ürünler.", result["answer"])
        self.assertIn("satır döndürmedi", result["answer"])
