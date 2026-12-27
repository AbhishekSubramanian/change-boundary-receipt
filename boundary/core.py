"""Version 1 contract, data-only evidence validation and strict verdicts."""

import hashlib
import json
import re

from . import __version__

EXIT = {"PASS": 0, "FAIL": 1, "UNVERIFIED": 2, "ERROR": 3}
MAX_BYTES = 1_048_576
MAX_INT = (1 << 53) - 1
KEY = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
TYPES = {"integer": int, "string": str, "boolean": bool, "array": list, "object": dict}


class Invalid(ValueError):
    """A malformed contract or input cannot support a decision."""


def require(ok, message):
    if not ok:
        raise Invalid(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    data = value if isinstance(value, bytes) else canonical(value).encode("ascii")
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def reject_number(_):
    raise Invalid("use integer counts or fixed-point units, no floats or non-finite numbers")


def check_json(value, depth=0):
    require(depth <= 32, "input nesting exceeds 32")
    if isinstance(value, dict):
        for key, item in value.items():
            check_json(key, depth + 1)
            check_json(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            check_json(item, depth + 1)
    elif type(value) is int:
        require(abs(value) <= MAX_INT, "integer outside safe range")
    elif type(value) is str:
        value.encode("utf-8", errors="strict")
    else:
        require(value is None or type(value) is bool, "unsupported JSON type")


def load(path):
    require(path.is_file(), "expected a regular input file")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    require(len(data) <= MAX_BYTES, "input exceeds 1 MiB")
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=unique,
                           parse_float=reject_number, parse_constant=reject_number)
        check_json(value)
        return value
    except Invalid:
        raise
    except (ValueError, RecursionError) as error:
        raise Invalid("invalid UTF-8 JSON") from error


def fields(obj, keys, where):
    require(type(obj) is dict and set(obj) == set(keys.split()), f"invalid fields in {where}")


def label(value):
    require(isinstance(value, str) and 1 <= len(value) <= 88 and
            value.isprintable() and value == value.strip(), "invalid display label")


def version(doc):
    require(type(doc["version"]) is int and doc["version"] == 1, "expected version 1")


def promises(contract):
    fields(contract, "version policy name improvement invariants", "contract")
    version(contract)
    require(contract["policy"] == "strict", "policy must be strict")
    label(contract["name"])
    target, guards = contract["improvement"], contract["invariants"]
    fields(target, "label probe direction min_delta", "improvement")
    require(target["direction"] in ("increase", "decrease"), "invalid direction")
    delta = target["min_delta"]
    require(type(delta) is int and 0 < delta <= MAX_INT, "expected a positive integer delta")
    require(type(guards) is list and 1 <= len(guards) <= 32, "expected 1 to 32 invariants")
    for guard in guards:
        fields(guard, "label probe type", "invariant")
        require(type(guard["type"]) is str and guard["type"] in TYPES, "invalid invariant type")
    rules = [{"type": "integer", "kind": "improvement", **target}]
    rules.extend({"kind": "invariant", **guard} for guard in guards)
    names = set()
    for rule in rules:
        label(rule["label"])
        name = rule["probe"]
        require(type(name) is str and KEY.fullmatch(name), "invalid probe name")
        require(name not in names, "probe names must be unique")
        names.add(name)
    return rules


def validate_snapshot(doc, names):
    fields(doc, "version commit source_sha256 fixture_sha256 suite_sha256 runs", "snapshot")
    version(doc)
    sha = doc["commit"]
    require(sha is None or (type(sha) is str and re.fullmatch("[a-f0-9]{40}([a-f0-9]{24})?", sha)),
            "commit must be a full lowercase Git hash or null")
    for key in ("source_sha256", "suite_sha256", "fixture_sha256"):
        require(type(doc[key]) is str and re.fullmatch("[a-f0-9]{64}", doc[key]),
                f"invalid {key}")
    require(type(doc["runs"]) is list and len(doc["runs"]) == 2, "expected two runs")
    for run in doc["runs"]:
        require(type(run) is dict and run.keys() <= names, "invalid run or undeclared probe")
        for entry in run.values():
            require(type(entry) is dict and set(entry) in ({"value"}, {"error"}),
                    "expected one value or error per observation")
            if "error" in entry:
                require(type(entry["error"]) is str and KEY.fullmatch(entry["error"]),
                        "invalid error code")


def inspect_side(rule, snapshot):
    samples = [run.get(rule["probe"]) for run in snapshot["runs"]]
    result = {"samples": samples}
    for sample in samples:
        if sample is None:
            continue
        if "error" in sample:
            return dict(result, state="ERROR", reason=sample["error"])
        value = sample["value"]
        if type(value) is not TYPES[rule["type"]]:
            return dict(result, state="ERROR", reason="wrong_type")
        if rule["kind"] == "improvement" and value < 0:
            return dict(result, state="ERROR", reason="negative_count")
    if None in samples:
        return dict(result, state="UNVERIFIED", reason="missing_probe")
    # JSON encoding makes true distinct from 1, even inside nested arrays.
    if canonical(samples[0]) != canonical(samples[1]):
        return dict(result, state="ERROR", reason="unstable_replay")
    return dict(result, state="OBSERVED", value=samples[0]["value"])


def first_difference(a, b, path=""):
    """First divergent JSON Pointer in deterministic traversal order."""
    if type(a) is not type(b):
        return path
    if isinstance(a, dict):
        for key in sorted(a.keys() | b.keys()):
            step = path + "/" + key.replace("~", "~0").replace("/", "~1")
            if key not in a or key not in b:
                return step
            mismatch = first_difference(a[key], b[key], step)
            if mismatch is not None:
                return mismatch
    elif isinstance(a, list):
        for index, (left, right) in enumerate(zip(a, b)):
            mismatch = first_difference(left, right, f"{path}/{index}")
            if mismatch is not None:
                return mismatch
        if len(a) != len(b):
            return f"{path}/{min(len(a), len(b))}"
    elif a != b:
        return path
    return None


def judge(rule, base, candidate, conflicts):
    before = inspect_side(rule, base)
    after = inspect_side(rule, candidate)
    result = {**rule, "before": before, "after": after}
    if conflicts:
        return dict(result, status="ERROR", reason="incomparable_inputs")
    for state in ("ERROR", "UNVERIFIED"):
        if state in (before["state"], after["state"]):
            issues = [f"{side}.{obs['reason']}" for side, obs in
                      (("base", before), ("candidate", after)) if "reason" in obs]
            return dict(result, status=state, reason=", ".join(issues))
    a, b = before["value"], after["value"]
    if rule["kind"] == "improvement":
        gain = a - b if rule["direction"] == "decrease" else b - a
        if gain < rule["min_delta"]:
            return dict(result, status="FAIL", reason="target_missed", gain=gain)
        return dict(result, status="PASS", reason="target_met", gain=gain)
    pointer = first_difference(a, b)
    if pointer is not None:
        return dict(result, status="FAIL", reason="changed", first_difference=pointer)
    return dict(result, status="PASS", reason="identical")


def compare(contract, base, candidate):
    rules = promises(contract)
    provenance = {"contract_sha256": digest(contract)}
    for side, doc in (("base", base), ("candidate", candidate)):
        check_json(doc)
        validate_snapshot(doc, {rule["probe"] for rule in rules})
        provenance[side] = {k: v for k, v in doc.items() if k not in ("runs", "version")}
        provenance[side]["snapshot_sha256"] = digest(doc)
    conflicts = [k for k in ("suite_sha256", "fixture_sha256") if base[k] != candidate[k]]
    results = [judge(rule, base, candidate, conflicts) for rule in rules]
    statuses = {row["status"] for row in results}
    status = next(state for state in ("ERROR", "FAIL", "UNVERIFIED", "PASS") if state in statuses)
    return {
        "version": 1, "engine": __version__, "policy": "strict",
        "name": contract["name"], "status": status, "exit_code": EXIT[status],
        "conflicts": conflicts, "provenance": provenance, "promises": results,
    }
