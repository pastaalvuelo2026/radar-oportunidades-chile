import os
import unittest
import urllib.error
from unittest.mock import MagicMock, Mock, patch

from radar.v1.sheet_writer import GoogleSheetsWriter, SheetSyncError, PRODUCTION_SHEET_ID, PILOT_SHEET_ID
from radar.v1.sheet_sync import SheetSync


def writer(sheet_id="staging"):
    return GoogleSheetsWriter(sheet_id, service_account_json='{"client_email":"test"}', sleep=Mock())


class WriterTests(unittest.TestCase):
    def test_preserves_manual_cells_and_extra_columns(self):
        w = writer()
        w.read = Mock(return_value=[["id", "value", "manual", "extra"], ["1", "old", "human", "note"]])
        w.write_batch = Mock()
        w.upsert("Tab", ["id"], [{"id": "1", "value": "new", "manual": None}],
                 headers=["id", "value", "manual"], preserve=("manual",))
        ranges = w.write_batch.call_args.args[0]
        self.assertEqual([x["range"] for x in ranges], ["'Tab'!A2", "'Tab'!B2"])

    def test_duplicate_keys_rejected(self):
        w = writer()
        w.read = Mock(return_value=[["id"], ["1"], ["1"]])
        w.write_batch = Mock()
        with self.assertRaises(SheetSyncError):
            w.upsert("Tab", ["id"], [{"id": "1"}], headers=["id"])
        w.write_batch.assert_not_called()

    @patch.dict(os.environ, {"RADAR_V1_ALLOW_PRODUCTION_WRITE": "", "RADAR_V1_STAGING_SHEET_ID": "staging"})
    def test_blocks_production_pilot_and_unselected_destination(self):
        for destination in (PRODUCTION_SHEET_ID, PILOT_SHEET_ID, "other"):
            with self.subTest(destination=destination):
                w = writer(destination)
                w._token = Mock()
                with self.assertRaises(SheetSyncError):
                    w.write_batch([])
                w._token.assert_not_called()

    @patch.dict(os.environ, {"RADAR_V1_STAGING_SHEET_ID": "staging"})
    def test_retries_transient_http_only(self):
        w = writer()
        w._token = Mock(return_value="test")
        w._request = Mock(side_effect=[urllib.error.HTTPError("test", 429, "", {}, None), {}])
        w.write_batch([])
        self.assertEqual(w._request.call_count, 2)
        w.sleep.assert_called_once_with(1)
        w._request = Mock(side_effect=urllib.error.HTTPError("test", 403, "", {}, None))
        with self.assertRaises(SheetSyncError):
            w.write_batch([])
        self.assertEqual(w._request.call_count, 1)


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.repo = MagicMock()
        self.cursor = self.repo._connection.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        self.writer = Mock(sheet_id="staging")
        self.writer.read.return_value = [["id"]]
        self.sync = SheetSync(self.repo, self.writer)

    def test_failed_write_remains_pending_and_does_not_expose_error(self):
        self.cursor.fetchone.return_value = ([{"tab": "Tab", "keys": ["id"], "rows": [{"id": "1"}]}], "staging", 0)
        self.writer.upsert.side_effect = RuntimeError("secret")
        result = self.sync.retry_one("sync")
        self.assertEqual(result["estado"], "pendiente")
        self.assertNotIn("secret", str(result))
        self.assertIn("intentos=intentos+1", self.cursor.execute.call_args.args[0])

    def test_success_resolves_and_wrong_destination_does_not_write(self):
        payload = [{"tab": "Tab", "keys": ["id"], "rows": [{"id": "1"}]}]
        self.cursor.fetchone.return_value = (payload, "other", 0)
        self.assertEqual(self.sync.retry_one("sync")["estado"], "destino_distinto")
        self.writer.upsert.assert_not_called()
        self.cursor.fetchone.return_value = (payload, "staging", 0)
        self.assertEqual(self.sync.retry_one("sync")["estado"], "resuelta")
        self.assertIn("estado='resuelta'", self.cursor.execute.call_args.args[0])

    def test_exhausted_attempts_do_not_write(self):
        self.cursor.fetchone.return_value = ([], "staging", 5)
        self.assertEqual(self.sync.retry_one("sync")["estado"], "intentos_agotados")
        self.writer.upsert.assert_not_called()

    def test_persisted_result_builds_keyed_payload(self):
        result = {"concepto": {"concepto_id": "c", "nombre_canonico": "Comedero"},
                  "snapshot": {"snapshot_id": "s", "fecha_captura": "2026-12-18"},
                  "investigacion": {"investigacion_id": "i", "consulta_original": "Comedero"},
                  "decision": {"veredicto": "INDETERMINADO"}}
        self.sync.enqueue = Mock(return_value="q")
        self.sync.retry_one = Mock(return_value={"estado": "resuelta"})
        status = self.sync.publish_result(result, {"mercadolibre_cl": [{"itemId": "MLC1", "title": "Comedero"}]})
        self.assertEqual(status["estado"], "resuelta")
        payload = self.sync.enqueue.call_args.args[3]
        self.assertEqual(payload[1]["rows"][0]["item_id"], "MLC1")
        self.assertIn("N_relevantes_manual", payload[0]["preserve"])


if __name__ == "__main__":
    unittest.main()
