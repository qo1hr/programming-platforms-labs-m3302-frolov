import unittest

import collectors
from collectors import CopyingGC, GenerationalGC


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(collectors.heap.clear)
        self.addCleanup(collectors.roots.clear)

    def assert_consistent(self, gc):
        cells = dict(enumerate(gc.active.cells(), gc.active.base))
        if isinstance(gc, GenerationalGC):
            cells.update(gc.old)
            expected = {p for p, cell in gc.old.items()
                        if any(gc.active.contains(c) for c in cell.edges)}
            self.assertEqual(gc.remembered, expected)
        for ref in gc.roots:
            self.assertTrue(ref is None or ref in cells)
        for cell in cells.values():
            self.assertFalse(cell.marked)
            self.assertIsNone(cell.forward)
            for ref in cell.edges:
                self.assertTrue(ref is None or ref in cells)

    def test_sweep_cycle_null_duplicate_and_second_sweep(self):
        roots, heap = collectors.roots, collectors.heap
        self.assertIsInstance(roots, list)
        self.assertIsInstance(heap, list)
        a, b, c, d = [collectors.allocate(name) for name in "ABCD"]
        roots[:] = [None, a, a]
        a.edges[:] = [b, None, b]
        b.edges.append(a)
        c.edges.append(d)
        d.edges.append(c)
        self.assertEqual(collectors.collect(), 2)
        self.assertTrue(all(root is None or root in heap for root in roots))
        self.assertEqual(set(heap), {a, b})
        for obj in heap:
            self.assertFalse(obj.marked)
            self.assertTrue(all(child is None or child in heap for child in obj.edges))
        roots.clear()
        self.assertEqual(collectors.collect(), 2)
        self.assertEqual(heap, [])

    def test_cheney_aliases_cycle_and_two_swaps(self):
        gc = CopyingGC(6)
        a, b, c, d, _, _ = [gc.allocate(name) for name in "ABCDEF"]
        gc.roots[:] = [a, None, a]
        for owner, edges in [(a, [b, c]), (b, [d]), (c, [d]), (d, [a])]:
            for slot, child in enumerate(edges):
                gc.store(owner, slot, child)
        for expected in [2, 0]:
            old_root = gc.roots[0]
            self.assertEqual(gc.collect(), expected)
            root, _, alias = gc.roots
            self.assertNotEqual(root, old_root)
            self.assertEqual(root, alias)
            left, right = gc.children(root)
            end, = gc.children(left)
            self.assertEqual((end,), gc.children(right))
            self.assertEqual((root,), gc.children(end))
            self.assertEqual(gc.name(end), "D")
            self.assertEqual(gc.active.free, 4)
            self.assert_consistent(gc)

    def test_copy_capacity(self):
        gc = CopyingGC(1)
        gc.roots.append(gc.allocate("live"))
        with self.assertRaisesRegex(MemoryError, "semispace is full"):
            gc.allocate("another")

    def test_promoted_parent_and_barrier(self):
        gc = GenerationalGC(4, 8)
        gc.roots.append(gc.allocate("parent"))
        gc.minor()
        gc.store(gc.roots[0], 0, gc.allocate("first"))
        gc.minor()
        parent = gc.roots[0]
        self.assertIn(parent, gc.old)
        self.assertEqual(gc.remembered, {parent})
        first, = gc.children(parent)
        gc.minor()
        self.assertNotEqual(gc.children(parent), (first,))
        self.assertIn(gc.children(parent)[0], gc.old)
        self.assertFalse(gc.remembered)
        child = gc.allocate("second")
        gc.store(parent, 0, child)
        gc.store(parent, 1, child)
        gc.store(parent, 0, None)
        self.assertEqual(gc.remembered, {parent})
        gc.minor()
        self.assertEqual(gc.name(gc.children(parent)[1]), "second")
        gc.store(parent, 1, None)
        self.assertEqual(gc.remembered, set())
        self.assertEqual(gc.minor(), 1)
        self.assert_consistent(gc)

    def test_major_uses_nursery_and_frees_old_cycle(self):
        gc = GenerationalGC(5, 6, promotion_age=1)
        a, b = gc.allocate("A"), gc.allocate("B")
        gc.roots.append(a)
        gc.store(a, 0, b)
        gc.store(b, 0, a)
        gc.minor()
        a = gc.roots.pop()
        y = gc.allocate("young")
        gc.store(y, 0, a)
        gc.store(a, 1, y)
        self.assertEqual(gc.major(), 0)
        self.assertEqual(gc.name(y), "young")
        gc.store(y, 0, None)
        self.assertEqual(gc.major(), 2)
        self.assertFalse(gc.remembered)
        self.assertEqual(gc.name(y), "young")
        self.assert_consistent(gc)

    def test_full_old_triggers_major(self):
        gc = GenerationalGC(3, 2, promotion_age=1)
        gc.roots.append(gc.allocate("old garbage"))
        gc.minor()
        gc.roots.clear()
        gc.roots.extend([gc.allocate("A"), gc.allocate("B")])
        gc.minor()
        self.assertEqual(gc.majors, 1)
        self.assertEqual({gc.name(p) for p in gc.old}, {"A", "B"})
        self.assert_consistent(gc)


if __name__ == "__main__":
    unittest.main()
