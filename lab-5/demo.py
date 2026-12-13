from collectors import GenerationalGC


def run():
    gc = GenerationalGC(8, 8)
    gc.roots.append(gc.allocate("session"))
    cache = gc.allocate("cache")
    gc.store(gc.roots[0], 0, cache)
    for i in range(120):
        gc.allocate(f"request-{i}")
    gc.minor()
    session = gc.roots[0]
    cache, = gc.children(session)
    print(f"requests=120 minor={gc.minors} nursery={gc.active.free} old={len(gc.old)}")
    assert {gc.name(p) for p in gc.old} == {"session", "cache"}
    assert gc.active.free == 0
    gc.store(cache, 0, gc.allocate("last request"))
    print(f"barrier remembered={sorted(gc.name(p) for p in gc.remembered)}")
    gc.minor()
    child, = gc.children(cache)
    assert gc.active.contains(child) and gc.name(child) == "last request"
    gc.minor()
    child, = gc.children(cache)
    assert child in gc.old
    print(f"promotion old={len(gc.old)} remembered={len(gc.remembered)}")
    gc.roots.clear()
    print(f"major freed={gc.major()} old={len(gc.old)}")
    assert not gc.old


if __name__ == "__main__":
    run()
