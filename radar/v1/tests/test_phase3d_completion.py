from __future__ import annotations

import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from radar.v1.apify_adapter import AuditedApifyRunner
from radar.v1.cascada import run_enrichment
from radar.v1.costos import enrichment_batches, try_reserve_memory_ledger
from radar.v1.presupuesto import generar_dashboard_presupuesto
from radar.v1.orquestador import ResearchOrchestrator
from radar.v1.persistencia import PostgresRepository
from radar.v1.limites_plan import dashboard_plan_alerts, observe_plan_limit


class AuditRepository:
    def __init__(self):
        self.events = []
        self.inputs = {}
        self.responses = {}

    def record_apify_input(self, key, payload, requested):
        self.events.append(("input", key))
        self.inputs[key] = {"payload": payload, "requested": requested}

    def record_apify_response(self, key, payload, obtained):
        self.events.append(("response", key))
        self.responses[key] = {"payload": payload, "obtained": obtained}

    def mark_reservation_launched(self, reservation_id):
        self.events.append(("launched", reservation_id))

    def mark_reservation_unresolved(self, reservation_id):
        self.events.append(("unresolved", reservation_id))

    def reconcile_reservation(self, reservation_id, **kwargs):
        self.events.append(("reconciled", reservation_id, kwargs))


class RunnerAuditTests(unittest.TestCase):
    def test_input_commits_before_run_and_failed_run_keeps_input(self):
        repo = AuditRepository()
        adapter = Mock()
        adapter.run.side_effect = RuntimeError("provider timeout")
        runner = AuditedApifyRunner(adapter, repo, {"hyperbach": {"max_reviews_por_publicacion": 15,
            "site_pools": "own", "date_from_dias": 90, "timeout_segundos": 300}})
        actor = {"actor_id": "lergassy/mercadolibre-products-scraper", "rol": "principal"}
        with self.assertRaisesRegex(RuntimeError, "provider timeout"):
            runner(actor, "slow feeder", run_metadata={"idempotency_key": "k1", "max_total_charge_usd": 0.25})
        self.assertEqual(repo.events[0], ("input", "k1"))
        self.assertIn("k1", repo.inputs)
        self.assertNotIn("k1", repo.responses)
        self.assertEqual(adapter.run.call_args.args[1]["searchTerms"], ["slow feeder"])

    def test_postgres_input_uses_a_committed_connection_before_provider_call(self):
        state = {"commits": 0, "input": None}
        class Cursor:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def execute(self, sql, params=()): state["input"] = params[0]
            def fetchone(self): return ("exec-1",)
        class Conn:
            def cursor(self): return Cursor()
            def commit(self): state["commits"] += 1
            def rollback(self): pass
            def close(self): pass
        repo = PostgresRepository(database_url="mock", connection_factory=lambda _: Conn())
        adapter = Mock()
        def fail_after_check(*args, **kwargs):
            self.assertEqual(state["commits"], 1)
            self.assertIn('"searchTerms":["slow feeder"]', state["input"])
            raise RuntimeError("network timeout after request")
        adapter.run.side_effect = fail_after_check
        runner = AuditedApifyRunner(adapter, repo, {})
        with self.assertRaisesRegex(RuntimeError, "network timeout"):
            runner({"actor_id": "lergassy/mercadolibre-products-scraper", "rol": "principal"},
                   "slow feeder", run_metadata={"idempotency_key": "k", "max_total_charge_usd": .1})
        self.assertEqual(state["commits"], 1)

    def test_distinct_inputs_are_audited_and_response_follows_run(self):
        repo = AuditRepository()
        adapter = Mock()
        adapter.run.return_value = {"status": "succeeded", "apify_status": "SUCCEEDED", "run_id": "r",
                                    "items": [{"id": "1"}, {"id": "2"}], "actual_cost_usd": 0.03}
        runner = AuditedApifyRunner(adapter, repo, {"hyperbach": {"max_reviews_por_publicacion": 15,
            "site_pools": "own", "date_from_dias": 90, "timeout_segundos": 300}})
        actor = {"actor_id": "lergassy/mercadolibre-products-scraper", "rol": "principal"}
        for key, query in (("one", "slow feeder"), ("two", "dog feeder")):
            runner(actor, query, run_metadata={"idempotency_key": key, "max_total_charge_usd": 0.25})
        self.assertNotEqual(repo.inputs["one"]["payload"], repo.inputs["two"]["payload"])
        self.assertEqual(repo.events[0], ("input", "one"))
        self.assertEqual(repo.events[1], ("response", "one"))
        self.assertEqual(repo.responses["two"]["payload"]["status"], "SUCCEEDED")
        self.assertEqual(repo.responses["two"]["obtained"], 2)

    def test_orchestrator_runner_passes_hyperbach_config_to_adapter(self):
        repo = AuditRepository()
        adapter = Mock()
        adapter.run.return_value = {"status": "succeeded", "apify_status": "SUCCEEDED", "run_id": "r",
                                    "items": [], "actual_cost_usd": 0.01}
        config = {"hyperbach": {"max_reviews_por_publicacion": 15, "site_pools": "own",
                                 "date_from_dias": 90, "timeout_segundos": 300}}
        orchestrator = ResearchOrchestrator(repo, registry={"version": "v1", "actores": []}, config=config)
        runner = orchestrator.make_apify_runner(adapter)
        actor = {"actor_id": "hyperbach/mercadolibre-reviews-scraper", "rol": "resenas"}
        urls = [f"https://articulo.mercadolibre.cl/MLC-{n}-producto" for n in range(1, 7)]
        runner(actor, urls, run_metadata={"idempotency_key": "reviews", "max_total_charge_usd": 0.1})
        sent = adapter.run.call_args.args[1]
        self.assertEqual(sent["maxReviewsPerProduct"], 15)
        self.assertEqual(sent["sitePools"], "own")
        self.assertEqual(sent["dateFrom"], (datetime.now(timezone.utc).date() - timedelta(days=90)).isoformat())
        self.assertEqual(sent["maxItems"], 96)
        self.assertEqual(len(sent["productUrls"]), 6)
        runner(actor, [urls[0]], run_metadata={"idempotency_key": "reviews-one", "max_total_charge_usd": 0.1})
        self.assertEqual(adapter.run.call_args.args[1]["productUrls"], [urls[0]])
        self.assertEqual(adapter.run.call_args.args[1]["maxReviewsPerProduct"], 15)

    def test_runner_captures_actor_plan_warning_and_persists_detection(self):
        repo = AuditRepository()
        adapter = Mock()
        warning = "Apify Free plan returns half the data, at most 10 rows per search."
        adapter.run.return_value = {"status": "succeeded", "apify_status": "SUCCEEDED", "run_id": "limited-run",
            "items": [{"itemId": str(i)} for i in range(10)], "raw_items": [{"type": "notice", "notice": warning}],
            "actual_cost_usd": 0.025, "charged_event_counts": {"product": 10}}
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "actores.json"
            registry.write_text(json.dumps({"version": "v1", "actores": []}), encoding="utf-8")
            runner = AuditedApifyRunner(adapter, repo, {}, plan_registry_path=registry)
            runner({"actor_id": "lergassy/mercadolibre-products-scraper", "rol": "principal"}, "comedero lento",
                   run_metadata={"idempotency_key": "limited", "max_total_charge_usd": 0.2,
                                 "results_limit": 50})
            response = repo.responses["limited"]["payload"]
            self.assertEqual(response["advertencia_plan"], warning)
            self.assertEqual(response["limite_plan_detectado"], 10)
            self.assertEqual(json.loads(registry.read_text())["limite_plan_observado"]["lergassy/mercadolibre-products-scraper"]["limite_filas_por_busqueda"], 10)


