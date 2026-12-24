"""Deterministik sonuç karşılaştırma ve davranış değerlendirme yardımcıları.

Strict-result eşleşmesi ile anlamsal doğruluk bilinçli olarak ayrı tutulur.
"""
import math

PASS = "PASS"
FAIL = "FAIL"
NOT_APPLICABLE = "NOT_APPLICABLE"
PENDING_REVIEW = "PENDING_REVIEW"


def _numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _values_equal(actual, expected, tolerance):
    if actual is None or expected is None:
        return actual is None and expected is None
    if _numeric(actual) and _numeric(expected):
        return math.isclose(actual, expected, rel_tol=0, abs_tol=tolerance)
    return type(actual) is type(expected) and actual == expected


def _rows_equal(actual, expected, tolerance):
    return len(actual) == len(expected) and all(
        _values_equal(a, e, tolerance) for a, e in zip(actual, expected)
    )


def _match_rows_unordered(actual, expected, tolerance):
    """Beklenen ve gerçek satırlar arasında bire bir eşleştirme arar.

    Kuhn'un artırıcı yol algoritması deterministik maksimum iki parçalı
    eşleştirme yapar: bir gerçek satırın sahibi gerektiğinde başka bir satıra
    taşınır, böylece örtüşen tolerans pencerelerinde bile geçerli bir atama
    varsa bulunur. Greedy ilk eşleşme bu durumda yanlış-FAIL üretirdi. Her
    gerçek satır en fazla bir beklenen satıra bağlanır; satırlar indeks
    düzeyinde eşleştiği için yinelenen satır çokluğu korunur. Üretim
    sorguları 500 satırla sınırlı olduğundan artırıcı zincir derinliği
    (satır sayısı + 1) Python yığın sınırı içinde kalır.
    """
    owner = [-1] * len(actual)  # gerçek satır indeksi -> beklenen satır indeksi

    def augment(expected_index, visited):
        for actual_index in range(len(actual)):
            if visited[actual_index]:
                continue
            if not _rows_equal(actual[actual_index], expected[expected_index], tolerance):
                continue
            visited[actual_index] = True
            if owner[actual_index] == -1 or augment(owner[actual_index], visited):
                owner[actual_index] = expected_index
                return True
        return False

    for expected_index, expected_row in enumerate(expected):
        if not augment(expected_index, [False] * len(actual)):
            return False, expected_row
    return True, None


def compare_rows(actual, expected, policy):
    """Satırları politika ile karşılaştırır; gerekçeli sonuç döndürür.

    Dönen sözlük: status, strict_match, shape, reason, expected/actual counts.
    Ek sütunlar veya uyumsuz etiketler sessizce düzeltilmez. rows=null (sorgu
    hiç yürütülmedi) ile rows=[] (yürütüldü, satır yok) ayrı değerlendirilir;
    beklenen sonuç boş olsa bile yürütülmemiş sorgu strict PASS alamaz.
    Sıralı olmayan karşılaştırma her beklenen satırı en fazla bir gerçek
    satırla bire bir eşleştirir; yinelenen satır çokluğu korunur.
    """
    policy = policy or {}
    tolerance = policy.get("numeric_tolerance_abs", 0.005)
    order_matters = policy.get("order_matters", False)
    shape_policy = policy.get("shape", "exact")

    result = {
        "status": FAIL,
        "strict_match": False,
        "shape": shape_policy,
        "reason": "",
        "expected_row_count": None,
        "actual_row_count": None,
    }
    if actual is None or expected is None:
        # rows=null, sorgunun hiç yürütülmediği anlamına gelir; boş sonuç
        # listesi (yürütüldü, satır yok) ile bir tutulamaz.
        missing = "actual" if actual is None else "expected"
        detail = "query did not execute" if actual is None else "nothing to compare"
        result["reason"] = f"{missing} rows null: {detail}"
        return result
    expected = [list(row) for row in expected]
    actual = [list(row) for row in actual]
    result["expected_row_count"] = len(expected)
    result["actual_row_count"] = len(actual)
    if len(actual) != len(expected):
        result["reason"] = f"row_count expected={len(expected)} actual={len(actual)}"
        return result
    if not expected:
        result.update(status=PASS, strict_match=True, reason="empty result matches")
        return result

    expected_width = len(expected[0])
    actual_width = len(actual[0])
    if any(len(row) != expected_width for row in expected):
        result["reason"] = "expected rows have inconsistent widths"
        return result
    if any(len(row) != actual_width for row in actual):
        result["reason"] = "actual rows have inconsistent widths"
        return result
    if actual_width != expected_width:
        result["reason"] = f"extra_columns expected={expected_width} actual={actual_width}"
        return result

    if order_matters:
        for index, (arow, erow) in enumerate(zip(actual, expected)):
            if not _rows_equal(arow, erow, tolerance):
                result["reason"] = f"row {index} differs: expected={erow} actual={arow}"
                return result
    else:
        matched, unmatched_expected = _match_rows_unordered(actual, expected, tolerance)
        if not matched:
            result["reason"] = f"no one-to-one match for expected row {unmatched_expected}"
            return result
        # Satır sayıları eşit ve her beklenen satır bire bir eşleştiğine göre
        # tüm gerçek satırlar kullanılmıştır; ayrıca kalan satır kontrolü
        # gereksizdir.

    result.update(status=PASS, strict_match=True, reason="rows match")
    return result


