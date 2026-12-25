"""SQL sonuçlarını Türkçe sayı biçimiyle Markdown tabloya dönüştürür."""

import math
import re


NULL_LABEL = "NULL"
MONEY_LABEL = re.compile(
    r"(?i)(?:^|_)(?:tl|tutar|ciro|fiyat|ucret|ücret|gelir|gider|"
    r"revenue|amount|price|fee|sales|total)(?:_|$)|_tl$"
)


def _escape_cell(value):
    text = str(value)
    text = text.replace("\\", "\\\\")
    text = text.replace("|", "\\|")
    return text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")


def _is_money_label(label):
    return MONEY_LABEL.search(str(label)) is not None


def _format_number(value, monetary):
    if isinstance(value, bool):
        return "Evet" if value else "Hayır"
    if isinstance(value, int):
        return f"{value:,}".replace(",", ".")
    if not math.isfinite(value):
        return NULL_LABEL
    if monetary:
        rounded = round(value, 2)
        # Kuruşa yuvarlama tutarı sıfırlarsa daha fazla basamak gösteriyorum.
        if math.isclose(value, 0, rel_tol=0, abs_tol=1e-12) or not math.isclose(
                rounded, 0, rel_tol=0, abs_tol=1e-12):
            text = f"{rounded:.2f}"
        else:
            text = f"{value:.10f}".rstrip("0").rstrip(".")
    elif math.isclose(value, round(value), rel_tol=0, abs_tol=1e-12):
        text = f"{int(round(value))}"
    else:
        text = f"{value:.10f}".rstrip("0").rstrip(".")
    whole, dot, fraction = text.partition(".")
    sign = ""
    if whole.startswith("-"):
        sign, whole = "-", whole[1:]
    grouped = f"{int(whole):,}".replace(",", ".")
    return f"{sign}{grouped}{',' + fraction if dot else ''}"


def _format_cell(value, monetary):
    if value is None:
        return NULL_LABEL
    if isinstance(value, (int, float)):
        return _format_number(value, monetary)
    return _escape_cell(value)


def format_result(columns, rows, assumption=None):
    lines = []
    if assumption:
        lines.extend([f"Varsayım: {_escape_cell(assumption)}", ""])
    if not rows:
        lines.append("Sorgu sonucu satır döndürmedi.")
        return "\n".join(lines)

    labels = [_escape_cell(column) for column in columns]
    monetary = [_is_money_label(column) for column in columns]
    lines.append(f"Sorgu sonucu ({len(rows)} satır):")
    lines.append("")
    lines.append("| " + " | ".join(labels) + " |")
    lines.append("| " + " | ".join("---" for _ in labels) + " |")
    for row in rows:
        lines.append("| " + " | ".join(
            _format_cell(value, monetary[index]) for index, value in enumerate(row)
        ) + " |")
    return "\n".join(lines)
