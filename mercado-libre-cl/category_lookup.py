"""Búsqueda de categorías del sitio chileno mediante la API pública de Mercado Libre."""
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
from urllib.request import urlopen

BASE = "https://api.mercadolibre.com"


def get(path):
    with urlopen(BASE + path, timeout=10) as response:
        return json.load(response)


def normalized(value):
    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def listing_path(nodes):
    parts = []
    for node in nodes:
        name = normalized(node["name"])
        part = "-".join(w for w in name.split() if w not in {"y", "de", "del", "para"})
        if node["id"] == "MLC1071" and node["name"] == "Mascotas":
            part = "animales-mascotas"
        if part:
            parts.append(part)
    return "/".join(parts)


def lookup(name):
    if not isinstance(name, str) or not 2 <= len(name.strip()) <= 100 or "://" in name:
        raise ValueError("Nombre de categoría inválido")
    name = name.strip()
    # El predictor admite consultas públicas. El listado raíz puede exigir autenticación.
    predictions = get("/sites/MLC/domain_discovery/search?" + urlencode({"q": name, "limit": 5}))
    candidates, seen = [], set()
    for row in predictions:
        ident = row.get("category_id") or row.get("id")
        if not isinstance(ident, str) or not re.fullmatch(r"MLC[0-9]+", ident) or ident in seen:
            continue
        seen.add(ident)
        candidates.append((ident, row))
        if len(candidates) == 5:
            break
    if not candidates:
        return []
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(get, "/categories/" + ident) for ident, _ in candidates]
        categories = [future.result() for future in futures]
    options = []
    for (ident, row), category in zip(candidates, categories):
        nodes = category.get("path_from_root") or []
        if not nodes or nodes[-1].get("id") != ident:
            continue
        path = listing_path(nodes)
        if not path:
            continue
        options.append({"id": ident, "name": category.get("name") or row.get("category_name"),
                        "path": " / ".join(n["name"] for n in nodes),
                        "url": "https://listado.mercadolibre.cl/" + path + "?" + urlencode({"categoryId": ident})})
    return options
