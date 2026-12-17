from __future__ import annotations

import copy
import json
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import Mock

from radar.v1.carriles import classify_observation, summarize_direct_demand
from radar.v1.cascada import fallback_reason, reconcile_runs, run_enrichment, run_platform_search
from radar.v1.costos import check_stage_budget, estimate_actor_cost
from radar.v1.delta import calculate_two_snapshot_delta
from radar.v1.orquestador import ActorNotValidated, ResearchOrchestrator, load_actor_registry
from radar.v1.persistencia import PostgresRepository
from radar.v1.resolucion import idempotency_key, parse_marketplace_url, resolve_concept


ROOT = Path(__file__).resolve().parents[1]


def actor_registry(validated=True, with_backup=False):
    actors = [{
        "clave": "MLC", "actor_id": "example/search", "plataforma": "mercadolibre_cl",
        "rol": "principal", "principal_o_respaldo": "principal", "validado": validated,
        "contrato_pasa": validated, "campos_esperados_por_codigo": ["itemId", "title"],
    }]
    if with_backup:
        actors.append({
            "clave": "MLC2", "actor_id": "example/backup", "plataforma": "mercadolibre_cl",
            "rol": "respaldo", "principal_o_respaldo": "respaldo", "validado": validated,
            "contrato_pasa": validated, "campos_esperados_por_codigo": ["itemId", "title"],
        })
    return {"version": "v1", "actores": actors}


class ResolutionTests(unittest.TestCase):
    def setUp(self):
        self.concepts = [{"concepto_id": "c1", "nombre_canonico": "comedero lento para perros", "nombre_normalizado": "comedero lento para perros"}]

    def test_exact_partial_and_new_resolution(self):
        self.assertEqual(resolve_concept("Comedero lento para perros", self.concepts).status, "exact")
        partial = resolve_concept("comedero lento perro", self.concepts)
        self.assertEqual(partial.status, "confirmation_required")
        self.assertEqual(resolve_concept("cepillo dental", self.concepts).status, "new")

    def test_marketplace_url_keeps_platform_ids_separate(self):
        ref = parse_marketplace_url("https://www.mercadolibre.cl/producto/p/MLC2082263725?pdp_filters=item_id%3AMLC2348118716")
        self.assertEqual(ref.source, "mercadolibre_cl")
        self.assertEqual(ref.entity_id_local, "MLC2082263725")
        self.assertEqual(ref.related_ids["item_id"], "MLC2348118716")
        self.assertEqual(ref.related_ids["catalog_product_id"], "MLC2082263725")


