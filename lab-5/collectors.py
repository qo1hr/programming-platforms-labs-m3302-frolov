from collections import deque
from dataclasses import dataclass, field
from itertools import chain
from typing import Optional


@dataclass(eq=False)
class Object:
    name: str
    edges: list[Optional["Object"]] = field(default_factory=list)
    marked: bool = False


roots: list[Optional[Object]] = []
heap: list[Object] = []


def allocate(name):
    obj = Object(name)
    heap.append(obj)
    return obj


def mark():
    pending = []

    def discover(obj):
        if obj is not None and not obj.marked:
            obj.marked = True
            pending.append(obj)

    for root in roots:
        discover(root)
    while pending:
        for child in pending.pop().edges:
            discover(child)


def sweep():
    before = len(heap)
    heap[:] = [obj for obj in heap if obj.marked]
    for obj in heap:
        obj.marked = False
    return before - len(heap)


def collect():
    mark()
    return sweep()


Address = int
Ref = Optional[Address]


@dataclass
class Cell:
    name: str
    edges: list[Ref] = field(default_factory=list)
    age: int = 0
    marked: bool = False
    forward: Ref = None

    def moved(self):
        return Cell(self.name, self.edges.copy(), self.age + 1)


def mark_from(old, seeds):
    pending = []

    def discover(address):
        if address in old and not old[address].marked:
            old[address].marked = True
            pending.append(address)

    for address in seeds:
        discover(address)
    while pending:
        for child in old[pending.pop()].edges:
            discover(child)


def sweep_heap(old):
    before = len(old)
    for address in list(old):
        if old[address].marked:
            old[address].marked = False
        else:
            del old[address]
    return before - len(old)


class Mutator:
    def __init__(self):
        self.roots: list[Ref] = []

    def _cell(self, address):
        raise NotImplementedError

    def name(self, address):
        return self._cell(address).name

    def children(self, address):
        return tuple(self._cell(address).edges)

    def store(self, owner, slot, target):
        if target is not None:
            self._cell(target)
        edges = self._cell(owner).edges
        if slot == len(edges):
            edges.append(target)
        elif 0 <= slot < len(edges):
            edges[slot] = target
        else:
            raise IndexError(slot)


class Space:
    def __init__(self, base, capacity):
        self.base = base
        self.slots = [None] * capacity
        self.free = 0

    def contains(self, address):
        return address is not None and self.base <= address < self.base + self.free

    def get(self, address):
        if not self.contains(address):
            raise KeyError(address)
        return self.slots[address - self.base]

    def append(self, cell):
        if self.free == len(self.slots):
            raise MemoryError("semispace is full")
        address = self.base + self.free
        self.slots[self.free] = cell
        self.free += 1
        return address

    def cells(self):
        return (self.slots[i] for i in range(self.free))


class PromotionFull(MemoryError):
    pass


class CopyingGC(Mutator):
    def __init__(self, capacity):
        super().__init__()
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self.active = Space(0, capacity)
        self.spare = Space(capacity, capacity)

    def _cell(self, address):
        return self.active.get(address)

    def allocate(self, name):
        if self.active.free == len(self.active.slots):
            self.collect()
        return self.active.append(Cell(name))

    def _destination(self, source, move):
        return self.spare.append(source.moved())

    def _owners(self):
        return ()

    def _finish(self, move):
        pass

    def collect(self):
        move = Evacuation(self)
        try:
            new_roots = [move.copy(ref) for ref in self.roots]
            for owner in self._owners():
                move.patch_owner(owner)
            move.scan()
        except MemoryError:
            move.abort()
            raise
        for address, edges in move.patches.items():
            self._cell(address).edges = edges
        self.roots[:] = new_roots
        self._finish(move)
        reclaimed = self.active.free - len(move.forwarded)
        self.active, self.spare = self.spare, self.active
        self.spare.free = 0
        return reclaimed


class Evacuation:
    def __init__(self, gc):
        self.gc = gc
        self.forwarded = []
        self.promoted = {}
        self.pending_old = deque()
        self.patches = {}

    def copy(self, address):
        if not self.gc.active.contains(address):
            return address
        source = self.gc.active.get(address)
        if source.forward is None:
            source.forward = self.gc._destination(source, self)
            self.forwarded.append(source)
        return source.forward

    def patch_owner(self, address):
        self.patches[address] = [self.copy(ref) for ref in self.gc.children(address)]

    def scan(self):
        scan = 0
        target = self.gc.spare
        while scan < target.free or self.pending_old:
            if scan < target.free:
                cell = target.slots[scan]
                scan += 1
            else:
                cell = self.promoted[self.pending_old.popleft()]
            cell.edges = [self.copy(ref) for ref in cell.edges]

    def abort(self):
        for cell in self.forwarded:
            cell.forward = None
        self.gc.spare.free = 0


class GenerationalGC(CopyingGC):
    def __init__(self, young_capacity, old_capacity, promotion_age=2):
        super().__init__(young_capacity)
        if min(old_capacity, promotion_age) < 1:
            raise ValueError("old capacity and promotion age must be positive")
        self.old = {}
        self.old_capacity = old_capacity
        self.promotion_age = promotion_age
        self.next_old = 2 * young_capacity
        self.remembered = set()
        self.minors = 0
        self.majors = 0

    def _cell(self, address):
        if address in self.old:
            return self.old[address]
        return super()._cell(address)

    def _remember(self, owner, young):
        if any(young.contains(ref) for ref in self.old[owner].edges):
            self.remembered.add(owner)
        else:
            self.remembered.discard(owner)

    def store(self, owner, slot, target):
        super().store(owner, slot, target)
        if owner in self.old:
            self._remember(owner, self.active)

    def _owners(self):
        return self.remembered

    def _destination(self, source, move):
        if source.age + 1 < self.promotion_age:
            return super()._destination(source, move)
        if len(self.old) + len(move.promoted) >= self.old_capacity:
            raise PromotionFull("old generation is full")
        address = self.next_old + len(move.promoted)
        move.promoted[address] = source.moved()
        move.pending_old.append(address)
        return address

    def _finish(self, move):
        self.old.update(move.promoted)
        self.next_old += len(move.promoted)
        for owner in chain(move.patches, move.promoted):
            self._remember(owner, self.spare)
        self.minors += 1

    def minor(self):
        try:
            return super().collect()
        except PromotionFull:
            self.major()
            return super().collect()

    def collect(self):
        return self.minor()

    def major(self):
        nursery_edges = (ref for cell in self.active.cells() for ref in cell.edges)
        mark_from(self.old, chain(self.roots, nursery_edges))
        freed = sweep_heap(self.old)
        self.remembered.intersection_update(self.old)
        self.majors += 1
        return freed
