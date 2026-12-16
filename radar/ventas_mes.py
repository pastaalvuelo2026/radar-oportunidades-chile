"""Escenarios y calibración por publicación chilena con unidades verificadas."""
from collections import defaultdict
from datetime import date
from statistics import median
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import re

RATES = (5, 10, 15, 20)
METRIC = "Reseñas de la publicación · últimos 30 días"
SALES = "Unidades netas verificadas · 30 días"


def integer(n):
    return type(n) in (int, float) and n >= 0 and int(n) == n


def scenarios(n):
    if not integer(n) or n == 0:
        return ["no sé"] * len(RATES)
    return [int((Decimal(int(n) * 100) / rate).quantize(1, rounding=ROUND_HALF_UP))
            for rate in RATES]


def complete(row):
    return (len(row) >= 14 and str(row[7]).startswith(("DATE_LIMIT", "COMPLETE"))
            and str(row[13]).startswith("El actor alcanzó el límite de fecha"))


def pairs(rows, category, target, period):
    """Solo unidades documentadas y opiniones completas del mismo mes y oferta."""
    totals, reviews = defaultdict(set), defaultdict(set)
    for r in rows:
        if (len(r) < 14 or not re.fullmatch(r"Mer-MLC[0-9]+", str(r[1]))
                or r[1] == target or r[4:6] != ["Mercado Libre", "CL"]
                or r[10] != period or not integer(r[8]) or not r[12]):
            continue
        if (r[6] == SALES and r[9] == "unidades" and r[13] == f"Verificada · {category}"
                and r[8] > 0 and str(r[12]).startswith("https://")):
            totals[r[1]].add(int(r[8]))
        if r[6] == METRIC and r[9] == "reseñas con texto" and complete(r):
            reviews[r[1]].add(int(r[8]))
    result = {}
    for pid in totals.keys() & reviews.keys():
        if len(totals[pid]) == len(reviews[pid]) == 1:
            result[pid] = (next(iter(reviews[pid])), next(iter(totals[pid])))
    return result


def monthly(evidence, details, history=(), minimum=5):
    result = []
    for r in evidence:
        if len(r) < 14 or r[6] != METRIC or r[4:6] != ["Mercado Libre", "CL"]:
            continue
        pid, n, period = r[1], r[8], r[10]
        detail = details.get(pid.removeprefix("Mer-"))
        if not detail or detail.get("itemId") != pid.removeprefix("Mer-"):
            continue
        start, stop = map(date.fromisoformat, period.split(" a "))
        if (stop - start).days != 29:
            continue
        cat = detail.get("categoryId")
        sample = pairs([*history, *evidence], cat, pid, period) if cat else {}
        rate = estimate = "no sé"
        status = "Faltan ventas netas verificadas de publicaciones comparables."
        if len(sample) >= max(minimum, 5):
            rate = median(reviews / sold for reviews, sold in sample.values())
            if not 0 < rate <= 1:
                status, rate = "Tasa fuera de rango. Revisar atribución y desfase.", "no sé"
            elif not complete(r) or not integer(n) or not n:
                status = "La ventana objetivo es parcial o carece de reseñas útiles."
            else:
                estimate = round(n / rate)
                status = "Estimación exploratoria. Revisar desfase entre compra y reseña."
        version = hashlib.sha256(str(sorted(sample.items())).encode()).hexdigest()[:10]
        result.append([r[0] + "-" + version, pid, period, n,
                       "Completa" if complete(r) else "Parcial",
                       *scenarios(n), len(sample), rate, estimate, status,
                       r[12], cat or "no sé", ", ".join(sorted(sample)) or "Sin pares"])
    return result
