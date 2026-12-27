"""Contract semantics. Each test starts with genuinely observed catalog data."""

import unittest

from boundary.catalog import bad, base, good
from boundary.catalog.probes import ROWS, Store, inputs, observe
from boundary.core import Invalid, compare, first_difference


class CatalogTests(unittest.TestCase):
    def test_reads_count_store_calls(self):
        for loader, calls, expected in ((base, 2, ROWS), (good, 1, ROWS), (bad, 1, ROWS[:3])):
            store = Store(ROWS)
            self.assertEqual(tuple(loader.listing(store)), expected)
            self.assertEqual(store.reads, calls)

    def test_single_record_is_an_actual_blind_spot(self):
        for loader in (base, bad, good):
            self.assertIs(observe(loader)["smoke.single"]["value"], True)
        self.assertNotEqual(observe(base)["listing.ids"], observe(bad)["listing.ids"])

    def test_detail_probes_a_lost_item_and_an_absent_one(self):
        result = observe(bad)["detail.lookup"]["value"]
        self.assertEqual(result, {"found": {"id": "P08", "name": "Brass clip", "cents": 245},
                                  "missing": None})

    def test_missing_uses_same_reduced_suite_on_both_sides(self):
        contract, before, after = inputs("missing")
        self.assertEqual(before["suite_sha256"], after["suite_sha256"])
        self.assertNotEqual(before["suite_sha256"], inputs("good")[1]["suite_sha256"])
        row = compare(contract, before, after)["promises"][2]
        self.assertEqual(row["status"], "UNVERIFIED")
        for key in ("before", "after"):
            self.assertEqual(row[key]["samples"], [None, None])
            self.assertNotIn("value", row[key])


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.contract, self.base, self.candidate = inputs("good")

    def run_check(self):
        return compare(self.contract, self.base, self.candidate)

    def set_values(self, probe, a, b):
        for doc, value in ((self.base, a), (self.candidate, b)):
            for run in doc["runs"]:
                run[probe] = {"value": value}

    def test_strict_schema(self):
        for key, value in (("version", True), ("policy", "advisory"), ("extra", 1),
                           ("invariants", []), ("invariants", {}), ("name", "  "),
                           ("name", "label\nspoof"), ("improvement", None)):
            with self.subTest(key=key, value=value), self.assertRaises(Invalid):
                compare({**self.contract, key: value}, self.base, self.candidate)

    def test_target_cannot_be_vacuous(self):
        for key, value in (("min_delta", 0), ("min_delta", True), ("min_delta", -1),
                           ("min_delta", 1.5), ("direction", "any"), ("probe", "bad key"),
                           ("command", "anything")):
            with self.subTest(key=key, value=value), self.assertRaises(Invalid):
                target = dict(self.contract["improvement"], **{key: value})
                compare(dict(self.contract, improvement=target), self.base, self.candidate)

    def test_probe_names_unique_across_roles(self):
        for probe in ("listing.reads", "detail.lookup"):
            with self.subTest(probe=probe), self.assertRaises(Invalid):
                self.contract["invariants"][0]["probe"] = probe
                self.run_check()

    def test_invalid_invariant_type(self):
        self.contract["invariants"][0]["type"] = "auto"
        with self.assertRaises(Invalid):
            self.run_check()

    def test_snapshot_shape_and_provenance(self):
        for key, value in (("commit", "HEAD"), ("source_sha256", "a"),
                           ("runs", [{}]), ("runs", [None, None]), ("unknown", 1)):
            with self.subTest(key=key), self.assertRaises(Invalid):
                compare(self.contract, self.base, dict(self.candidate, **{key: value}))

    def test_explicit_revisions_round_trip(self):
        self.base["commit"] = "a" * 40
        self.candidate["commit"] = "b" * 64
        prov = self.run_check()["provenance"]
        self.assertEqual(prov["base"]["commit"], "a" * 40)
        self.assertEqual(prov["candidate"]["commit"], "b" * 64)
        self.assertNotEqual(prov["base"]["source_sha256"], prov["candidate"]["source_sha256"])

    def test_conflicting_inputs_never_compare(self):
        for field in ("fixture_sha256", "suite_sha256"):
            candidate = dict(self.candidate, **{field: "a" * 64})
            result = compare(self.contract, self.base, candidate)
            self.assertEqual(result["conflicts"], [field])
            self.assertEqual({p["status"] for p in result["promises"]}, {"ERROR"})

    def test_malformed_observations(self):
        for bad_entry in (None, True, 0, {}, {"error": "private text"}, {"error": "err", "value": 0}):
            with self.subTest(entry=bad_entry), self.assertRaises(Invalid):
                self.candidate["runs"][0]["listing.reads"] = bad_entry
                self.run_check()

    def test_undeclared_probe(self):
        self.candidate["runs"][0]["typo"] = {"value": 0}
        with self.assertRaises(Invalid):
            self.run_check()

    def test_malformed_metric_cannot_masquerade_as_savings(self):
        for value in (None, False, "0", [], -1):
            with self.subTest(value=value):
                self.set_values("listing.reads", 2, value)
                self.assertEqual(self.run_check()["status"], "ERROR")

    def test_missing_metric_on_one_replay_is_unverified(self):
        del self.base["runs"][1]["listing.reads"]
        result = self.run_check()
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertNotIn("gain", result["promises"][0])

    def test_zero_is_an_observation(self):
        self.set_values("listing.reads", 1, 0)
        self.assertEqual(self.run_check()["status"], "PASS")

    def test_minimum_gain_and_direction(self):
        metric = self.contract["improvement"]
        metric["min_delta"] = 2
        self.assertEqual(self.run_check()["status"], "FAIL")
        metric["direction"] = "increase"
        self.assertEqual(self.run_check()["promises"][0]["gain"], -1)
        self.set_values("listing.reads", 1, 3)
        self.assertEqual(self.run_check()["status"], "PASS")

    def test_same_set_in_different_order_fails(self):
        self.set_values("listing.ids", ["A", "B"], ["B", "A"])
        result = self.run_check()
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["promises"][1]["first_difference"], "/0")

    def test_nested_boolean_is_distinct_from_integer(self):
        self.set_values("detail.lookup", {"a/b~c": [True]}, {"a/b~c": [1]})
        row = self.run_check()["promises"][2]
        self.assertEqual(row["status"], "FAIL")
        self.assertEqual(row["first_difference"], "/a~1b~0c/0")

    def test_object_key_order_does_not_matter(self):
        self.assertIsNone(first_difference({"a": None, "b": 2}, {"b": 2, "a": None}))
        self.assertEqual(first_difference({}, {"a": None}), "/a")

    def test_replay_instability_on_either_side(self):
        for side in (1, 2):
            args = inputs("good")
            args[side]["runs"][1]["listing.ids"]["value"].reverse()
            result = compare(*args)
            self.assertEqual(result["status"], "ERROR")
            self.assertIn("unstable_replay", result["promises"][1]["reason"])

    def test_unverified_never_hides_breakage_or_errors(self):
        self.set_values("listing.ids", ["A"], [])
        del self.candidate["runs"][1]["detail.lookup"]
        result = self.run_check()
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["promises"][2]["status"], "UNVERIFIED")
        self.candidate["runs"][0]["listing.reads"] = {"error": "connection_lost"}
        result = self.run_check()
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["promises"][1]["status"], "FAIL")