class BatchAndReservationTests(unittest.TestCase):
    def test_hyperbach_batches_six_urls_at_fifteen_reviews(self):
        batches = enrichment_batches([str(i) for i in range(12)], role="resenas", reviews_per_target=15)
        self.assertEqual([len(x) for x in batches], [6, 6])

    def test_two_concurrent_reservations_do_not_exceed_cap(self):
        ledger = {}
        results = []
        def reserve(name):
            results.append(try_reserve_memory_ledger(ledger, reservation_id=name, amount_usd=0.7, cap_usd=1.0))
        threads = [threading.Thread(target=reserve, args=(str(i),)) for i in range(2)]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertEqual(sorted(results), [False, True])
        self.assertLessEqual(sum(ledger.values()), 1.0)

    def test_postgres_reservation_uses_transaction_lock_and_checks_shared_balance(self):
        state = {"rows": [], "lock": threading.Lock()}
        class Cursor:
            def __init__(self, conn): self.conn=conn; self.row=None; self.rowcount=0
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def execute(self, sql, params=()):
                if "pg_advisory_xact_lock" in sql:
                    state["lock"].acquire()
                elif "SELECT count(*) FROM radar_v1.reservas_presupuesto WHERE estado='pendiente_conciliacion'" in sql:
                    self.row=(0,)
                elif "SELECT count(*) FROM radar_v1.ejecuciones_v1 WHERE estado='ok'" in sql:
                    self.row=(0,)
                elif "sum(monto_estimado_usd)" in sql:
                    actor = params[-1] if len(params) > 1 else None
                    if "concepto_id=%s" in sql:
                        total=sum(amount for _id,concept,amount in state["rows"] if concept==actor)
                    elif "actor_id=%s" in sql:
                        total=sum(amount for _id,concept,amount in state["rows"] if _id==actor)
                    else: total=sum(amount for _,_,amount in state["rows"])
                    fx=next((float(x) for x in params if isinstance(x,(int,float))),1.0)
                    self.row=(total*fx,)
                elif "SELECT coalesce(sum" in sql:
                    self.row=(0,)
                elif "INSERT INTO radar_v1.reservas_presupuesto" in sql:
                    actor_id, concept_id, _actor, amount, _fx = params
                    state["rows"].append((actor_id,concept_id,float(amount)))
                    self.row=(f"res-{len(state['rows'])}",)
                else:
                    self.row=(0,)
            def fetchone(self): return self.row
        class Conn:
            def cursor(self): return Cursor(self)
            def commit(self):
                if state["lock"].locked(): state["lock"].release()
            def rollback(self):
                if state["lock"].locked(): state["lock"].release()
            def close(self): pass
        repo=PostgresRepository(database_url="mock",connection_factory=lambda _: Conn())
        results=[]
        def reserve(actor):
            results.append(repo.reserve_budget(actor_id=actor,concept_id="c1",estimate_usd=0.7,fx=1,
                                               global_cap_usd=1.0,concept_cap_clp=100,actor_cap_clp=100,sweep_cap_clp=100))
        workers=[threading.Thread(target=reserve,args=(f"a{i}",)) for i in range(2)]
        for worker in workers: worker.start()
        for worker in workers: worker.join()
        self.assertEqual(sum(bool(item.get("created")) for item in results),1)
        self.assertLessEqual(sum(row[2] for row in state["rows"]),1.0)

    def test_partial_enrichment_records_explicit_pending_reason(self):
        registry = {"actores": [{"clave": "R", "actor_id": "example/reviews", "plataforma": "mercadolibre_cl",
                                  "rol": "resenas", "principal_o_respaldo": "enriquecimiento",
                                  "validado": True, "contrato_pasa": True}]}
        calls, pending = [], []
        def runner(actor, targets, run_metadata):
            calls.append(targets)
            return {"status": "succeeded", "run_id": "r", "items": [{"record_type": "product"}]}
        def reserve(actor, phash, key):
            if not calls: return {"created": True, "max_total_charge_usd": 0.1}
            return {"created": False, "razon": "presupuesto_insuficiente"}
        result = run_enrichment("resenas", [str(x) for x in range(12)], registry=registry,
                                runner=runner, parametros_hash="p", window="w", platform="mercadolibre_cl",
                                reserve_run=reserve, pending_target=lambda target, reason: pending.append((target, reason)))
        self.assertEqual(len(calls[0]), 6)
        self.assertEqual(result.enriquecimiento_parcial, {"completadas": 6, "total": 12, "pendientes": 6})
        self.assertTrue(all(reason == "presupuesto_insuficiente" for _, reason in pending))

    def test_pending_enrichment_insert_is_idempotent(self):
        statements=[]
        class Cursor:
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def execute(self,sql,params=()): statements.append(sql)
            def fetchone(self): return ("pending-1",)
        class Conn:
            def cursor(self): return Cursor()
            def commit(self): pass
            def rollback(self): pass
            def close(self): pass
        repo=PostgresRepository(database_url="mock",connection_factory=lambda _:Conn())
        kwargs={"investigation_id":"i","concept_id":"c","entity_key":"MLC:item:1","kind":"resenas","reason":"presupuesto_insuficiente"}
        repo.record_pending_enrichment(**kwargs); repo.record_pending_enrichment(**kwargs)
        self.assertEqual(len(statements),2)
        self.assertTrue(all("ON CONFLICT (investigacion_id,concepto_id,entidad_clave_compuesta,tipo_enriquecimiento) WHERE resuelto_en IS NULL DO NOTHING" in sql for sql in statements))

    def test_reuse_inserts_origin_reference_and_one_actor_decision(self):
        statements=[]
        columns="observacion_id investigacion_id concepto_id fuente pais site_context entidad_tipo entidad_id_local entidad_clave_compuesta metrica valor_original valor_normalizado unidad periodo_inicio periodo_fin alcance alcance_senal confianza_vinculo confianza_senal geografia_ventas actor_id actor_version run_id url capturado_en".split()
        row=("obs-source","i-old","c1","mercadolibre_cl","CL","MLC","publicacion","MLC1","MLC:item:1","precio","1000","1000","CLP",None,None,"publicacion","producto",1.0,None,"desconocida","actor/a","1","run-1","https://ml.cl/1",datetime(2026,12,16,tzinfo=timezone.utc))
        class Cursor:
            description=[]
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def execute(self,sql,params=()):
                statements.append((sql,params)); self.sql=sql
                if "INSERT INTO radar_v1.snapshots" in sql: self.one=("snap-new",)
                elif "SELECT observacion_id::text" in sql:
                    self.description=[SimpleNamespace(name=name) for name in columns]; self.rows=[row]
                else: self.one=None
            def fetchone(self): return getattr(self,"one",None)
            def fetchall(self): return getattr(self,"rows",[])
        class Conn:
            def cursor(self): return Cursor()
            def commit(self): pass
            def rollback(self): pass
            def close(self): pass
        repo=PostgresRepository(database_url="mock",connection_factory=lambda _:Conn())
        result=repo.reuse_snapshot(origin_snapshot_id="snap-old",investigation_id="i-new",concept_id="c1",
                                   snapshot={"parametros_hash":"p","metodo_muestreo":"m","tipo":"validacion"})
        observation_insert=next((sql,params) for sql,params in statements if "INSERT INTO radar_v1.observaciones" in sql)
        self.assertIn("reutilizado,observacion_origen_id", observation_insert[0])
        self.assertEqual(observation_insert[1][-1],"obs-source")
        self.assertEqual(sum("INSERT INTO radar_v1.decisiones_reutilizacion" in sql for sql,_ in statements),1)
        self.assertEqual(result["observaciones"],1)


