"""Ciro, iade ve tarih kurallarının modele doğru aktarılmasını test eder."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from semantic_fixtures import create_semantic_db

from kuzey.assistant import RULES, ReportingAssistant


class SemanticPromptTests(unittest.TestCase):
    def test_gross_revenue_definition_excludes_refunds(self):
        self.assertIn("Brüt ciro", RULES)
        self.assertIn("ASLA iade", RULES)
        self.assertIn("refund_amount", RULES)

    def test_net_revenue_requires_refund_aggregation(self):
        self.assertIn("order_item_id bazında", RULES)
        self.assertIn("LEFT JOIN", RULES)
        self.assertIn("COALESCE", RULES)
        self.assertIn("satış satırını çoğaltmadan", RULES)

    def test_both_metrics_kept_separate(self):
        self.assertIn("ayrı", RULES)
        self.assertIn("sütunlarda", RULES)

    def test_date_filter_discipline(self):
        self.assertIn("her dönem SQL'de ilgili tarih", RULES)
        self.assertIn("Tüm kayıtların istenen yıla ait olduğunu", RULES)
        self.assertIn("datetime(order_ts, '+3 hours')", RULES)
        self.assertIn("return_date", RULES)

    def test_current_state_queries_not_forced_to_period(self):
        self.assertIn("şu anda satışta", RULES)
        self.assertIn("tarih", RULES)
        self.assertIn("ekleme", RULES)

    def test_pre_output_self_check(self):
        self.assertIn("ÇIKTI ÖNCESİ KONTROL", RULES)
        self.assertIn("JOIN'ler", RULES)
        self.assertIn("varsayım SQL ile aynı", RULES)

    def test_order_counts_include_cancelled_by_default(self):
        self.assertIn("Sipariş sayıları", RULES)
        self.assertIn("iptal edilenler dahil tüm durumları", RULES)
        self.assertIn("Ciroya özgü status filtresini", RULES)
        self.assertIn("sipariş sayımına", RULES)


class ScalarGroundingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ground_")
        self.db = create_semantic_db(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_scalar_summary_payload_has_turkish_lira_instruction(self):
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": "SELECT COUNT(*) AS adet FROM orders"}),
            "2 sipariş.",
        ]
        ReportingAssistant(self.db, model).ask("Kaç sipariş?")
        system = model.complete.call_args_list[1].args[0][0]["content"]
        self.assertIn("Türk lirası", system)
        self.assertIn("TL", system)
        self.assertIn("oran ve yüzdeleri", system)
        self.assertIn("para birimiyle etiketleme", system)
        self.assertNotIn("Para birimini tahmin etme", system)

    def test_multi_row_still_deterministic_and_no_extra_call(self):
        model = Mock()
        model.complete.side_effect = [
            json.dumps({"sql": """
                SELECT strftime('%Y-%m', datetime(order_ts,'+3 hours')) AS ay,
                       SUM(quantity*unit_price-discount_amount) AS ciro_tl
                FROM orders JOIN order_items USING(order_id)
                WHERE status <> 'cancelled' GROUP BY ay ORDER BY ay
            """}),
        ]
        result = ReportingAssistant(self.db, model).ask("Aylara göre ciro?")
        self.assertEqual(model.complete.call_count, 1)
        self.assertIn("Sorgu sonucu", result["answer"])
        self.assertNotIn("toplam", result["answer"].lower())