class CascadeTests(unittest.TestCase):
    def test_live_unvalidated_registry_blocks_without_runner_call(self):
        runner = Mock()
        registry = copy.deepcopy(load_actor_registry())
        for actor in registry["actores"]:
            actor["validado"] = False
            actor["contrato_pasa"] = False
        result = run_platform_search("mercadolibre_cl", "x", registry=registry, runner=runner)
        self.assertEqual(result.status, "bloqueado")
        runner.assert_not_called()

    def test_validated_actor_runs_through_gate_and_metadata(self):
        registry = actor_registry()
        runner = Mock(return_value={"status": "succeeded", "run_id": "r1", "items": [{"itemId": "MLC1"}]})
        reservations = []
        def reserve(actor, phash, key):
            reservations.append((actor["actor_id"], key))
            return {"created": True}
        result = run_platform_search("mercadolibre_cl", "x", registry=registry, runner=runner,
                                     parametros_hash="p", window="w", reserve_run=reserve)
        self.assertEqual(result.status, "ok")
        self.assertEqual(len(reservations), 1)
        self.assertIn("idempotency_key", runner.call_args.kwargs["run_metadata"])
        bad_contract = actor_registry(validated=True)
        bad_contract["actores"][0]["contrato_pasa"] = False
        blocked_runner = Mock()
        blocked = run_platform_search("mercadolibre_cl", "x", registry=bad_contract, runner=blocked_runner)
        self.assertEqual(blocked.status, "bloqueado")
        blocked_runner.assert_not_called()

    def test_fallback_only_on_usable_error_conditions(self):
        self.assertEqual(fallback_reason({"status": "blocked", "items": []}), "blocked")
        self.assertIsNone(fallback_reason({"status": "succeeded", "items": [{"id": "1"}], "region_coverage": 0.1}))
        self.assertIsNone(fallback_reason({"status": "succeeded", "items": [{"id": "1"}], "items_missing_optional": True}))
        self.assertEqual(fallback_reason({"status": "succeeded", "items": []}), "empty_query_valida")
        sparse = {"status": "succeeded", "required_fields": ["a", "b"], "items": [{}, {}, {}]}
        self.assertEqual(fallback_reason(sparse), "menos_50_por_ciento_campos_en_3_o_mas_items")

    def test_enrichment_prefers_primary_and_does_not_run_backup_after_success(self):
        registry = {"version": "v1", "actores": [
            {"clave": "MetaBackup", "actor_id": "example/meta-backup", "plataforma": "meta_ads",
             "rol": "ads", "principal_o_respaldo": "respaldo", "validado": True, "contrato_pasa": True},
            {"clave": "MetaPrimary", "actor_id": "example/meta-primary", "plataforma": "meta_ads",
             "rol": "ads", "principal_o_respaldo": "principal", "validado": True, "contrato_pasa": True},
        ]}
        runner = Mock(return_value={"status": "succeeded", "run_id": "primary", "items": [{"id": "ad1"}]})
        result = run_enrichment("ads", ["concepto:c1"], registry=registry, runner=runner,
                                parametros_hash="p", window="w", platform="meta_ads")
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.attempts[0].actor_key, "MetaPrimary")
        runner.assert_called_once()

    def test_enrichment_uses_backup_only_after_primary_failure(self):
        registry = {"version": "v1", "actores": [
            {"clave": "MetaBackup", "actor_id": "example/meta-backup", "plataforma": "meta_ads",
             "rol": "ads", "principal_o_respaldo": "respaldo", "validado": True, "contrato_pasa": True},
            {"clave": "MetaPrimary", "actor_id": "example/meta-primary", "plataforma": "meta_ads",
             "rol": "ads", "principal_o_respaldo": "principal", "validado": True, "contrato_pasa": True},
        ]}
        runner = Mock(side_effect=[{"status": "failed", "items": []},
                                   {"status": "succeeded", "run_id": "backup", "items": [{"id": "ad1"}]}])
        result = run_enrichment("ads", ["concepto:c1"], registry=registry, runner=runner,
                                parametros_hash="p", window="w", platform="meta_ads")
        self.assertEqual(result.status, "parcial")
        self.assertEqual([attempt.actor_key for attempt in result.attempts], ["MetaPrimary", "MetaBackup"])
        self.assertEqual(runner.call_count, 2)

    def test_run_reconciliation_zero_one_many(self):
        self.assertEqual(reconcile_runs([])["accion"], "crear")
        self.assertEqual(reconcile_runs([{"run_id": "1"}])["accion"], "reutilizar")
        self.assertEqual(reconcile_runs([{"run_id": "1"}, {"run_id": "2"}])["estado"], "run_ambiguo_pendiente")
        registry = actor_registry()
        runner = Mock(return_value={"status": "succeeded", "run_id": "new", "items": [{"itemId": "MLC1"}]})
        created = run_platform_search("mercadolibre_cl", "x", registry=registry, runner=runner, run_lookup=lambda *_: [])
        self.assertEqual(created.status, "ok")
        runner.reset_mock()
        reused = run_platform_search(
            "mercadolibre_cl", "x", registry=registry, runner=runner,
            run_lookup=lambda *_: [{"run_id": "existing", "items": [{"itemId": "MLC2"}]}],
        )
        self.assertEqual(reused.status, "ok")
        self.assertEqual(reused.items[0]["itemId"], "MLC2")
        runner.assert_not_called()
        paused = run_platform_search(
            "mercadolibre_cl", "x", registry=registry, runner=runner,
            run_lookup=lambda *_: [{"run_id": "1"}, {"run_id": "2"}],
            reserve_run=lambda *_: {"created": True},
        )
        self.assertEqual(paused.status, "run_ambiguo_pendiente")
        runner.assert_not_called()

    def test_duplicate_reservation_never_calls_runner(self):
        runner = Mock(return_value={"status": "succeeded", "run_id": "r1", "items": [{"itemId": "MLC1"}]})
        reserved = set()
        def reserve(_actor, _params, key):
            if key in reserved:
                return {"created": False, "estado": "en_curso"}
            reserved.add(key)
            return {"created": True}
        first = run_platform_search("mercadolibre_cl", "x", registry=actor_registry(), runner=runner,
                                    parametros_hash="p", window="w", reserve_run=reserve)
        self.assertEqual(first.status, "ok")
        duplicate = run_platform_search("mercadolibre_cl", "x", registry=actor_registry(), runner=runner,
                                        parametros_hash="p", window="w", reserve_run=reserve)
        self.assertEqual(duplicate.status, "idempotency_duplicate")
        self.assertEqual(runner.call_count, 1)
        new_window = run_platform_search("mercadolibre_cl", "x", registry=actor_registry(), runner=runner,
                                         parametros_hash="p", window="w2", reserve_run=reserve)
        self.assertEqual(new_window.status, "ok")
        self.assertEqual(runner.call_count, 2)

    def test_enrichment_targets_only_finalist_ids_and_respects_gate(self):
        registry = {"version": "v1", "actores": [{
            "clave": "Reviews", "actor_id": "example/reviews", "plataforma": "mercadolibre_cl",
            "rol": "resenas", "principal_o_respaldo": "enriquecimiento", "validado": True, "contrato_pasa": True,
        }]}
        runner = Mock(return_value={"status": "succeeded", "run_id": "review-run", "items": [{"review_id": "r1"}]})
        result = run_enrichment("resenas", ["MLC1", "MLC2"], registry=registry, runner=runner,
                                parametros_hash="p", window="w", platform="mercadolibre_cl")
        self.assertEqual(result.status, "ok")
        self.assertEqual(runner.call_args.args[1], ["MLC1", "MLC2"])
        registry["actores"][0]["validado"] = False
        blocked = run_enrichment("resenas", ["MLC1"], registry=registry, runner=runner,
                                 parametros_hash="p2", window="w", platform="mercadolibre_cl")
        self.assertEqual(blocked.status, "bloqueado")
        self.assertEqual(runner.call_count, 1)


