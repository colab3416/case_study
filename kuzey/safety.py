"""E-postaları placeholder ile maskeler ve toplu çıktı yolunu kontrol eder."""

import math
import re
from pathlib import Path


# Bu desen serbest metin için. E-posta sütununa erişimi SQLite engelliyor.
EMAIL_PLACEHOLDER = "[e-posta gizlendi]"
EMAIL_PATTERN = re.compile(
    r"(?<![\w.+-])[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"
)
MAX_ERROR_DETAIL = 300
MAX_MODEL_EXCERPT = 1000


def contains_email(text: str) -> bool:
    return EMAIL_PATTERN.search(text) is not None


def redact_emails(text: str) -> str:
    return EMAIL_PATTERN.sub(EMAIL_PLACEHOLDER, text)


def safe_value(value):
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return redact_emails(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return redact_emails(bytes(value).decode("utf-8", errors="replace"))
    return redact_emails(str(value))


def safe_rows(rows) -> list[list]:
    return [[safe_value(value) for value in row] for row in rows]


def safe_excerpt(value, limit: int = MAX_MODEL_EXCERPT) -> str:
    text = value if isinstance(value, str) else str(value)
    return redact_emails(text)[:limit]


def safe_error_detail(exc: BaseException, limit: int = MAX_ERROR_DETAIL) -> str:
    text = " ".join(redact_emails(str(exc)).split())
    return text[:limit]


def sanitize_assumption(value: str, limit: int = 500) -> str:
    return " ".join(redact_emails(value).split())[:limit]


def validate_output_path(output: Path, *inputs: Path) -> None:
    resolved = output.resolve()
    for source in inputs:
        if resolved == source.resolve() or (
            output.exists() and source.exists() and output.samefile(source)
        ):
            raise ValueError("--out, girdi dosyalarından farklı bir dosya olmalı.")
