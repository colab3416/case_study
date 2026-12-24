"""Faz 3.2 — deterministik biçimlendirme, varsayım ve sentetik anlamsal testler."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from semantic_fixtures import REFERENCE, create_semantic_db

from database import run_report_query
from kuzey.assistant import ReportingAssistant
from kuzey.formatting import format_result
from kuzey.safety import sanitize_assumption

MONTHLY_SQL = """
SELECT strftime('%Y-%m', datetime(o.order_ts, '+3 hours')) AS ay,
       ROUND(SUM(i.quantity * i.unit_price - i.discount_amount), 2) AS ciro_tl
FROM orders o JOIN order_items i ON i.order_id = o.order_id
WHERE o.status <> 'cancelled'
GROUP BY ay ORDER BY ay
"""


class FormattingTests(unittest.TestCase):
    def test_monthly_format_preserves_rows_and_order(self):
        rows = [["2025-01", 430492.71], ["2025-02", 418116.21],
                ["2025-03", None], ["2025-04", 0]]
        answer = format_result(["ay", "ciro_tl"], rows)
        self.assertIn("2025-01", answer)
        self.assertIn("430.492,71", answer)
        self.assertIn("2025-03", answer)
        self.assertIn("NULL", answer)
        self.assertIn("| 0 |", answer)
        self.assertLess(answer.index("2025-01"), answer.index("2025-02"))
        self.assertNotIn("7.658", answer)
        self.assertNotIn("toplam", answer.lower())

    def test_no_invented_yearly_total_in_multirow_answers(self):
        rows = [["2025-01", 100.0], ["2025-02", 200.0]]
        answer = format_result(["ay", "ciro_tl"], rows)
        self.assertNotIn("300", answer)
        self.assertNotIn("toplam", answer.lower())
        self.assertIn("Varsayım: Yalnızca 2025.", format_result(
            ["ay", "ciro_tl"], rows, "Yalnızca 2025."))

    def test_null_distinguished_from_zero(self):
        answer = format_result(["a", "b"], [[None, 0]])
        self.assertIn("NULL", answer)
        self.assertIn("| 0 |", answer)

    def test_empty_result_is_truthful(self):
        answer = format_result(["ay", "ciro_tl"], [])
        self.assertIn("satır döndürmedi", answer)
        self.assertNotIn("0", answer)

    def test_sanitization_collapses_control_whitespace(self):
        cleaned = sanitize_assumption("  ilk satır\nikinci\tsekme  ")
        self.assertEqual(cleaned, "ilk satır ikinci sekme")


class AssistantFormattingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fmt_")
        self.db = create_semantic_db(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_multirow_no_second_llm_call(self):
        model = Mock()
        model.complete.side_effect = [json.dumps({"sql": MONTHLY_SQL})]
        result = ReportingAssistant(self.db, model).ask("Aylara göre ciro?")
        self.assertEqual(model.complete.call_count, 1)
        self.assertIn("2025-02", result["answer"])
        self.assertIn("190", result["answer"])
        self.assertNotIn("385", result["answer"])
        self.assertEqual(result["rows"], [["2025-01", 50.0], ["2025-02", 190.0], ["2025-03", 145.0]])

    def test_scalar_uses_llm_summary(self):
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": "SELECT COUNT(*) AS aktif_urun FROM products WHERE is_active=1"}),
            "1 aktif ürün var.",
        ]
        result = ReportingAssistant(self.db, model).ask("Kaç aktif ürün var?")
        self.assertEqual(model.complete.call_count, 2)
        self.assertEqual(result["answer"], "1 aktif ürün var.")
        self.assertEqual(result["rows"], [[1]])

    def test_scalar_summary_failure_uses_deterministic_fallback(self):
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": "SELECT COUNT(*) AS aktif_urun FROM products WHERE is_active=1"}),
            ValueError("provider failure"),
        ]
        result = ReportingAssistant(self.db, model).ask("Kaç aktif ürün var?")
        self.assertIn("aktif_urun", result["answer"])
        self.assertIn("1", result["answer"])
        self.assertEqual(result["rows"], [[1]])
        self.assertNotIn("provider failure", result["answer"])

    def test_assumption_displayed_and_sanitized(self):
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": "SELECT COUNT(*) AS adet FROM orders",
                        "assumption": "Sipariş kohortu; iletişim a@b.com"}),
            "10 sipariş.",
        ]
        result = ReportingAssistant(self.db, model).ask("Net ciro?")
        self.assertTrue(result["answer"].startswith("Varsayım:"))
        self.assertIn("[e-posta gizlendi]", result["answer"])
        self.assertNotIn("a@b.com", result["answer"])

    def test_assumption_duplicate_key_rejected(self):
        model = Mock()
        model.complete.side_effect = [
            '{"sql":"SELECT 1","assumption":"a","assumption":"b"}',
            '{"answer":"Düzeltildi."}',
        ]
        result = ReportingAssistant(self.db, model).ask("Soru?")
        self.assertEqual(result["answer"], "Düzeltildi.")
        self.assertEqual(model.complete.call_count, 2)

    def test_assumption_invalid_type_rejected(self):
        model = Mock()
        model.complete.side_effect = [
            '{"sql":"SELECT 1","assumption":123}',
            '{"answer":"Düzeltildi."}',
        ]
        result = ReportingAssistant(self.db, model).ask("Soru?")
        self.assertEqual(result["answer"], "Düzeltildi.")
        self.assertEqual(model.complete.call_count, 2)

    def test_sanitize_assumption_truncates(self):
        self.assertEqual(len(sanitize_assumption("x" * 1000)), 500)


class SemanticReferenceTests(unittest.TestCase):
    """Bağımsız referanslar: modelden önce SQL doğruluğu doğrulanır."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="sem_")
        self.db = create_semantic_db(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def scalar(self, sql):
        _, rows = run_report_query(self.db, sql)
        return rows[0][0]

    def test_turkey_month_boundary(self):
        value = self.scalar("""
            SELECT ROUND(SUM(i.quantity*i.unit_price-i.discount_amount),2)
            FROM orders o JOIN order_items i USING(order_id)
            WHERE o.status<>'cancelled'
              AND strftime('%Y-%m', o.order_ts, '+3 hours')='2025-02'
        """)
        self.assertEqual(value, REFERENCE["february_2025_revenue"])

    def test_turkey_year_boundary_and_historical_filters(self):
        revenue = self.scalar("""
            SELECT ROUND(SUM(i.quantity*i.unit_price-i.discount_amount),2)
            FROM orders o JOIN order_items i USING(order_id)
            WHERE o.status<>'cancelled'
              AND strftime('%Y', o.order_ts, '+3 hours')='2025'
        """)
        self.assertEqual(revenue, REFERENCE["revenue_2025"])
        deleted = self.scalar("""
            SELECT ROUND(SUM(i.quantity*i.unit_price-i.discount_amount),2)
            FROM orders o JOIN order_items i USING(order_id)
            JOIN customers c USING(customer_id)
            WHERE o.status<>'cancelled' AND c.is_deleted=1
              AND strftime('%Y', o.order_ts, '+3 hours')='2025'
        """)
        self.assertEqual(deleted, REFERENCE["deleted_customer_revenue_2025"])
        inactive = self.scalar("""
            SELECT ROUND(SUM(i.quantity*i.unit_price-i.discount_amount),2)
            FROM orders o JOIN order_items i USING(order_id)
            JOIN products p USING(product_id)
            WHERE o.status<>'cancelled' AND p.is_active=0
              AND strftime('%Y', o.order_ts, '+3 hours')='2025'
        """)
        self.assertEqual(inactive, REFERENCE["inactive_product_revenue_2025"])

    def test_multiple_refunds_without_row_duplication(self):
        row = run_report_query(self.db, """
            WITH sales AS (
              SELECT i.order_item_id, i.quantity*i.unit_price-i.discount_amount AS amount
              FROM order_items i JOIN orders o USING(order_id)
              WHERE o.status<>'cancelled'
                AND strftime('%Y',o.order_ts,'+3 hours')='2025'
            ), refunds AS (
              SELECT order_item_id, SUM(refund_amount) AS refunded
              FROM returns GROUP BY order_item_id
            )
            SELECT ROUND(SUM(s.amount),2), ROUND(SUM(s.amount)-COALESCE(SUM(r.refunded),0),2)
            FROM sales s LEFT JOIN refunds r USING(order_item_id)
        """)[1][0]
        self.assertEqual(row[0], REFERENCE["revenue_2025"])
        self.assertEqual(row[1], REFERENCE["net_revenue_2025_order_cohort"])

    def test_cross_year_refund_attribution(self):
        cohort = self.scalar("""
            WITH refunds AS (SELECT order_item_id, SUM(refund_amount) refunded
                             FROM returns GROUP BY order_item_id)
            SELECT ROUND(SUM(i.quantity*i.unit_price-i.discount_amount)
                         - COALESCE(SUM(r.refunded),0),2)
            FROM order_items i JOIN orders o USING(order_id)
            LEFT JOIN refunds r ON r.order_item_id=i.order_item_id
            WHERE o.status<>'cancelled'
              AND strftime('%Y',o.order_ts,'+3 hours')='2025'
        """)
        return_date = self.scalar("""
            SELECT ROUND(
              (SELECT SUM(i.quantity*i.unit_price-i.discount_amount)
               FROM order_items i JOIN orders o USING(order_id)
               WHERE o.status<>'cancelled'
                 AND strftime('%Y',o.order_ts,'+3 hours')='2025')
              - (SELECT COALESCE(SUM(refund_amount),0) FROM returns
                 WHERE strftime('%Y',return_date)='2025'), 2)
        """)
        self.assertEqual(cohort, REFERENCE["net_revenue_2025_order_cohort"])
        self.assertEqual(return_date, REFERENCE["net_revenue_2025_return_date"])
        self.assertNotEqual(cohort, return_date)

    def test_recursive_category_hierarchy(self):
        value = self.scalar("""
            WITH RECURSIVE tree(id) AS (
              SELECT category_id FROM categories WHERE name='Elektronik'
              UNION ALL
              SELECT c.category_id FROM categories c JOIN tree t ON c.parent_id=t.id
            )
            SELECT ROUND(SUM(i.quantity*i.unit_price-i.discount_amount),2)
            FROM order_items i JOIN orders o USING(order_id)
            JOIN products p USING(product_id)
            WHERE o.status<>'cancelled' AND p.category_id IN (SELECT id FROM tree)
              AND strftime('%Y',o.order_ts,'+3 hours')='2025'
        """)
        self.assertEqual(value, REFERENCE["electronics_revenue_2025"])

    def test_march_order_count(self):
        value = self.scalar("""
            SELECT COUNT(*) FROM orders
            WHERE strftime('%Y-%m',order_ts,'+3 hours')='2025-03'
        """)
        self.assertEqual(value, REFERENCE["march_2025_orders"])