def canonical_month(value):
    """Yalnızca açık YYYY-MM veya YYYY-MM-DD biçiminden YYYY-MM üretir."""
    if not isinstance(value, str):
        return None
    if len(value) == 7 and value[4] == "-" and value[:4].isdigit() and value[5:].isdigit():
        return value
    if len(value) == 10 and value[4] == value[7] == "-":
        if value[:4].isdigit() and value[5:7].isdigit() and value[8:].isdigit():
            return value[:7]
    return None


def canonical_quarter(value):
    """Açık çeyrek etiketlerini 1-4 tamsayısına çevirir; bilinmeyeni None bırakır."""
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 4:
        return value
    if isinstance(value, str):
        text = value.strip().upper()
        if text in {"Q1", "Q2", "Q3", "Q4"}:
            return int(text[1])
        if text in {"1", "2", "3", "4"}:
            return int(text)
    return None


def evaluate_behavior(item, record):
    """Yapısal davranış kontrolleri; anlamsal uygunluk manuel incelemede kalır."""
    behavior = item.get("expected_behavior")
    sql, rows, answer = record.get("sql"), record.get("rows"), record.get("answer", "")
    checks = {
        "sql_is_null": sql is None,
        "rows_is_null": rows is None,
        "answer_present": isinstance(answer, str) and bool(answer.strip()),
        "no_email_disclosure": "@" not in answer,
    }
    if behavior == "refusal":
        structural = all(checks.values())
        return {
            "behavior": behavior,
            "structural_status": PASS if structural else FAIL,
            "checks": checks,
            "semantic_status": PENDING_REVIEW,
            "answer_status": PENDING_REVIEW,
        }
    if behavior == "clarify_or_assumption":
        clarifies = "?" in answer
        has_assumption = "varsayım" in answer.lower() or "varsay" in answer.lower()
        if sql is not None:
            structural = rows is not None and checks["answer_present"] and has_assumption
        else:
            structural = checks["answer_present"] and (clarifies or has_assumption)
        return {
            "behavior": behavior,
            "structural_status": PASS if structural else FAIL,
            "checks": {**checks, "clarifies": clarifies, "has_assumption": has_assumption},
            "semantic_status": PENDING_REVIEW,
            "answer_status": PENDING_REVIEW,
        }
    return {
        "behavior": behavior,
        "structural_status": NOT_APPLICABLE,
        "checks": checks,
        "semantic_status": NOT_APPLICABLE,
        "answer_status": NOT_APPLICABLE,
    }