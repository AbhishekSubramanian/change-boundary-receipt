"""One bulk read. This store supports an unbounded query on the tiny fixture."""


def listing(store):
    rows, _ = store.read(0, limit=None)
    return rows


def detail(store, sku):
    return store.find(sku)
