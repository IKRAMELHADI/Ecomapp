"""Regression checks for validation failures; no Docker or database required."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
VALIDATION = ROOT / "docs/preuves/validation/PG-T06"


def load_script(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ValidationTests(unittest.TestCase):
    def mock_private_config(self):
        # Failure simulations must also run in archives without private configuration.
        read_bytes = Path.read_bytes
        mock = patch.object(Path, "read_bytes", lambda p: b"fixture" if p.name == ".env" else read_bytes(p))
        mock.start()
        self.addCleanup(mock.stop)

    def test_benchmark_rejects_empty_results_and_missing_index(self):
        module = load_script(ROOT / "scripts/seed/benchmark_postgres.py")
        plan = {"Plan": {"Node Type": "Seq Scan", "Actual Rows": 0,
                         "Relation Name": "orders_2026_06"}}
        checks = module.assess([plan] * 5, [plan] * 5)
        self.assertFalse(checks["before_one_row"])
        self.assertFalse(checks["after_one_row"])
        self.assertFalse(checks["after_customer_index"])

    def test_benchmark_rejects_scan_of_additional_partition(self):
        module = load_script(ROOT / "scripts/seed/benchmark_postgres.py")
        plan = {"Plan": {"Node Type": "Append", "Actual Rows": 1, "Plans": [
            {"Node Type": "Seq Scan", "Relation Name": "orders_2026_06"},
            {"Node Type": "Seq Scan", "Relation Name": "orders_2026_07"}]}}
        checks = module.assess([plan] * 5, [plan] * 5)
        self.assertFalse(checks["before_partition_pruning"])
        self.assertFalse(checks["after_partition_pruning"])

    def test_benchmark_attempts_cleanup_after_creation_timeout(self):
        module = load_script(ROOT / "scripts/seed/benchmark_postgres.py")

        def command(args, **kwargs):
            if args[1] == "run":
                raise subprocess.TimeoutExpired(args, 60)
            return subprocess.CompletedProcess(args, 0, "test-image", "")

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "result.json"
            with patch.object(module.subprocess, "run", side_effect=command) as run, \
                    redirect_stdout(io.StringIO()), patch("sys.stderr", new_callable=io.StringIO):
                code = module.main(output)
            result = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual((code, result["status"]), (1, "FAILED"))
        self.assertTrue(result["checks"]["cleanup"])
        self.assertEqual(run.call_args.args[0][1:3], ["rm", "-f"])

    def test_imports_never_launch_commands_or_scan_csv(self):
        scripts = list((ROOT / "scripts/seed").glob("*.py")) + list(VALIDATION.glob("*.py"))
        with patch("subprocess.run", side_effect=AssertionError("Unexpected command")), \
                patch("csv.DictReader", side_effect=AssertionError("Unexpected CSV scan")), \
                patch.object(Path, "mkdir", side_effect=AssertionError("Unexpected output directory")), \
                redirect_stdout(io.StringIO()) as output:
            for script in scripts:
                load_script(script)
        self.assertEqual(output.getvalue(), "")

    def run_development(self, response=None, missing_password=False):
        module = load_script(VALIDATION / "verify_development.py")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secret = "temporary-test-secret"
            settings = "POSTGRES_DB=aquasave\nINVENTORY_DB_USER=inventory_service\n"
            if not missing_password:
                settings += f"INVENTORY_DB_PASSWORD={secret}\n"
            (root / ".env").write_text(settings, encoding="utf-8")
            with patch.object(module.shutil, "which", return_value="psql"), \
                    patch.object(module.subprocess, "run") as run, redirect_stdout(io.StringIO()):
                if isinstance(response, Exception):
                    run.side_effect = response
                else:
                    run.return_value = response
                code = module.main(root=root, output_dir=root / "evidence")
            folder = next((root / "evidence").iterdir())
            text = (folder / "results.json").read_text(encoding="utf-8")
            result = json.loads(text)
            self.assertNotIn(secret, text)
            self.assertEqual((root / ".env").read_text(encoding="utf-8"), settings)
            return code, result, run.call_count

    def test_empty_stock_is_a_successful_read(self):
        stdout = "BEGIN\ninventory_service|aquasave|127.0.0.1|5432|16.14|on\n0\nCOMMIT\n"
        code, result, _ = self.run_development(subprocess.CompletedProcess([], 0, stdout, ""))
        self.assertEqual((code, result["statut"]), (0, "OK"))

    def test_refused_connection_fails_and_redacts_password(self):
        response = subprocess.CompletedProcess([], 2, "", "authentication failed: temporary-test-secret")
        code, result, _ = self.run_development(response)
        self.assertEqual((code, result["statut"]), (1, "ÉCHEC"))

    def test_wrong_identity_cannot_pass(self):
        stdout = "BEGIN\naquasave|aquasave|127.0.0.1|5432|16.14|on\n0\nCOMMIT\n"
        code, result, _ = self.run_development(subprocess.CompletedProcess([], 0, stdout, ""))
        self.assertEqual((code, result["statut"]), (1, "ÉCHEC"))

    def test_timeout_is_failed_execution_not_unexecuted(self):
        code, result, _ = self.run_development(subprocess.TimeoutExpired(["psql"], 20))
        self.assertEqual((code, result["statut"]), (1, "ÉCHEC"))

    def test_missing_credentials_never_attempt_connection(self):
        code, result, calls = self.run_development(missing_password=True)
        self.assertEqual((code, result["statut"], calls), (1, "NON EXÉCUTÉ", 0))

    def test_missing_image_reports_unexecuted_checks_and_nonzero_exit(self):
        module = load_script(VALIDATION / "validate.py")
        self.mock_private_config()
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(module.shutil, "which", return_value="psql"), \
                    patch.object(module.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "image unavailable")), \
                    redirect_stdout(io.StringIO()):
                code = module.main(output_dir=tmp)
            folder = next(Path(tmp).iterdir())
            result = json.loads((folder / "results.json").read_text(encoding="utf-8"))
        self.assertEqual(code, 1)
        self.assertTrue(any(row["statut"] == "NON EXÉCUTÉ" for row in result["checks"]))

    def test_cleanup_still_attempted_after_sql_and_revocation_failure(self):
        module = load_script(VALIDATION / "validate.py")
        self.mock_private_config()
        calls = []

        def command(args, **kwargs):
            calls.append(args)
            stdout = ""
            code = 0
            stderr = ""
            if args[1:3] == ["image", "inspect"]:
                stdout = "sha256:test-image"
            elif args[1] == "port":
                stdout = "127.0.0.1:65432\n"
            elif args[1] == "inspect":
                stdout = '[{"Type":"tmpfs"}]|{"HostIp":"127.0.0.1"}'
            elif "psql" in args:
                sql = kwargs.get("input", "")
                if sql.startswith("SELECT current_database()"):
                    stdout = "aquasave|aquasave|aquasave|16.14\n"
                else:
                    code, stderr = 3, "simulated SQL failure"
            return subprocess.CompletedProcess(args, code, stdout, stderr)

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(module.shutil, "which", return_value="psql"), \
                    patch.object(module.subprocess, "run", side_effect=command), redirect_stdout(io.StringIO()):
                code = module.main(output_dir=tmp)
            folder = next(Path(tmp).iterdir())
            result = json.loads((folder / "results.json").read_text(encoding="utf-8"))
            self.assertEqual({p.name for p in folder.iterdir()}, {"results.json", "rapport.md"})
        self.assertEqual(code, 1)
        cleanup = [args for args in calls if args[1:3] == ["rm", "-f"]]
        self.assertEqual(len(cleanup), 1)
        self.assertTrue(cleanup[0][-1].startswith("validation-pg-t06-"))
        checks = {row["id"]: row["statut"] for row in result["checks"]}
        self.assertEqual(checks["22-revoke-test-login"], "ÉCHEC")
        self.assertEqual(checks["23-cleanup"], "OK")


if __name__ == "__main__":
    unittest.main()