class CostAndEvidenceTests(unittest.TestCase):
    def test_cost_budget_below_and_above_caps(self):
        actor = {"actor_id": "a", "tarifas_usd": [{"evento": "item", "precio": 0.001}]}
        small = estimate_actor_cost(actor, {"item": 1}, usd_to_clp=1000)
        large = estimate_actor_cost(actor, {"item": 2000}, usd_to_clp=1000)
        cfg = {"presupuesto": {"topes_etapa": {"validacion": 1500}, "tope_barrida_clp": 3000}}
        self.assertTrue(check_stage_budget([small], stage="validacion", config=cfg)["dentro_del_tope"])
        self.assertFalse(check_stage_budget([large], stage="validacion", config=cfg)["dentro_del_tope"])

    def test_direct_and_indirect_lanes_and_aggregate_reviews(self):
        base = {"fuente": "mercadolibre_cl", "metrica": "vendidos_texto", "alcance": "publicacion", "concepto_atribuible": True}
        self.assertTrue(classify_observation(base)["elegible_gate"])
        self.assertEqual(classify_observation({**base, "fuente": "tiktok_organico"})["carril"], "demanda_indirecta")
        aggregate = {"fuente": "mercadolibre_cl", "metrica": "reviews_count", "alcance": "publicacion", "concepto_atribuible": True}
        self.assertFalse(classify_observation(aggregate)["elegible_gate"])
        self.assertEqual(summarize_direct_demand([{**base, "entidad_clave_compuesta": f"item:{i}"} for i in range(10)], minimum_listings=10)["estado"], "presente")

    def test_two_snapshot_delta_and_rejections(self):
        snapshots = [
            {"concepto_id": "c1", "parametros_hash": "p", "metodo_muestreo": "m", "fuente": "google_trends", "metrica": "interest", "periodo_inicio": "2025-01-01", "periodo_fin": "2025-01-14", "fecha_captura": "2025-01-15", "valor": 100},
            {"concepto_id": "c1", "parametros_hash": "p", "metodo_muestreo": "m", "fuente": "google_trends", "metrica": "interest", "periodo_inicio": "2025-02-01", "periodo_fin": "2025-02-14", "fecha_captura": "2025-02-14", "valor": 115},
        ]
        self.assertEqual(calculate_two_snapshot_delta(snapshots)["delta_porcentual"], 15.0)
        self.assertEqual(calculate_two_snapshot_delta(snapshots[:1])["razon"], "sin_segunda_medicion")
        changed = copy.deepcopy(snapshots)
        changed[1]["parametros_hash"] = "different"
        self.assertEqual(calculate_two_snapshot_delta(changed)["razon"], "snapshots_no_comparables")
        self.assertEqual(calculate_two_snapshot_delta(snapshots * 2)["razon"], "series_de_3_o_mas_fuera_de_v1")
        out_of_window = copy.deepcopy(snapshots)
        out_of_window[1]["fecha_captura"] = "2025-02-20"
        self.assertEqual(calculate_two_snapshot_delta(out_of_window)["razon"], "ventana_delta_fuera_de_rango")

    def test_idempotency_key_is_deterministic_and_window_sensitive(self):
        self.assertEqual(idempotency_key("a", "p", "w"), idempotency_key("a", "p", "w"))
        self.assertNotEqual(idempotency_key("a", "p", "w"), idempotency_key("a", "p", "w2"))


