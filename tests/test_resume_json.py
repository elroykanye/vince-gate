import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "resume.py"


class ResumeJsonTests(unittest.TestCase):
    def run_cli(self, directory, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--task", str(directory), *args],
            capture_output=True, text=True,
        )

    def test_redacted_status_and_legacy_exit_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / "verification-ledger.md"
            ledger.write_text(
                "Repo(s): secret-repo\nProfile: /secret\n"
                "Reviewer verdict: PASS (private notes)\n"
                "| AC-1 | private requirement | private command | PROVEN |\n"
                "## Resume\nPrivate next action\nBaseline: green\n",
                encoding="utf-8",
            )
            result = self.run_cli(directory, "--json")
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stderr, "")
            self.assertEqual(json.loads(result.stdout), {
                "schema_version": 1, "status": "resumable", "criteria_total": 1,
                "criteria_proven": 1, "gap_count": 0, "recorded_review": "PASS",
            })
            self.assertEqual(self.run_cli(directory, "--json").stdout, result.stdout)
            self.assertIn("SAFE TO CLEAR", self.run_cli(directory, "--check").stdout)
            ledger.write_text("Reviewer verdict: PASS but unproven\n", encoding="utf-8")
            result = self.run_cli(directory, "--json")
            data = json.loads(result.stdout)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(data["status"], "incomplete")
            self.assertIsNone(data["recorded_review"])

    def test_empty_verdict_does_not_consume_following_line(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / 'verification-ledger.md').write_text('Reviewer verdict:\nPASS\n', encoding='utf-8')
            self.assertIsNone(json.loads(self.run_cli(directory, '--json').stdout)['recorded_review'])

    def test_missing_ledger(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_cli(directory, "--json")
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stdout)["status"], "missing_ledger")

    def test_unknown_proven_prefix_is_not_a_proven_projection(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / 'verification-ledger.md').write_text(
                'Repo(s): fixture\nProfile: fixture\nReviewer verdict: PASS\n'
                '| AC-1 | Example | proof | PROVENANCE |\n## Resume\nNext action\nBaseline: green\n', encoding='utf-8')
            result = self.run_cli(directory, '--json')
            self.assertEqual(result.returncode, 1)
            projection = json.loads(result.stdout)
            self.assertEqual(projection['criteria_proven'], 0)
            self.assertEqual(projection['status'], 'incomplete')
            self.assertGreater(projection['gap_count'], 0)
