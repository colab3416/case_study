"""Kuzey Market değerlendirme çalıştırıcısı.

Üretim ChatModel ve ReportingAssistant sınıflarını doğrudan kullanır; ayrı bir
SQL üretim hattı oluşturmaz. Model çağrılarını sayar, gecikmeyi monotonic saatle
ölçer ve her soru hatasını diğerlerinden yalıtır.
"""
import argparse
import hashlib
import json
import math
import sqlite3
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
# Doğrudan betik çalıştırmasında da proje kökü içe aktarılabilsin.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import QueryRejected, open_readonly
from evaluation.compare import (
    FAIL,
    NOT_APPLICABLE,
    PASS,
    PENDING_REVIEW,
    compare_rows,
    evaluate_behavior,
)
from kuzey.assistant import ReportingAssistant
from kuzey.llm import ChatModel, PROVIDERS
from kuzey.safety import validate_output_path

QUESTIONS = ROOT / "evaluation" / "questions"
GROUP_FILES = {
    "supplied": "supplied.json",
    "development_diagnostic": "development_diagnostic.json",
    "new_holdout": "new_holdout.json",
    "synthetic_generalization": "synthetic_generalization.json",
}


class CountingModel:
    """Çağrıları sayar ve uygulamanın kullanıcıya sade gösterdiği planlama hatasını izler."""

    def __init__(self, model):
        self._model = model
        self.calls = 0
        self.planning_error = None
        self.provider = getattr(model, "provider", None)
        self.model = getattr(model, "model", None)

    def complete(self, messages, *, json_mode=False):
        self.calls += 1
        try:
            return self._model.complete(messages, json_mode=json_mode)
        except (httpx.HTTPError, OSError) as exc:
            if json_mode:
                self.planning_error = exc
            raise

# Denetlenen hata kategorileri. Raporlara ham istisna metni asla yazılmaz;
# ileti, uygulamanın kendi dizgileri olsa bile koşulsuz olarak atılır:
# sağlayıcı/taşıma hataları uç nokta URL'i veya kimlik bilgisi, veritabanı
# hataları şema/veri ayrıntısı, beklenmeyen istisnalar ise herhangi bir
# içerik taşıyabilir. Bu yüzden her kategori için yalnızca denetimli kategori
# adı ve istisna türü adı kaydedilir.
ERROR_CATEGORIES = (
    (QueryRejected, "query_rejected"),
    (sqlite3.DatabaseError, "database_error"),
    (httpx.HTTPError, "provider_transport_error"),
    (ValueError, "invalid_input"),
    (TypeError, "invalid_input"),
    (OSError, "environment_error"),
)
UNEXPECTED_ERROR_CATEGORY = "unexpected_error"


def classify_error(exc):
    """İstisnayı denetlenen bir kategoriye eşler; tür sırası belirleyicidir."""
    for exc_type, category in ERROR_CATEGORIES:
        if isinstance(exc, exc_type):
            return category
    return UNEXPECTED_ERROR_CATEGORY


def describe_error(exc):
    """Rapora yalnızca kategori ve istisna türü adı yazar; ham metin yazmaz."""
    return f"{classify_error(exc)} ({type(exc).__name__})"