class MemoryRepository:
    def __init__(self):
        self.concepts = [{"concepto_id": "c1", "pais": "CL", "nombre_canonico": "comedero lento para perros", "nombre_normalizado": "comedero lento para perros", "sinonimos_chilenos": [], "estado": "activo"}]
        self.snapshots = []
        self.calls = []
        self.reservations = set()

    def list_concepts(self, country): return self.concepts
    def get_or_create_concept(self, canonical, normalized, **kwargs):
        c = {"concepto_id": "c2", "pais": "CL", "nombre_canonico": canonical, "nombre_normalizado": normalized, "sinonimos_chilenos": [], "estado": "pendiente_mapeo"}
        self.concepts.append(c); return c
    def get_or_create_investigation(self, query, ihash, **kwargs):
        return {"investigacion_id": "i1", "consulta_original": query, "tipo_consulta": kwargs["kind"]}
    def link_concept(self, *args, **kwargs): self.calls.append(("link", args, kwargs))
    def recent_snapshot(self, concept_id, **kwargs):
        return next((s for s in reversed(self.snapshots) if s["concepto_id"] == concept_id), None)
    def create_snapshot(self, investigation_id, concept_id, snapshot):
        sid = f"s{len(self.snapshots) + 1}"; self.snapshots.append({**snapshot, "snapshot_id": sid, "concepto_id": concept_id}); return sid
    def reserve_execution(self, **kwargs):
        key = kwargs["key"]
        if key in self.reservations: return {"created": False}
        self.reservations.add(key); return {"created": True, "ejecucion_id": f"e{len(self.reservations)}"}
    def persist_capture(self, **kwargs):
        self.calls.append(("persist", kwargs)); return {"snapshot_id": kwargs["snapshot_id"], "registros_raw": 0, "observaciones": len(kwargs["observations"]), "ejecuciones": {}}


