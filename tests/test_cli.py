"""Test the public entry point in fresh processes using only the standard library."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from boundary.catalog.probes import inputs
from boundary.core import Invalid, load

ROOT = Path(__file__).resolve().parents[1]


def cli(*args):
    return subprocess.run([sys.executable, "-B", "-m", "boundary", *args], cwd=ROOT,
                          capture_output=True, text=True, timeout=15, check=False)


class EntryPointTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_all_verdicts_and_exit_codes(self):
        for case, code, expected in (("good", 0, "PASS"), ("bad", 1, "FAIL"),
                                     ("unchanged", 1, "FAIL"), ("missing", 2, "UNVERIFIED"),
                                     ("error", 3, "ERROR")):
            with self.subTest(case=case):
                run = cli("demo", case, "--json")
                self.assertEqual(run.returncode, code, run.stderr)
                self.assertEqual(run.stderr, "")
                data = json.loads(run.stdout)
                self.assertEqual(data["exit_code"], code)
                self.assertEqual(data["status"], expected)
                self.assertEqual(len(data["promises"]), 4)

    def test_bad_optimization_keeps_smoke_test_green(self):
        run = cli("demo", "bad")
        self.assertEqual(run.returncode, 1)
        self.assertIn("FAIL        listing.ids", run.stdout)
        self.assertIn("PASS        smoke.single", run.stdout)
        self.assertIn("2 -> 1", run.stdout)

    def test_machine_evidence_replays_byte_for_byte(self):
        out = self.root / "out"
        first = cli("demo", "bad", "--out", out, "--json")
        self.assertEqual(first.returncode, 1, first.stderr)
        self.assertEqual(first.stdout, cli("demo", "bad", "--json").stdout)
        paths = [out / name for name in ("contract.json", "base.json", "candidate.json")]
        replay = self.root / "replay"
        second = cli("check", *paths, "--out", replay, "--json")
        self.assertEqual(second.stdout, first.stdout)
        self.assertEqual(second.returncode, 1)
        for name in ("receipt.json", "receipt.html"):
            self.assertEqual((out / name).read_bytes(), (replay / name).read_bytes())
        self.assertEqual(json.loads(first.stdout), load(out / "receipt.json"))
        self.assertEqual(json.loads(first.stdout)["promises"][1]["first_difference"], "/3")

    def test_report_directory_never_overwritten(self):
        out = self.root / "out"
        self.assertEqual(cli("demo", "good", "--out", out).returncode, 0)
        before = (out / "receipt.json").read_bytes()
        self.assertEqual(cli("demo", "bad", "--out", out).returncode, 3)
        self.assertEqual(before, (out / "receipt.json").read_bytes())

    def test_duplicate_keys_numbers_unicode_and_resource_limits(self):
        path = self.root / "invalid.json"
        for payload in (b'{"x": 1, "x": 2}', b'NaN', b'1e100', b'9007199254740992',
                        b'1.0', b'"\\ud800"', b'\xff', b'[' * 34 + b']' * 34, b'0' * 1048577):
            with self.subTest(size=len(payload)), self.assertRaises(Invalid):
                path.write_bytes(payload)
                load(path)

    def test_input_failure_does_not_leak_raw_data(self):
        path = self.root / "broken"
        path.write_text('{"private_token":', encoding="utf-8")
        result = cli("check", path, path, path, "--json")
        self.assertEqual(result.returncode, 3)
        self.assertEqual(json.loads(result.stdout)["status"], "ERROR")
        self.assertNotIn("private_token", result.stdout + result.stderr)

    def test_real_check_with_other_probe_names_and_html_escaping(self):
        contract, before, after = inputs("good")
        attack = "</pre><script>alert(1)</script>"
        contract["name"] = attack
        contract["improvement"].update(probe="invoice.count", direction="increase")
        contract["invariants"] = [{"probe": "invoice.payload", "type": "string", "label": attack}]
        for number, doc in enumerate((before, after)):
            doc["runs"] = [{"invoice.count": {"value": number},
                            "invoice.payload": {"value": attack}} for _ in range(2)]
        paths = []
        for i, doc in enumerate((contract, before, after)):
            path = self.root / f"{i}.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            paths.append(path)
        out = self.root / "saved"
        result = cli("check", *paths, "--out", out, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        html = (out / "receipt.html").read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script", html)
        self.assertIn("default-src 'none'", html)

    def test_tour_embeds_actual_results_without_scripts(self):
        out = self.root / "tour.html"
        result = cli("tour", out)
        self.assertEqual(result.returncode, 0, result.stderr)
        html = out.read_text(encoding="utf-8")
        self.assertEqual(html.count('class="panel"'), 5)
        self.assertIn("P08", html)
        self.assertIn("store_unavailable", html)
        self.assertIn("UNVERIFIED", html)
        self.assertNotIn("<script", html)
        self.assertEqual(cli("tour", out).returncode, 3)
