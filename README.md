# Change Boundary Receipt

**Both patches cut listing reads from two to one. One of them loses half the catalog.**

Turn “reduce reads and keep the customer experience the same” into a reviewable contract. One named metric must improve by a minimum amount. Every protected outcome must still match the base. Each promise gets a verdict, both observations and the reason. A missing probe keeps the gate closed.

```text
                          Base                          Bulk read    Shortcut
Listing reads             2                             1            1
Ordered product IDs       P17 P04 P29 P08 P31 P12       all six      P17 P04 P29
Detail for P08 and P99    found and absent              identical    identical
Single-record smoke test  true                          true         true
Verdict                                                 PASS         FAIL
```

The shortcut can still look up P08 directly. A customer browsing the list can no longer discover it.

## Run it in a minute

Use Python 3.10+ from the repository root. No installation, database, network, credentials or runtime dependencies are required.

```sh
python3 -m boundary demo good --out out/bulk
python3 -m boundary demo bad --out out/shortcut
```

The second command intentionally exits **1**. Open `out/shortcut/receipt.html` locally to see the missing positions. Filter to unresolved promises, expand both runs or inspect the full receipt. Each output directory must be new. It contains the HTML, `receipt.json`, and the three inputs needed to replay it.

For a single interactive explanation of all five cases, run the following and open `tour.html`. The tour renders the real evaluator output with native HTML controls and CSS. Generating a tour successfully says nothing about the verdicts inside it.

```sh
python3 -m boundary tour tour.html
```

| Command suffix after `python3 -m boundary demo` | Reads | What happened | Verdict | Exit |
| --- | --- | --- | --- | --- |
| `good` | 2 → 1 | One bulk query returned all six items in order | PASS | 0 |
| `bad` | 2 → 1 | The default page hid P08, P31 and P12 | FAIL | 1 |
| `missing` | 2 → 1 | Neither side collected the required detail lookup | UNVERIFIED | 2 |
| `unchanged` | 2 → 2 | Equal results, no savings | FAIL | 1 |
| `error` | 2 → unavailable | A simulated listing outage prevented measurement | ERROR | 3 |

## Check a real change

Keep the contract and observer under review independently of the candidate. Export data from a trusted harness, then point the checker at three local JSON files. Try it with the bulk run above.

```sh
python3 -m boundary check out/bulk/contract.json out/bulk/base.json out/bulk/candidate.json --json
```

Use this command's exit status in CI. `--json` emits a deterministic, compact receipt on stdout. Add `--out NEW_DIR` to keep the interactive report and replay inputs. The same inputs always produce the same receipt with the same engine version. The CLI never checks out revisions, imports code named in a contract or runs commands from evidence.

### 1. Define the allowed change

The complete [catalog contract](boundary/catalog/contract.json) includes detail and smoke probes. A smaller independent example looks like this.

```json
{
  "version": 1,
  "policy": "strict",
  "name": "Invoice export",
  "improvement": {
    "probe": "export.requests",
    "label": "Requests per export",
    "direction": "decrease",
    "min_delta": 2
  },
  "invariants": [
    {"probe": "export.ids", "label": "Invoice order", "type": "array"}
  ]
}
```

Only the named metric gets a directional rule. Use nonnegative integer observations and a strictly positive integer threshold. For a decrease, gain equals base minus candidate. For an increase, reverse the subtraction. Equality at the threshold passes. Measure fixed-point quantities in explicit units, such as cents. Invariants require exactly equal typed values. Array order and multiplicity matter, object key order does not, and a nested `true` differs from `1`.

### 2. Collect comparable observations

Produce one [snapshot](schemas/snapshot.schema.json) per side, each with exactly two independent runs. This helper builds a snapshot inside your trusted test process. Supply a callable returning a fresh dictionary on every invocation, for example `{"export.requests": {"value": 5}, "export.ids": {"value": ["I2", "I1"]}}`. The arguments ending in `_bytes` must cover the actual source under test, probe definitions and fixture data respectively.

```python
from hashlib import sha256
from json import loads, dumps

def capture(observe, source_bytes, suite_bytes, fixture_bytes, commit=None):
    return {
        "version": 1,
        "commit": commit,
        "source_sha256": sha256(source_bytes).hexdigest(),
        "suite_sha256": sha256(suite_bytes).hexdigest(),
        "fixture_sha256": sha256(fixture_bytes).hexdigest(),
        "runs": [loads(dumps(observe(), allow_nan=False)) for _ in range(2)],
    }
```

