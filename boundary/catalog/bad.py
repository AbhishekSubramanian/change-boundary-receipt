"""Plausible shortcut. Assumes the default page is the complete result."""


def listing(store):
    rows, _ = store.read(0)
    return rows


def detail(store, sku):
    return store.find(sku)