class DashboardTests(unittest.TestCase):
    def test_dashboard_contains_budget_reuse_reservations_and_fx_breakdown(self):
        class Repo:
            def budget_dashboard_data(self, **kwargs):
                return {"monthly": [{"gasto_usd": 2.0, "gasto_real_usd": 1.5, "gasto_aproximado_usd": 0.5}],
                        "concepts": [{"concepto_id": "c1", "gasto_usd": 2.0}],
                        "actors": [{"actor_id": "example", "gasto_usd": 2.0}],
                        "reuse": [{"porcentaje_llamadas_evitadas": 40.0,
                                   "porcentaje_filas_reutilizadas": 60.0,
                                   "costo_evitado_estimado_usd": 0.3}],
                        "pending": {"total_pendientes": 2, "pendientes_conciliacion": 2, "en_curso": 0,
                                    "usd_retenido_pendiente": 0.7},
                        "no_cost": 1, "backfill_usd": 0.5, "overrides": []}
        now = datetime(2026, 12, 17, tzinfo=timezone.utc)
        config = {"presupuesto": {"tipo_cambio_clp_usd": 900, "niveles": {"global_mensual_usd": 100}}}
        with tempfile.TemporaryDirectory() as tmp:
            dashboard = generar_dashboard_presupuesto(Repo(), config=config, now=now, output_dir=tmp)
            self.assertTrue(Path(dashboard["archivo"]).exists())
            self.assertEqual(dashboard["gasto_mes_usd"], 2.0)
            self.assertEqual(dashboard["gasto_real_usd"], 1.5)
            self.assertEqual(dashboard["gasto_aproximado_usd"], 0.5)
            self.assertEqual(dashboard["tasa_reutilizacion"]["porcentaje_llamadas_evitadas"], 40.0)
            self.assertEqual(dashboard["tasa_reutilizacion"]["porcentaje_filas_reutilizadas"], 60.0)
            self.assertEqual(dashboard["reservas_pendientes"]["total"], 2)
            self.assertEqual(json.loads(Path(dashboard["archivo"]).read_text())["backfill_fx_aproximado"], True)

    def test_dashboard_includes_known_apify_plan_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "actores.json"
            registry.write_text(json.dumps({"limite_plan_observado": {
                "lergassy/mercadolibre-products-scraper": {
                    "limite_filas_por_busqueda": 10,
                    "detectado_en": "2026-12-17",
                    "ultima_corrida": {"results_limit_solicitado": 50, "resultados_obtenidos": 10},
                    "cambio_plan_detectado": False,
                }
            }}))
            class Repo:
                def budget_dashboard_data(self, **kwargs): return {}
            dashboard = generar_dashboard_presupuesto(
                Repo(), config={"presupuesto": {"niveles": {"global_mensual_usd": 100}}},
                now=datetime(2026, 12, 17, tzinfo=timezone.utc), actores_path=registry)
            alert = dashboard["alertas_plan_apify"][0]
            self.assertEqual(alert["tipo"], "limite_plan_detectado")
            self.assertEqual(alert["limite_filas"], 10)
            self.assertEqual(alert["results_limit_solicitado_ultima_corrida"], 50)


