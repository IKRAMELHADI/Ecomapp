import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


script = Path(__file__).resolve().parents[1] / "scripts" / "init_env.py"
spec = importlib.util.spec_from_file_location("init_env", script)
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)


class BootstrapTests(unittest.TestCase):
    def test_creates_private_files_and_preserves_every_value_on_rerun(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env.example").write_text(
                "AQUASAVE_DEMO_PASSWORD=change-me\nAQUASAVE_ACCOUNTS={}\n"
                "MONGO_ROOT_PASSWORD=replace_with_demo\n",
            )
            bootstrap.main(root)
            files = [root / ".env", *sorted((root / "secrets").glob("*.txt"))]
            self.assertEqual(len(files), 5)
            first = {path: path.read_bytes() for path in files}
            self.assertTrue(all(path.stat().st_mode & 0o777 == 0o600 for path in files))
            self.assertEqual((root / "secrets").stat().st_mode & 0o777, 0o700)
            raw = dict(line.split("=", 1) for line in (root / ".env").read_text().splitlines())
            self.assertNotEqual(raw["AQUASAVE_DEMO_PASSWORD"], raw["MONGO_ROOT_PASSWORD"])
            self.assertNotIn("replace_with", raw["MONGO_ROOT_PASSWORD"])
            accounts = json.loads(raw["AQUASAVE_ACCOUNTS"].strip("'"))
            self.assertEqual({name: row["role"] for name, row in accounts.items()},
                             {name: name for name in bootstrap.DEMO_ROLES})
            self.assertTrue(all(row["password"] != raw["AQUASAVE_DEMO_PASSWORD"]
                                for row in accounts.values()))
            bootstrap.main(root)
            self.assertEqual(first, {path: path.read_bytes() for path in files})
