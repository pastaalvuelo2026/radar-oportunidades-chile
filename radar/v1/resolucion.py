"""Resolución determinista de consultas, URLs y conceptos v1."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from difflib import SequenceMatcher
import hashlib
import json
import re
import unicodedata
from urllib.parse import parse_qs, unquote, urlsplit


def normalize_name(value: str) -> str:
    """Normaliza texto español para comparaciones exactas, sin inventar alias."""
    value = unicodedata.normalize("NFKD", value.strip().casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def stable_hash(value: object) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def input_hash(query: str, params: dict | None = None) -> str:
    """Hash exacto de entrada; distinto del hash metodológico comparable."""
    return stable_hash({"consulta": query.strip(), "parametros": params or {}})


def method_hash(method: dict) -> str:
    """Hash de fuente/método, deliberadamente sin query ni concepto."""
    return stable_hash(method)


def idempotency_key(actor_id: str, parametros_hash: str, window: str) -> str:
    return stable_hash([actor_id, parametros_hash, window])


@dataclass(frozen=True)
class MarketplaceReference:
    source: str
    country: str
    url: str
    entity_type: str | None
    entity_id_local: str | None
    entity_key: str | None
    title_slug: str | None
    related_ids: dict[str, str]


def parse_marketplace_url(url: str) -> MarketplaceReference:
    """Extrae identidad local de una URL; nunca une IDs entre plataformas."""
    parts = urlsplit(url)
    host = (parts.hostname or "").casefold()
    path = unquote(parts.path)
    query = parse_qs(parts.query)
    if host == "mercadolibre.cl" or host.endswith(".mercadolibre.cl"):
        source, country = "mercadolibre_cl", "CL"
        item_values = query.get("item_id") or query.get("itemId") or []
        item_id = next((v.upper() for v in item_values if re.fullmatch(r"MLC-?\d+", v, re.I)), None)
        if item_id is None:
            # Fichas de catálogo suelen esconder el ID de publicación en
            # pdp_filters=item_id:MLC...; no confundirlo con el catalog ID.
            filters = " ".join(query.get("pdp_filters", []))
            item_match = re.search(r"(?:^|[|, ])item_id\s*:?\s*(MLC-?\d+)", filters, re.I)
            if item_match:
                item_id = item_match.group(1).upper()
        catalog_match = re.search(r"/p/(MLC\d+)", path, re.I)
        catalog_id = catalog_match.group(1).upper() if catalog_match else None
        path_match = re.search(r"/(MLC-?\d+)(?:_|$)", path, re.I)
        if item_id is None and path_match:
            item_id = path_match.group(1).upper()
        if catalog_id:
            entity_type, entity_id = "catalogo", catalog_id
        elif item_id:
            entity_type, entity_id = "publicacion", item_id
        else:
            entity_type, entity_id = None, None
        slug_path = path.split("/p/", 1)[0] if "/p/" in path else path
        slug = next((p for p in reversed(slug_path.split("/")) if p and not p.upper().startswith("MLC")), None)
        related = {}
        if item_id:
            related["item_id"] = item_id
        if catalog_id:
            related["catalog_product_id"] = catalog_id
    elif "falabella" in host:
        source, country = "falabella_cl", "CL"
        sku = next(iter(query.get("sku") or query.get("skuId") or []), None)
        if sku is None:
            match = re.search(r"/(?:product|p)/([^/?]+)", path, re.I)
            sku = match.group(1) if match else None
        entity_type, entity_id = ("publicacion", sku) if sku else (None, None)
        slug = path.rstrip("/").split("/")[-1] if path else None
        related = {"sku": sku} if sku else {}
    else:
        return MarketplaceReference("desconocida", "CL", url, None, None, None, None, {})

    key = f"{source}:{entity_type}:{entity_id}" if entity_type and entity_id else None
    return MarketplaceReference(source, country, url, entity_type, entity_id, key, slug, related)


@dataclass(frozen=True)
class ConceptResolution:
    status: str
    query_normalized: str
    concept: dict | None = None
    candidate: dict | None = None
    similarity: float | None = None
    reason: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def resolve_concept(
    query: str,
    concepts: list[dict],
    *,
    confirmed_concept_id: str | None = None,
    similarity_threshold: float = 0.82,
) -> ConceptResolution:
    """Match exacto automático; los matches parciales esperan confirmación."""
    normalized = normalize_name(query)
    if not normalized:
        return ConceptResolution("unresolved", normalized, reason="consulta_vacia")

    if confirmed_concept_id:
        selected = next((c for c in concepts if str(c.get("concepto_id")) == confirmed_concept_id), None)
        if selected is None:
            return ConceptResolution("unresolved", normalized, reason="concepto_confirmado_inexistente")
        return ConceptResolution("confirmed", normalized, concept=selected, similarity=1.0)

    for concept in concepts:
        names = [concept.get("nombre_normalizado", ""), concept.get("nombre_canonico", "")]
        aliases = concept.get("sinonimos_chilenos", []) or []
        if isinstance(aliases, str):
            try:
                aliases = json.loads(aliases)
            except json.JSONDecodeError:
                aliases = []
        names.extend(a for a in aliases if isinstance(a, str))
        if any(normalize_name(name) == normalized for name in names if name):
            return ConceptResolution("exact", normalized, concept=concept, similarity=1.0)

    scored = []
    for concept in concepts:
        name = concept.get("nombre_normalizado") or concept.get("nombre_canonico") or ""
        if name:
            scored.append((SequenceMatcher(None, normalized, normalize_name(name)).ratio(), concept))
    if scored:
        similarity, candidate = max(scored, key=lambda pair: pair[0])
        if similarity >= similarity_threshold:
            return ConceptResolution(
                "confirmation_required", normalized, candidate=candidate,
                similarity=round(similarity, 4), reason="coincidencia_parcial_no_fusionar_automaticamente",
            )
    return ConceptResolution("new", normalized, reason="concepto_pendiente_mapeo")
