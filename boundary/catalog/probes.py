"""The same observer and input run twice against each implementation."""

from pathlib import Path

from ..core import digest, load
from . import bad, base, good

HERE = Path(__file__).parent
CASES = {"bad": bad, "good": good, "missing": good, "unchanged": base, "error": good}
# Display order is intentional. Sorting by SKU would break the contract.
ROWS = (
    ("P17", "Graphite pencil", 125),
    ("P04", "Pocket notebook", 650),
    ("P29", "Ink refill", 390),
    ("P08", "Brass clip", 245),
    ("P31", "Ruler", 410),
    ("P12", "Paper tape", 275),
)


class Store:
    def __init__(self, rows, *, offline=False):
        self.rows = rows
        self.offline = offline
        self.reads = 0

    def read(self, offset, limit=3):
        self.reads += 1
        if self.offline:
            raise ConnectionError
        end = len(self.rows) if limit is None else offset + limit
        return self.rows[offset:end], end if end < len(self.rows) else None

    def find(self, sku):
        self.reads += 1
        for key, name, cents in self.rows:
            if key == sku:
                return {"id": key, "name": name, "cents": cents}
        return None


def observe(loader, *, include_detail=True, offline=False):
    # The count and the order come from ONE call. Other probes use fresh stores.
    store = Store(ROWS, offline=offline)
    result = {}
    try:
        rows = loader.listing(store)
    except ConnectionError:
        for probe in ("listing.reads", "listing.ids"):
            result[probe] = {"error": "store_unavailable"}
    else:
        result["listing.reads"] = {"value": store.reads}
        result["listing.ids"] = {"value": [row[0] for row in rows]}
    if include_detail:
        result["detail.lookup"] = {"value": {
            "found": loader.detail(Store(ROWS), "P08"),
            "missing": loader.detail(Store(ROWS), "P99"),
        }}
    one = ROWS[:1]
    result["smoke.single"] = {"value": list(loader.listing(Store(one))) == list(one)}
    return result


def inputs(case):
    include_detail = case != "missing"
    suite = digest({"observer": digest(Path(__file__).read_bytes()), "detail": include_detail})

    def snapshot(loader, offline=False):
        return {
            "version": 1,
            "commit": None,  # Bundled modules, not two Git checkouts.
            "source_sha256": digest(Path(loader.__file__).read_bytes()),
            "fixture_sha256": digest(ROWS),
            "suite_sha256": suite,
            "runs": [observe(loader, include_detail=include_detail, offline=offline)
                     for _ in range(2)],
        }

    return load(HERE / "contract.json"), snapshot(base), snapshot(CASES[case], case == "error")
