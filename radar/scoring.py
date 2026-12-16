from __future__ import annotations


def score(dimensions: dict[str, float | None], weights: dict[str, int]) -> dict[str, float | None]:
    """Score only evidenced dimensions. Values must be normalized to [0, 1]."""
    evaluated = 0
    points = 0.0
    for key, weight in weights.items():
        value = dimensions.get(key)
        if value is None:
            continue
        if not 0 <= value <= 1:
            raise ValueError(f"La dimensión {key} debe estar entre 0 y 1")
        evaluated += weight
        points += value * weight
    return {
        "points": round(points, 2),
        "max_evaluable": float(evaluated),
        "coverage": round(evaluated / 100, 4),
        "percent_of_evaluable": round(points / evaluated * 100, 2) if evaluated else None,
    }
