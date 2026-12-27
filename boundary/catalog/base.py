"""The existing loader follows every cursor."""


def listing(store):
    rows = []
    offset = 0
    while offset is not None:
        page, offset = store.read(offset, limit=3)
        rows.extend(page)
    return rows


def detail(store, sku):
    return store.find(sku)
