"""Cliente HTTP pequeño para Actor runs de Apify (solo v1)."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any
from pathlib import Path


class ApifyError(RuntimeError):
    """Fallo HTTP/ejecución de Apify, sin credenciales en el mensaje."""


class ApifyAdapter:
    def __init__(self, token: str | None = None, *, timeout: int = 60, poll_interval: float = 2.0):
        self.token = token or os.environ.get("APIFY_TOKEN")
        if not self.token:
            raise ApifyError("Falta APIFY_TOKEN")
        self.timeout = timeout
        self.poll_interval = poll_interval

    def _request(self, method: str, path: str, *, query: dict | None = None,
                 body: dict | None = None, timeout: int | None = None) -> Any:
        url = "https://api.apify.com" + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        headers = {"Accept": "application/json", "Authorization": f"Bearer {self.token}"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False).encode()
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as response:
                raw = response.read()
                if not raw:
                    return {}
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # No URL or request headers: those can contain user identifiers.
            raise ApifyError(f"Apify devolvió HTTP {exc.code} en {path.split('?')[0]}") from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ApifyError(f"Fallo de conexión/respuesta Apify ({type(exc).__name__})") from None

    def run(self, actor_id: str, actor_input: dict, *, max_items: int,
            max_total_charge_usd: float, timeout_secs: int = 300) -> dict[str, Any]:
        """Inicia un run con límites explícitos, espera, obtiene dataset y costo real."""
        if max_items < 1 or max_total_charge_usd <= 0:
            raise ValueError("El run debe tener max_items y tope de cobro positivos")
        encoded = urllib.parse.quote(actor_id, safe="")
        query = {"waitForFinish": 60, "maxItems": max_items,
                 "maxTotalChargeUsd": f"{max_total_charge_usd:.6f}",
                 "memory": 512, "timeout": timeout_secs, "build": "latest"}
        initial = self._request("POST", f"/v2/acts/{encoded}/runs", query=query, body=actor_input)
        run = initial.get("data") or initial
        run_id = run.get("id")
        if not run_id:
            raise ApifyError("Apify no devolvió id de run; revisar ejecución desde consola antes de reintentar")
        state = run.get("status", "")
        deadline = time.monotonic() + timeout_secs + 30
        while state in {"READY", "RUNNING", "TIMING-OUT", "TIMING_OUT"} and time.monotonic() < deadline:
            time.sleep(self.poll_interval)
            current = self._request("GET", f"/v2/actor-runs/{urllib.parse.quote(run_id, safe='')}", query={"waitForFinish": 0})
            run = current.get("data") or current
            state = run.get("status", "")
        storage = run.get("storageIds") or {}
        dataset_id = storage.get("defaultDatasetId") or run.get("defaultDatasetId")
        items: list[dict] = []
        if dataset_id:
            page = self._request("GET", f"/v2/datasets/{urllib.parse.quote(dataset_id, safe='')}/items",
                                 query={"clean": "true", "format": "json", "limit": max_items})
            if isinstance(page, list):
                raw_items = page
            elif isinstance(page, dict):
                raw_items = page.get("items") or []
            else:
                raw_items = []
        else:
            raw_items = []
        items = [row for row in raw_items if isinstance(row, dict)
                 and str(row.get("type", "")).lower() not in {"notice", "error"}]
        # Apify exposes usageTotalUsd on the authenticated run object, including
        # pay-per-event charges for the run owner.
        if state in {"SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT", "TIMED_OUT"}:
            # Apify documents usage totals as eventually consistent after run end.
            time.sleep(10)
        detail = self._request("GET", f"/v2/actor-runs/{urllib.parse.quote(run_id, safe='')}")
        run = detail.get("data") or detail
        actual_usd = run.get("usageTotalUsd")
        return {"status": str(run.get("status", state)).lower(), "run_id": run_id,
                "dataset_id": dataset_id, "items": items, "raw_items": raw_items,
                "actor_version": run.get("buildId") or run.get("buildNumber"),
                "started_at": run.get("startedAt"), "finished_at": run.get("finishedAt"),
                "actual_cost_usd": float(actual_usd) if actual_usd is not None else None,
                "charged_event_counts": run.get("chargedEventCounts") or {},
                "event_usage": run.get("eventUsage") or {},
                "error_message": run.get("statusMessage") or run.get("meta", {}).get("origin"),
                "result_limit": max_items, "apify_status": run.get("status")}


class AuditedApifyRunner:
    """Callable bridge used by ``ResearchOrchestrator`` after the actor gate.

    It builds the actor input from v1 config, commits that input through the
    repository before making the provider request, then records response
    metadata separately. If the provider raises, the pre-run audit remains.
    """

    def __init__(self, adapter: ApifyAdapter, repository, config: dict,
                 plan_registry_path: str | Path | None = None):
        self.adapter = adapter
        self.repository = repository
        self.config = config
        self.plan_registry_path = plan_registry_path or Path(__file__).with_name("actores.json")

    def __call__(self, actor: dict, target: Any, *, run_metadata: dict | None = None) -> dict:
        from .validacion import actor_input

        metadata = run_metadata or {}
        actor_id = actor["actor_id"]
        role = actor.get("rol")
        urls = list(target) if role == "resenas" and isinstance(target, (list, tuple)) else None
        hyper = self.config.get("hyperbach", {})
        review_limit = int(hyper.get("max_reviews_por_publicacion", 15))
        actor_payload = actor_input(
            actor_id, str(target) if not urls else "", max_items=int(metadata.get("max_items", 50)),
            target_urls=urls, max_reviews_per_product=review_limit,
            date_from_days=int(hyper.get("date_from_dias", 90)),
            site_pools=str(hyper.get("site_pools", "own")),
        )
        requested = int(actor_payload.get("maxItems", metadata.get("max_items", 50)))
        key = metadata.get("idempotency_key")
        if not key:
            raise ValueError("La ejecución v1 requiere idempotency_key antes del run")
        self.repository.record_apify_input(key, actor_payload, requested)
        ceiling = float(metadata.get("max_total_charge_usd") or 0)
        if ceiling <= 0:
            raise ValueError("La ejecución v1 requiere cotización y max_total_charge_usd antes del run")
        reservation_id = metadata.get("reserva_id")
        if reservation_id:
            self.repository.mark_reservation_launched(reservation_id)
        try:
            response = self.adapter.run(actor_id, actor_payload, max_items=requested,
                                        max_total_charge_usd=ceiling,
                                        timeout_secs=int(hyper.get("timeout_segundos", 300)))
        except Exception:
            # Do not clear the committed input: it is required to diagnose an
            # unknown/failed run and the reservation must be reconciled.
            if reservation_id:
                self.repository.mark_reservation_unresolved(reservation_id)
            raise
        safe_response = {key: value for key, value in response.items() if key not in {"items", "raw_items"}}
        safe_response["status"] = response.get("apify_status") or response.get("status")
        from .limites_plan import extract_plan_warning, observe_plan_limit
        warning, explicit_limit = extract_plan_warning(response)
        requested_limit = int(metadata.get("results_limit") or metadata.get("max_items") or requested)
        history_loader = getattr(self.repository, "recent_actor_result_counts", None)
        history = history_loader(actor_id, limit=5) if callable(history_loader) else []
        plan_alert = observe_plan_limit(
            actor_id=actor_id, requested=requested_limit,
            obtained=len(response.get("items") or []), response=response,
            registry_path=self.plan_registry_path, history=history,
        )
        if warning:
            safe_response["advertencia_plan"] = warning
        if plan_alert:
            safe_response["limite_plan_detectado"] = plan_alert["limite_filas"]
            safe_response["alerta_plan"] = plan_alert
        self.repository.record_apify_response(key, safe_response, len(response.get("items") or []))
        if reservation_id:
            actual = response.get("actual_cost_usd")
            fx = float(metadata.get("usd_to_clp") or self.config.get("presupuesto", {}).get("tipo_cambio_clp_usd", 900))
            self.repository.reconcile_reservation(reservation_id, actual_usd=actual, fx=fx,
                                                  run_id=response.get("run_id"))
        return response
