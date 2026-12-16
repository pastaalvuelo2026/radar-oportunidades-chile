"""Orden de investigación para el piloto. No estima ventas ni autoriza compras."""
import re
from datetime import date, timedelta
from statistics import mean


def variant(title):
    size = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(ml|litros?|l)\b", title, re.I)
    parts = []
    if size:
        liters = float(size[1].replace(",", "."))
        if size[2].lower() == "ml":
            liters /= 1000
        parts.append(f"{liters:g} L".replace(".", ","))
    for pattern, name in [(r"\b(?:inox\w*|acero)\b", "acero"),
                          (r"\bsensor\b", "sensor"), (r"\bnube\b", "nube"),
                          (r"\b1 filtro\b", "1 filtro")]:
        if re.search(pattern, title, re.I):
            parts.append(name)
    return " · ".join(parts) or "no sé"


def count(value):
    return type(value) in (int, float) and value >= 0 and float(value).is_integer()


def units(item):
    return next((item.get(k) for k in ("soldQuantity", "sold_quantity")
                 if count(item.get(k))), None)


def number(value):
    return f"{value:,.0f}".replace(",", ".")


def prioritize(products, observations, listings, details=None):
    """Keep all publication IDs separate even if titles coincide."""
    by_title = {}
    for p in products:
        by_title.setdefault(" ".join(p[4].casefold().split()), []).append(p)
    results = []
    for p in products:
        item, obs = listings[p[0]], observations[p[0]]
        detail = (details or {}).get(obs[2], {})
        sold, reviews, stars = units(item), obs[10], obs[11]
        if detail:
            p[3] = detail["detail_day"]
        if sold is None:
            sold = units(detail)
        if not count(reviews) and count(detail.get("reviewCount")):
            reviews = detail["reviewCount"]
        signal = sold is not None and sold > 0
        feedback = count(reviews) and reviews > 0
        p[5] = variant(p[4])
        peers = [other for other in by_title[" ".join(p[4].casefold().split())]
                 if other[8] != p[8]]
        facts = []
        if item.get("soldText"):
            facts.append(str(item["soldText"]))
        elif sold is not None:
            facts.append(f"{number(sold)} unidades informadas, precisión desconocida")
        else:
            facts.append("Sin cifra de ventas")
        if count(reviews) and reviews != detail.get("reviewCount"):
            facts.append(f"{int(reviews)} reseñas")
        if isinstance(stars, (float, int)):
            facts.append(f"{stars:g}/5".replace(".", ","))
        if "MÁS VENDIDO" in (item.get("labels") or []):
            facts.append("Etiqueta «Más vendido»")
        if count(detail.get("ratingCount")):
            facts.append(f'{number(detail["ratingCount"])} calificaciones')
        if count(detail.get("reviewCount")):
            facts.append(f'{number(detail["reviewCount"])} reseñas en la ficha')
        if len(peers) == 1 and (feedback or signal):
            peer = peers[0]
            facts.append(f"Mismo título en {peer[8]} a $" + number(peer[9]) + ". Identidad probable")
            action = "Cotejar modelo y contenido del paquete antes de comparar precios."
            priority = 1
        elif signal:
            priority = 2
            action = "Verificar el contador en la ficha y repetir la lectura a los 7 días."
        elif feedback and isinstance(stars, (int, float)) and stars < 4:
            priority = 3
            action = f"Buscar problemas repetidos en las {int(reviews)} reseñas antes de proponer mejoras."
        elif feedback:
            priority = 4
            action = "Medir nuevas reseñas de la misma variante en 7 días."
        else:
            priority = 5
            action = ("Verificar antigüedad de la publicación antes de interpretar el cero."
                      if reviews == 0 else "Recuperar el conteo de reseñas y contrastar la variante.")
        if detail.get("reviews") and (signal or feedback):
            action = "Contrastar las reseñas destacadas con las críticas recientes de la misma variante."
            priority = 1
        p[14] = "SEGUIMIENTO" if signal or feedback else "PENDIENTE DE VALIDACIÓN"
        p[15] = ". ".join(facts)
        p[17] = action
        p[18] = (date.fromisoformat(p[3]) + timedelta(days=7)).isoformat() if priority < 5 else ""
        p[19] = {"CANDIDATO": "ENTRAR", "CANDIDATO PRIORITARIO": "ENTRAR",
                 "DESCARTADO": "DESCARTAR"}.get(p[14], "OBSERVAR")
        p.extend([priority, obs[14], "no sé", "NO"])
        # Order the checks, never rank sales across unrelated listings.
        results.append((priority, not bool(detail.get("reviews")), not signal,
                        -(reviews if feedback else 0), p[0]))
    return [r[-1] for r in sorted(results)]


def interest(timeline):
    points = sorted((v["date"], v["value"]) for v in timeline
                    if v.get("date") and not v.get("isPartial") and count(v.get("value")))
    window = points[-90:]
    if len(window) < 90 or any((date.fromisoformat(b[0])-date.fromisoformat(a[0])).days != 1
                               for a, b in zip(window, window[1:])):
        return None
    return dict(start=window[0][0], end=window[-1][0],
                means=[round(mean(x[1] for x in window[i:i+30]), 2) for i in (0, 30, 60)],
                active=[day for day, value in window if value > 0])