class PlanLimitDetectionTests(unittest.TestCase):
    def _registry(self, path: Path):
        path.write_text(json.dumps({"version": "v1", "actores": []}), encoding="utf-8")

    def test_explicit_free_plan_warning_records_initial_limit_and_dashboard_alert(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "actores.json"
            self._registry(path)
            warning = "Apify Free plan returns half the data, at most 10 rows per search."
            alert = observe_plan_limit(actor_id="lergassy/actor", requested=50, obtained=10,
                response={"actorNotice": warning, "run_id": "run-1"}, registry_path=path,
                detected_at=datetime(2026, 12, 17, tzinfo=timezone.utc))
            self.assertEqual(alert["tipo"], "limite_plan_detectado")
            self.assertEqual(alert["limite_filas"], 10)
            self.assertEqual(dashboard_plan_alerts(path)[0]["limite_filas"], 10)

    def test_up_to_plan_warning_extracts_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "actores.json"
            self._registry(path)
            warning = "Apify Free plan returns half the data, up to 10 rows per search."
            alert = observe_plan_limit(actor_id="lergassy/actor", requested=50, obtained=10,
                response={"error_message": warning, "run_id": "run-up-to"}, registry_path=path,
                detected_at=datetime(2026, 12, 17, tzinfo=timezone.utc))
            self.assertEqual(alert["limite_filas"], 10)
            self.assertEqual(alert["tipo"], "limite_plan_detectado")

    def test_higher_result_than_known_limit_alerts_plan_change_without_changing_n(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "actores.json"
            path.write_text(json.dumps({"n_efectivo_minimo": {"valor": None},
                "limite_plan_observado": {"lergassy/actor": {
                    "limite_filas_por_busqueda": 10, "detectado_en": "2026-12-17",
                    "evidencia_run_ids": ["run-old"], "cambio_plan_detectado": False}}}), encoding="utf-8")
            alert = observe_plan_limit(actor_id="lergassy/actor", requested=50, obtained=50,
                response={"run_id": "run-new"}, registry_path=path,
                detected_at=datetime(2027, 1, 2, tzinfo=timezone.utc))
            state = json.loads(path.read_text())
            self.assertEqual(alert["tipo"], "cambio_plan_detectado")
            self.assertEqual(alert["limite_anterior"], 10)
            self.assertEqual(alert["limite_filas"], 50)
            self.assertIsNone(state["n_efectivo_minimo"]["valor"])
            self.assertEqual(dashboard_plan_alerts(path)[0]["tipo"], "cambio_plan_detectado")

    def test_unexplained_one_off_short_result_is_not_classified_as_plan_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "actores.json"
            self._registry(path)
            alert = observe_plan_limit(actor_id="actor/a", requested=50, obtained=10,
                response={"run_id": "run-1"}, registry_path=path, history=[])
            self.assertIsNone(alert)

    def test_repeated_short_results_without_warning_detect_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "actores.json"
            self._registry(path)
            alert = observe_plan_limit(actor_id="actor/a", requested=50, obtained=10,
                response={"run_id": "run-2"}, registry_path=path,
                history=[{"requested": 50, "obtained": 10}])
            self.assertEqual(alert["limite_filas"], 10)


if __name__ == "__main__":
    unittest.main()
