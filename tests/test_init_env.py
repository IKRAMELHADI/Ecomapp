import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


script = Path(__file__).resolve().parents[1] / "scripts" / "init_env.py"
spec = importlib.util.spec_from_file_location("init_env", script)
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)

EXAMPLE = ("AQUASAVE_DEMO_PASSWORD=change-me\nAQUASAVE_ACCOUNTS={}\n"
           "MONGO_ROOT_PASSWORD=replace_with_demo\nORDERS_DB_PASSWORD=replace_with_orders\nKAFKA_TOPIC_PARTITIONS=3\n")


class BootstrapTests(unittest.TestCase):
    def test_creates_env_and_preserves_every_value_on_rerun(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env.example").write_text(EXAMPLE)
            bootstrap.main(root)
            first = (root / ".env").read_bytes()
            raw = dict(line.split("=", 1) for line in (root / ".env").read_text().splitlines())
            self.assertNotEqual(raw["AQUASAVE_DEMO_PASSWORD"], raw["MONGO_ROOT_PASSWORD"])
            self.assertNotIn("replace_with", raw["MONGO_ROOT_PASSWORD"])
            self.assertEqual(raw["KAFKA_TOPIC_PARTITIONS"], "3")
            accounts = json.loads(raw["AQUASAVE_ACCOUNTS"].strip("'"))
            self.assertEqual({name: row["role"] for name, row in accounts.items()},
                             {name: name for name in bootstrap.DEMO_ROLES})
            self.assertTrue(all(row["password"] != raw["AQUASAVE_DEMO_PASSWORD"]
                                for row in accounts.values()))
            bootstrap.main(root)
            self.assertEqual(first, (root / ".env").read_bytes())

    def test_existing_env_keeps_its_values_and_gets_missing_ones(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env.example").write_text(EXAMPLE)
            (root / ".env").write_text("# local\nMONGO_ROOT_PASSWORD=mine\n")
            bootstrap.main(root)
            lines = (root / ".env").read_text().splitlines()
            self.assertEqual(lines[:2], ["# local", "MONGO_ROOT_PASSWORD=mine"])
            raw = dict(line.split("=", 1) for line in lines[1:])
            self.assertEqual(set(raw), {"MONGO_ROOT_PASSWORD", "AQUASAVE_DEMO_PASSWORD", "ORDERS_DB_PASSWORD",
                                        "KAFKA_TOPIC_PARTITIONS", "AQUASAVE_ACCOUNTS"})

    def test_generated_secrets_never_start_with_a_dash_and_fit_minio(self):
        values = [bootstrap.filled("replace_with") for _ in range(200)]
        self.assertTrue(all(not v.startswith("-") and 8 <= len(v) <= 40 for v in values))
