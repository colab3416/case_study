"""Gerçek SQLite verisiyle tek soru, toplu çalışma ve sohbet akışını test eder."""

import io
import json
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import NamedTemporaryFile
from unittest.mock import Mock, patch

from ask import run
from chat_app import text_history
from kuzey.assistant import ReportingAssistant
from kuzey.schema import build_schema_context

DB = Path(__file__).resolve().parents[1] / "CaseStudy" / "ecommerce_dev.db"
SQL = "SELECT COUNT(*) FROM products WHERE is_active = 1"


class ReportingTests(unittest.TestCase):
    def test_chat_followup_uses_previous_question_and_answer(self):
        model = Mock()
        sql = (
            "SELECT p.name, SUM(i.quantity) AS adet FROM order_items i "
            "JOIN products p USING (product_id) JOIN orders o USING (order_id) "
            "WHERE o.status <> 'cancelled' AND strftime('%Y', o.order_ts, '+3 hours') = '2025' "
            "GROUP BY p.product_id ORDER BY adet DESC, p.product_id LIMIT 1"
        )
        question = "En iyi ürünümüz hangisi?"
        followup = "Satış adedine göre, 2025 için."
        clarification = "Ciroya göre mi, satış adedine göre mi?"
        model.complete.side_effect = [
            json.dumps({"answer": clarification}), json.dumps({"sql": sql}),
            "Tarih Kitabı Mini, 1.461 adet.", json.dumps({"answer": clarification}),
        ]
        assistant = ReportingAssistant(DB, model)
        first = assistant.ask(question)
        self.assertIsNone(first["sql"])
        history = text_history([
            {"role": "user", "content": [{"type": "text", "text": question}]},
            {"role": "assistant", "content": first["answer"]},
        ])
        second = assistant.ask(followup, history=history)
        self.assertEqual(second["rows"], [["Tarih Kitabı Mini", 1461]])
        planning = model.complete.call_args_list[1].args[0]
        self.assertEqual([m["content"] for m in planning[1:]], [question, clarification, followup])
        summary = json.loads(model.complete.call_args_list[2].args[0][-1]["content"])
        self.assertEqual(summary["conversation"], history)
        assistant.ask("Yeni oturum")
        self.assertEqual(len(model.complete.call_args.args[0]), 2)

    def test_schema(self):
        context = build_schema_context(DB)
        self.assertIn("orders.customer_id = customers.customer_id", context)
        self.assertIn("unit_price REAL", context)
        self.assertNotIn("email", context)

    def test_repair(self):
        model = Mock()
        model.complete.side_effect = ['{"sql":"SELECT missing_column FROM products"}',
                                      json.dumps({"sql": SQL}), "Satışta 107 ürün var."]
        result = ReportingAssistant(DB, model).ask("Kaç ürün satışta?")
        self.assertEqual(result["rows"], [[107]])
        self.assertEqual(result["sql"], SQL)
        self.assertEqual(model.complete.call_count, 3)

    def test_denied(self):
        model = Mock()
        model.complete.return_value = '{"sql":"SELECT email FROM customers"}'
        result = ReportingAssistant(DB, model).ask("E-postaları ver.")
        self.assertIsNone(result["rows"])
        self.assertIn("erişim", result["answer"])
        model.complete.assert_called_once()

    @patch("ask.ChatModel")
    def test_batch_cannot_overwrite_inputs(self, provider):
        batch = DB.with_name("sample_questions.json")
        for destination in (DB, batch):
            with self.subTest(destination=destination):
                args = Namespace(db=DB, batch=batch, question=None, out=destination, provider=None)
                with self.assertRaisesRegex(ValueError, "--out"):
                    run(args)
        provider.assert_not_called()

    @patch("ask.ChatModel")
    def test_single_and_batch(self, provider):
        model = provider.return_value
        model.complete.side_effect = [json.dumps({"sql": SQL}), "107 ürün satışta."]
        args = Namespace(db=DB, batch=None, question="Kaç ürün satışta?", out=None, provider=None)
        with redirect_stdout(io.StringIO()) as output:
            run(args)
        self.assertIn("107", output.getvalue())
        with NamedTemporaryFile(dir=DB.parent, delete=False) as tmp:
            args.out = Path(tmp.name)
        try:
            args.batch = DB.with_name("sample_questions.json")
            items = json.loads(args.batch.read_text(encoding="utf8"))
            model.complete.side_effect = [json.dumps({"sql": SQL}), "107 ürün satışta."] + [
                '{"answer":"Hangi ölçütü kullanayım?"}'] * (len(items) - 1)
            run(args)
            results = json.loads(args.out.read_text(encoding="utf8"))
            self.assertEqual([r["id"] for r in results], [r["id"] for r in items])
            self.assertEqual(results[0]["rows"], [[107]])
            self.assertIsNone(results[-1]["sql"])
        finally:
            args.out.unlink()
