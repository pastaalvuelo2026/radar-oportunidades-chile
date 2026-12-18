import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from radar.v1 import entorno


class EnvFileTests(unittest.TestCase):
    def test_load_preserves_process_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text('APIFY_TOKEN="file-value"\nDATABASE_URL="postgres://example"\n', encoding="utf-8")
            with patch.object(entorno, "ENV_FILE", path), patch.dict(os.environ, {"APIFY_TOKEN": "process-value"}, clear=True):
                entorno.load_environment()
                self.assertEqual(os.environ["APIFY_TOKEN"], "process-value")
                self.assertEqual(os.environ["DATABASE_URL"], "postgres://example")

    def test_rejects_invalid_assignment_without_exposing_value(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text('TOKEN="unfinished', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Comillas inválidas"):
                entorno.read_env_file(path)
