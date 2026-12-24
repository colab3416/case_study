import argparse
import json
import sqlite3
from pathlib import Path

import httpx

from kuzey.assistant import ReportingAssistant
from kuzey.llm import ChatModel, PROVIDERS
from kuzey.safety import safe_error_detail, validate_output_path


BATCH_ITEM_ERROR = "Soru işlenemedi. Lütfen daha sonra tekrar deneyin."


def _validate_batch_items(items):
    """Toplu girdisinin tamamını yürütme ve model çağrısından önce doğrular."""
    if not isinstance(items, list):
        raise ValueError("Toplu soru dosyası bir liste olmalı.")
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"Toplu soru kaydı {index + 1} bir nesne olmalı.")
        if "id" not in item or "question" not in item:
            raise ValueError(f"Toplu soru kaydı {index + 1} id ve question içermeli.")
        if not isinstance(item["question"], str):
            raise ValueError(f"Toplu soru kaydı {index + 1} question metin olmalı.")
    return items


def run(args):
    if args.batch:
        validate_output_path(args.out, args.db, args.batch)
    items = (json.loads(args.batch.read_text(encoding="utf-8-sig")) if args.batch
             else [{"id": "Q1", "question": args.question}])
    if args.batch:
        _validate_batch_items(items)
    model = ChatModel(args.provider)
    results = []
    assistant = ReportingAssistant(args.db, model)
    for item in items:
        question = item["question"]
        try:
            record = assistant.ask(question)
        except (httpx.HTTPError, sqlite3.Error, OSError, ValueError,
                KeyError, RuntimeError, TypeError):
            if not args.batch:
                raise
            # Kullanıcının özgün sorusu korunur; iç hata ayrıntısı sızdırılmaz.
            record = {"question": question, "sql": None, "rows": None,
                      "answer": BATCH_ITEM_ERROR}
        results.append({"id": item["id"], **record})
    if args.batch:
        validate_output_path(args.out, args.db, args.batch)
        args.out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        print(results[0]["answer"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Kuzey Market raporlama asistanı")
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--provider", choices=PROVIDERS, help="LLM_PROVIDER ayarını bu çalıştırma için değiştirir.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--question")
    mode.add_argument("--batch", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if bool(args.batch) != bool(args.out):
        parser.error("--batch ve --out birlikte kullanılmalı.")
    try:
        run(args)
    except (OSError, sqlite3.Error, httpx.HTTPError):
        parser.exit(1, "İstek işlenemedi. Yapılandırmayı ve girdileri denetleyin.\n")
    except ValueError as exc:
        # Yapılandırma/doğrulama hataları açık kalır; beklenmeyen iç ayrıntılar
        # veya yığın izleri kullanıcıya gösterilmez.
        parser.exit(1, f"{safe_error_detail(exc)}\n")