class OrchestratorTests(unittest.TestCase):
    def _quote(self, actor_id, now):
        return {"vigente": True, "consultado_en": now.isoformat(), "version": "mock-v1", "referencia": "fixture",
                "usd_to_clp": 1000, "event_counts": {"item": 1}, "tarifas_usd": [{"evento": "item", "precio": 0.001}]}

    def test_informative_reuses_matching_snapshot_but_tracking_forces_new(self):
        repo = MemoryRepository()
        registry = actor_registry()
        config = json.loads((ROOT / "config_v1.json").read_text())
        orchestrator = ResearchOrchestrator(repo, registry=registry, config=config)
        now = datetime(2025, 2, 15, tzinfo=timezone.utc)
        method = {"period": "90d"}
        comparable = {"fuentes": ["mercadolibre_cl"], "metodo": method, "enrichment": [], "version": "v1"}
        from radar.v1.resolucion import method_hash
        repo.snapshots.append({"concepto_id": "c1", "snapshot_id": "old", "parametros_hash": method_hash(comparable), "fecha_captura": now})
        info = orchestrator.run("comedero lento para perros", now=now, platforms=["mercadolibre_cl"], method=method)
        self.assertEqual(info["estado"], "reutilizada")
        quote = {"example/search": self._quote("example/search", now)}
        def runner(actor, query, run_metadata):
            return {"status": "succeeded", "run_id": "mock-run-001", "items": [{"itemId": "MLC1", "title": "Comedero"}]}
        tracking = orchestrator.run("comedero lento para perros", kind="tracking", now=now,
                                    platforms=["mercadolibre_cl"], method=method, price_quotes=quote, runner=runner)
        self.assertEqual(tracking["estado"], "ok")
        self.assertEqual(len(repo.snapshots), 2)
        self.assertIn("persist", [row[0] for row in repo.calls])

    def test_missing_current_price_quote_stops_before_runner(self):
        repo = MemoryRepository()
        orchestrator = ResearchOrchestrator(repo, registry=actor_registry(), config=json.loads((ROOT / "config_v1.json").read_text()))
        runner = Mock()
        result = orchestrator.run("comedero lento para perros", kind="tracking", platforms=["mercadolibre_cl"], runner=runner,
                                  now=datetime(2025, 2, 15, tzinfo=timezone.utc))
        self.assertEqual(result["estado"], "detenida_presupuesto")
        runner.assert_not_called()

    def test_new_query_creates_pending_mapping_concept(self):
        repo = MemoryRepository()
        orchestrator = ResearchOrchestrator(repo, registry=actor_registry(), config=json.loads((ROOT / "config_v1.json").read_text()))
        result = orchestrator.run("rascador de verduras", kind="tracking", platforms=["mercadolibre_cl"],
                                  now=datetime(2025, 2, 15, tzinfo=timezone.utc))
        self.assertEqual(result["estado"], "detenida_presupuesto")
        created = next(c for c in repo.concepts if c["nombre_normalizado"] == "rascador de verduras")
        self.assertEqual(created["estado"], "pendiente_mapeo")

    def test_orchestrator_search_then_enriches_selected_listing_with_budgeted_quote(self):
        repo = MemoryRepository()
        registry = actor_registry()
        registry["actores"].append({
            "clave": "MLCReviews", "actor_id": "example/reviews", "plataforma": "mercadolibre_cl",
            "rol": "resenas", "principal_o_respaldo": "enriquecimiento", "validado": True, "contrato_pasa": True,
        })
        orchestrator = ResearchOrchestrator(repo, registry=registry, config=json.loads((ROOT / "config_v1.json").read_text()))
        now = datetime(2025, 2, 15, tzinfo=timezone.utc)
        quotes = {
            actor_id: {"vigente": True, "consultado_en": now.isoformat(), "version": "mock-v1",
                       "usd_to_clp": 1000, "event_counts": {"item": 1}, "tarifas_usd": [{"evento": "item", "precio": 0.001}]}
            for actor_id in ("example/search", "example/reviews")
        }
        calls = []
        def runner(actor, target, run_metadata):
            calls.append((actor["rol"], target))
            if actor["rol"] == "resenas":
                return {"status": "succeeded", "run_id": "reviews-run", "items": [{"review_id": "r1"}]}
            return {"status": "succeeded", "run_id": "search-run", "items": [{"itemId": "MLC1", "title": "Comedero lento"}]}
        result = orchestrator.run(
            "comedero lento para perros", kind="tracking", platforms=["mercadolibre_cl"],
            enrichment_requests=[{"role": "resenas", "platform": "mercadolibre_cl", "max_items": 1}],
            price_quotes=quotes, runner=runner, now=now,
        )
        self.assertEqual(result["estado"], "ok")
        self.assertEqual(calls[0][0], "principal")
        self.assertEqual(calls[1], ("resenas", ["MLC1"]))
        persisted = next(row[1] for row in repo.calls if row[0] == "persist")
        self.assertEqual(len(persisted["attempts"]), 2)


