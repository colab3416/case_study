"""Faz 4.1 — bağımsız referans SQL doğrulayıcısı.

Model SQL'i veya model çıktısı kullanmaz. Yalnızca evaluation/questions altındaki
reference_sql alanlarını geliştirme veritabanında salt okunur çalıştırır ve
expected_rows ile karşılaştırır.
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import open_readonly
from evaluation.compare import PASS, compare_rows

QUESTIONS = ROOT / "evaluation" / "questions"
DB = ROOT / "CaseStudy" / "ecommerce_dev.db"
SYNTHETIC_GROUP = "synthetic_generalization"


def synthetic_db():
    sys.path.insert(0, str(ROOT / "tests"))
    from semantic_fixtures import create_semantic_db
    temp_dir = tempfile.TemporaryDirectory(prefix="eval_verify_syn_")
    return temp_dir, create_semantic_db(temp_dir.name)


def main():
    failures = []
    total = 0
    syn_db = None
    for path in sorted(QUESTIONS.glob("*.json")):
        for item in json.loads(path.read_text(encoding="utf-8")):
            sql = item.get("reference_sql")
            expected = item.get("expected_rows")
            if not sql or expected is None:
                continue
            total += 1
            if item["group"] == SYNTHETIC_GROUP:
                if syn_db is None:
                    _, syn_db = synthetic_db()
                target = syn_db
            else:
                target = DB
            with open_readonly(target) as db:
                rows = [list(row) for row in db.execute(sql)]
            # Tek karşılaştırıcı: her sorunun onaylı result_policy'si uygulanır.
            result = compare_rows(rows, expected, item.get("result_policy"))
            ok = result["status"] == PASS
            print(f"{item['id']} [{item['group']}]: {'OK' if ok else 'MISMATCH'} "
                  f"rows={len(rows)}")
            if not ok:
                failures.append(item["id"])
                print("  reason:  ", result["reason"])
                print("  expected:", expected)
                print("  actual:  ", rows)
    print(f"\n{total - len(failures)}/{total} reference queries verified")
    if failures:
        print("FAILURES:", ", ".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())