* Pin the same observer, input data and settings on both sides. Reset mutable state before each run. Count actual operations around the same workload whose output you protect. Save each snapshot as UTF-8 JSON.
* Supply full lowercase Git commit hashes when known, otherwise use `null`. Report the fingerprints of the actual code even with a commit ID. The checker records these declarations and computes its own canonical snapshot and contract digests. It cannot authenticate what your producer ran.
* Omit a key if the measurement was never taken. Record a failed attempt as `{"error":"read_failed"}` with a short, non-sensitive code. Never encode missing evidence as zero, an empty list or a fabricated success. A top-level null cannot satisfy any typed promise. A nested null can express a genuine result, such as a missing item.
* Declare each probe once. Include only declared probes in runs. The [contract schema](schemas/contract.schema.json) and snapshot schema describe the structures. The standard-library validator additionally checks duplicate keys, unique probe names, types, matching inputs and repeatability. Each input is limited to 1 MiB, nesting depth 32 and integers within ±(2⁵³−1). Floats, NaN and infinity are invalid.

### 3. Read the decision

The [evaluator](boundary/core.py) keeps separate results even when several promises break. Each side carries both samples. A stable observation also has a typed `value`. A changed invariant includes the first divergent JSON Pointer. For the shortcut, `/3` is the fourth position. Overall precedence is **ERROR → FAIL → UNVERIFIED → PASS**.

| Result | Meaning |
| --- | --- |
| ERROR | Invalid input, incompatible fixture or suite, wrong type, failed observation, unstable replay or I/O failure |
| FAIL | Stable comparable evidence contradicts a promise |
| UNVERIFIED | A required observation is missing from at least one run on either side |
| PASS | All named promises met on this input |

Only PASS returns zero. Invalid arguments use the standard parser's exit 2 and usage message. Malformed files produce exit 3 and a diagnostic instead of an evidence receipt. Correcting the underlying problem and rerunning is the only way through the strict gate.

## Why the example is reproducible

[The observer](boundary/catalog/probes.py) measures calls to an in-memory store on six original synthetic stationery records in display order. The [base](boundary/catalog/base.py) follows cursors. The [bulk loader](boundary/catalog/good.py) requests the full fixture once. The [shortcut](boundary/catalog/bad.py) accepts the first page as complete. Read count and ordered IDs come from one invocation. The direct lookup and one-record smoke test use fresh stores. The demo hashes each loader file, fixture data and observer configuration. The examples are bundled modules, so their commit fields are null.

This is an operation count. It cannot establish a latency or memory improvement. A bulk query that works on six products could be unsuitable at scale. Equal outputs can preserve a shared bug, two runs can miss intermittent failures, and a finite list of probes cannot prove all behavior. Keep correctness tests and independent performance measurements.

## Trust and reproducibility

Run only a reviewed local copy. The bundled functions run in-process. The generic checker consumes data only. Neither provides a sandbox. A separate producer running application code needs its own isolation, resource limits, timeouts and secret handling. Keep private values out of probes. Receipts intentionally retain observations, and SHA-256 digests are identifiers, not signatures.

```sh
python3 -B -m unittest discover -s tests -v
```

[CI](.github/workflows/ci.yml) uses a read-only token on pushes to main, exercises the public CLI, checks deterministic replay and verifies that the shortcut fails specifically on the fourth ID. The workflow uses [actions/checkout](https://github.com/actions/checkout/tree/d23441a48e516b6c34aea4fa41551a30e30af803) under its own MIT license. An optional local install with `python3 -m pip install .` exposes the `boundary` command and may need to fetch build tools.

## Related work and licensing

* [Breakcheck](https://github.com/lovettsendit/breakcheck) replays preservation claims and explicitly distinguishes unverifiable claims.
* [CounterPatch](https://github.com/kirilkirkov/counterpatch) generates inputs and looks for reproducible differential counterexamples.
* [DiffTrial](https://pypi.org/project/difftrial/) verifies a specified red-to-green transition and checks selected regressions.
* [Spec Kit](https://github.com/github/spec-kit) supports a specification-driven development process.
* [ApprovalTests](https://approvaltests.com/) compares outputs with approved snapshots.

This project pairs a required quantitative gain with separate verdicts for the outcomes a reviewer names. It makes no priority claim. The comparison links are context only. The implementation, fixtures and receipt design are original and distributed under the [MIT License](LICENSE).