class FakeCursor:
    def __init__(self, connection): self.connection = connection; self.last_sql = ""; self.last_params = (); self.description = []
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, sql, params=()):
        self.last_sql, self.last_params = sql, params
        self.connection.statements.append((sql, params))
        if "INSERT INTO radar_v1.snapshots" in sql:
            self.next_row = ("snapshot-1",)
        elif "INSERT INTO radar_v1.ejecuciones_v1" in sql and "RETURNING ejecucion_id" in sql:
            key = params[5]
            if key in self.connection.reserved:
                self.next_row = None
            else:
                self.connection.reserved[key] = "execution-1"
                self.next_row = ("execution-1",)
        elif "SELECT ejecucion_id::text, estado, run_id FROM radar_v1.ejecuciones_v1" in sql:
            self.next_row = (self.connection.reserved[params[0]], "en_curso", None)
        elif "UPDATE radar_v1.ejecuciones_v1 SET" in sql:
            self.next_row = ("execution-1",)
        elif "INSERT INTO radar_v1.registros_raw" in sql:
            self.next_row = ("raw-1",)
        else: self.next_row = None
    def fetchone(self): return self.next_row


class FakeConnection:
    def __init__(self): self.statements = []; self.commits = 0; self.rollbacks = 0; self.closed = False; self.reserved = {}
    def cursor(self): return FakeCursor(self)
    def commit(self): self.commits += 1
    def rollback(self): self.rollbacks += 1
    def close(self): self.closed = True


class PersistenceTests(unittest.TestCase):
    def test_raw_payload_and_observation_are_linked_in_one_capture(self):
        conn = FakeConnection()
        repo = PostgresRepository(database_url="postgresql://mock", connection_factory=lambda _: conn)
        reservation = repo.reserve_execution(snapshot_id="snapshot-1", investigation_id="i1", actor_id="example/search", actor_version="v1", parametros_hash="ph", key="k")
        duplicate = repo.reserve_execution(snapshot_id="snapshot-1", investigation_id="i1", actor_id="example/search", actor_version="v1", parametros_hash="ph", key="k")
        new_key = repo.reserve_execution(snapshot_id="snapshot-1", investigation_id="i1", actor_id="example/search", actor_version="v1", parametros_hash="ph", key="k-new")
        self.assertTrue(reservation["created"])
        self.assertFalse(duplicate["created"])
        self.assertTrue(new_key["created"])
        obs = json.loads((ROOT / "fixtures/marketplace_sample.json").read_text())["items"][0]["observaciones"][0]
        obs["actor_id"] = "example/search"
        obs["actor_version"] = "v1"
        result = repo.persist_capture(
            investigation_id="i1", concept_id="c1",
            snapshot={"parametros_hash": "ph", "metodo_muestreo": "m", "tipo": "tracking", "estado": "ok"},
            snapshot_id="snapshot-1",
            attempts=[{"actor_id": "example/search", "actor_version": "v1", "parametros_hash": "ph", "idempotency_key": "k", "estado": "ok", "run_id": "mock-run-001", "result": {"items": [{"itemId": "MLC1234567890", "url": "https://www.mercadolibre.cl/item"}]}}],
            observations=[obs],
        )
        raw_insert = next(args for sql, args in conn.statements if "INSERT INTO radar_v1.registros_raw" in sql)
        observation_insert = next(args for sql, args in conn.statements if "INSERT INTO radar_v1.observaciones" in sql)
        self.assertEqual(result["registros_raw"], 1)
        self.assertEqual(raw_insert[0], "snapshot-1")
        self.assertEqual(observation_insert[3], "raw-1")
        self.assertEqual(result["observaciones"], 1)
        self.assertEqual(conn.commits, 4)  # dos reservas, consulta duplicada y captura
        self.assertTrue(conn.closed)


if __name__ == "__main__":
    unittest.main()
