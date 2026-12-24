import io
import json
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import NamedTemporaryFile
from unittest.mock import Mock, patch

from ask import run
from kuzey.assistant import ReportingAssistant
from kuzey.schema import build_schema_context

DB = Path(__file__).resolve().parents[1] / "CaseStudy" / "ecommerce_dev.db"
SQL = "SELECT COUNT(*) FROM products WHERE is_active = 1"


class ReportingTests(unittest.TestCase):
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