def fingerprint(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_questions(groups):
    items = []
    for group in groups:
        path = QUESTIONS / GROUP_FILES[group]
        for item in json.loads(path.read_text(encoding="utf-8")):
            items.append(item)
    return items


def percentile(values, pct):
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * pct
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return ordered[int(rank)]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (rank - lower)


def verify_references_for_group(items, db_path):
    """Seçilen veritabanının saklı referanslarla uyumlu olduğunu doğrular.

    Her referans SQL salt okunur çalıştırılır; uyuşmazlık varsa değerlendirme
    başlamadan hata verilir. Böylece farklı bir veritabanı sessizce puanlanmaz.
    """
    mismatches = []
    with open_readonly(db_path) as db:
        for item in items:
            sql = item.get("reference_sql")
            expected = item.get("expected_rows")
            if not sql or expected is None:
                continue
            rows = [list(row) for row in db.execute(sql)]
            result = compare_rows(rows, expected, item.get("result_policy"))
            if result["status"] != PASS:
                mismatches.append(f"{item['id']}: {result['reason']}")
    if mismatches:
        raise ValueError(
            "Veritabanı saklı referanslarla uyuşmuyor: " + "; ".join(mismatches[:5]))


def evaluate_item(item, db_path, model):
    started = time.monotonic()
    model.calls = 0
    model.planning_error = None
    record = {
        "id": item["id"],
        "group": item["group"],
        "question": item["question"],
        "expected_behavior": item["expected_behavior"],
        "expected_rows": item.get("expected_rows"),
        "reference_sql": item.get("reference_sql"),
        "sql": None,
        "rows": None,
        "answer": "",
        "strict_result": {"status": NOT_APPLICABLE, "reason": "not a quantitative sql_answer"},
        "behavior": {"structural_status": NOT_APPLICABLE},
        "semantic_review": NOT_APPLICABLE,
        "answer_review": NOT_APPLICABLE,
        "latency_seconds": None,
        "model_calls": 0,
        "error": None,
        "error_category": None,
    }
    try:
        assistant = ReportingAssistant(db_path, model)
        result = assistant.ask(item["question"])
        record.update({
            "sql": result.get("sql"),
            "rows": result.get("rows"),
            "answer": result.get("answer", ""),
        })
        if model.planning_error is not None:
            raise model.planning_error
        if item["expected_behavior"] == "sql_answer":
            expected = item.get("expected_rows")
            if expected is None:
                record["strict_result"] = {
                    "status": PENDING_REVIEW,
                    "reason": "no stored expected rows for this database/reference",
                }
            else:
                record["strict_result"] = compare_rows(
                    result.get("rows"), expected, item.get("result_policy"))
            record["semantic_review"] = PENDING_REVIEW
            record["answer_review"] = PENDING_REVIEW
        else:
            record["behavior"] = evaluate_behavior(item, record)
            record["semantic_review"] = record["behavior"]["semantic_status"]
            record["answer_review"] = record["behavior"]["answer_status"]
    except Exception as exc:  # değerlendirme yalıtımı; sistem çıkışı değil
        record["error"] = describe_error(exc)
        record["error_category"] = classify_error(exc)
        record["strict_result"] = {"status": FAIL, "reason": "question execution error"}
        record["behavior"] = {"structural_status": FAIL, "error": record["error"]}
        record["semantic_review"] = FAIL
        record["answer_review"] = FAIL
    finally:
        record["latency_seconds"] = round(time.monotonic() - started, 6)
        record["model_calls"] = model.calls
    return record


def aggregate(records, groups):
    quantitative = [r for r in records if r["expected_behavior"] == "sql_answer"]
    strict_pass = [r for r in quantitative if r["strict_result"].get("status") == PASS]
    behavioral = [r for r in records if r["expected_behavior"] != "sql_answer"]
    structural_pass = [r for r in behavioral
                       if r["behavior"].get("structural_status") == PASS]
    pending = sum(1 for r in records
                  if PENDING_REVIEW in (r["semantic_review"], r["answer_review"]))
    latencies = [r["latency_seconds"] for r in records if r["latency_seconds"] is not None]

    def ratio(pass_count, total):
        return {"numerator": pass_count, "denominator": total,
                "accuracy": round(pass_count / total, 6) if total else None}

    per_group = {}
    for group in groups:
        group_records = [r for r in records if r["group"] == group]
        group_quant = [r for r in group_records if r["expected_behavior"] == "sql_answer"]
        group_pass = [r for r in group_quant if r["strict_result"].get("status") == PASS]
        group_behavior = [r for r in group_records if r["expected_behavior"] != "sql_answer"]
        group_struct = [r for r in group_behavior
                        if r["behavior"].get("structural_status") == PASS]
        per_group[group] = {
            "questions": len(group_records),
            "strict_quantitative": ratio(len(group_pass), len(group_quant)),
            "structural_behavior": ratio(len(group_struct), len(group_behavior)),
            "pending_manual_review": sum(
                1 for r in group_records
                if PENDING_REVIEW in (r["semantic_review"], r["answer_review"])),
        }

    return {
        "questions_total": len(records),
        "strict_quantitative_accuracy": ratio(len(strict_pass), len(quantitative)),
        "structural_behavior": ratio(len(structural_pass), len(behavioral)),
        "pending_manual_review": pending,
        "latency_seconds": {
            "mean": round(sum(latencies) / len(latencies), 6) if latencies else None,
            "median": round(percentile(latencies, 0.5), 6) if latencies else None,
            "p95": round(percentile(latencies, 0.95), 6) if latencies else None,
        },
        "model_calls_total": sum(r["model_calls"] for r in records),
        "per_group": per_group,
    }


def run(args):
    groups = args.groups or list(GROUP_FILES)
    unknown = [group for group in groups if group not in GROUP_FILES]
    if unknown:
        raise ValueError("Bilinmeyen grup: " + ", ".join(unknown))
    db_path = Path(args.db)
    if not db_path.is_file():
        raise ValueError(f"Veritabanı bulunamadı: {db_path}")
    synthetic_path = Path(args.synthetic_db) if args.synthetic_db else None
    out = Path(args.out)
    protected = [db_path, *(QUESTIONS / name for name in GROUP_FILES.values())]
    if synthetic_path is not None:
        protected.append(synthetic_path)
    validate_output_path(out, *protected)
    if "synthetic_generalization" in groups:
        if synthetic_path is None:
            # Mevcut sentetik fixture'ı geçici dizinde oluştur; sağlanan DB'ye dokunma.
            sys.path.insert(0, str(ROOT / "tests"))
            from semantic_fixtures import create_semantic_db
            temp_dir = tempfile.TemporaryDirectory(prefix="eval_syn_")
            synthetic_path = create_semantic_db(temp_dir.name)
        elif not synthetic_path.is_file():
            raise ValueError(f"Sentetik veritabanı bulunamadı: {synthetic_path}")

    items = load_questions(groups)
    dev_items = [item for item in items if item["group"] != "synthetic_generalization"]
    syn_items = [item for item in items if item["group"] == "synthetic_generalization"]
    if dev_items:
        verify_references_for_group(dev_items, db_path)
    if syn_items:
        verify_references_for_group(syn_items, synthetic_path)

    model = CountingModel(ChatModel(args.provider))
    started = time.monotonic()
    records = []
    for item in items:
        item_db = synthetic_path if item["group"] == "synthetic_generalization" else db_path
        records.append(evaluate_item(item, item_db, model))
    duration = time.monotonic() - started

    report = {
        "run": {
            "id": args.run_id or uuid.uuid4().hex[:12],
            "label": args.label,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "duration_seconds": round(duration, 6),
        },
        "provider": {"name": model.provider, "model": model.model},
        "groups": groups,
        "databases": {
            "development": {"path": str(db_path), "sha256": fingerprint(db_path)},
            "synthetic": (
                {"path": str(synthetic_path), "sha256": fingerprint(synthetic_path)}
                if synthetic_path else None
            ),
        },
        "metrics": aggregate(records, groups),
        "questions": records,
    }
    validate_output_path(out, *protected)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description="Kuzey Market değerlendirme çalıştırıcısı")
    parser.add_argument("--db", required=True, type=Path, help="Geliştirme SQLite veritabanı")
    parser.add_argument("--synthetic-db", type=Path, help="Sentetik fixture; verilmezse geçici oluşturulur")
    parser.add_argument("--groups", nargs="+", choices=sorted(GROUP_FILES),
                        help="Değerlendirilecek gruplar; varsayılan tümü")
    parser.add_argument("--provider", choices=PROVIDERS)
    parser.add_argument("--out", required=True, type=Path, help="Rapor JSON yolu")
    parser.add_argument("--label", help="İsteğe bağlı çalıştırma etiketi")
    parser.add_argument("--run-id", help="İsteğe bağlı çalıştırma kimliği")
    args = parser.parse_args()
    try:
        report = run(args)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps({
        "run_id": report["run"]["id"],
        "questions": report["metrics"]["questions_total"],
        "strict": report["metrics"]["strict_quantitative_accuracy"],
        "structural": report["metrics"]["structural_behavior"],
        "pending_manual_review": report["metrics"]["pending_manual_review"],
        "out": str(args.out),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
