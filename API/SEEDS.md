# Seeds

The two `ca.seeds` builders return immutable [States](STATES.md). Supply
exactly `program.history` consecutive time slices to start a run.

```text
seeds.dense(values, *, start_time=0, relations=...) -> State
seeds.relational(values, relations=..., *, vertices=None, start_time=None) -> State
```

## Dense values

`seeds.dense` accepts rectangular nested lists or tuples. Each level gives
one axis, starting with time. The oldest value comes first. All axes must
be nonempty. A bare scalar has no time axis and raises `ValueError`.
An array nested in a Python list or tuple raises `TypeError`. Pass the
array directly, or use an object array for tuple-valued cells.

```python
from ca import seeds

history = seeds.dense([2, 3], start_time=-1)
row = seeds.dense([[0, 0, 1, 0, 0]])
grid = seeds.dense([[[0, 1, 0], [1, 0, 1]]], start_time=4)
assert history.shape == (2,) and history[-1,] == 2
assert row.shape == (1, 5) and row.time == 0
assert grid.shape == (1, 2, 3) and grid[4, 1, 2] == 1
```

## NumPy arrays

Passing an `np.ndarray` to `seeds.dense` preserves its shape and dtype.
State copies all external arrays, even read-only views. Masked arrays
and structured or void dtypes are unsupported. Both seed builders default
to an empty mapping for `relations`.

```python
import numpy as np
from ca import seeds

array = np.array([[0, 1, 0]], dtype=np.uint8)
view = array[:1]
view.setflags(write=False)
initial = seeds.dense(view, start_time=7)
array[0, 1] = 0
assert initial[7, 1] == 1
assert initial.values.dtype == np.uint8
assert not initial.values.flags.writeable
assert not np.shares_memory(view, initial.values)
```

For tuple-valued cells, fill an object array of the desired spacetime
shape. Each tuple then occupies one cell. State recursively freezes
object cells and relations, including nested arrays, mapping proxies
and bytearrays. See [storage and conversions](STATES.md).

## Relational values

Use `(t, vertex)` keys. The earliest time supplies `start_time` unless
given explicitly, in which case it must match. Every time must have exactly
the same set of vertices. The default order follows insertion at the
earliest time. Supply `vertices` to choose another order.

```python
from ca import seeds

initial = seeds.relational(
    values={(4, "a"): 1, (4, "b"): 0, (5, "a"): 0, (5, "b"): 1},
    relations={"adjacent": {"a": ("b",), "b": ("a",)}},
    vertices=("b", "a"),
)
assert initial.start_time == 4 and initial.time == 5
assert initial.shape == (2, 2)
assert initial.support == (("b",), ("a",))
assert initial[:1].as_mapping() == {(4, "a"): 1, (4, "b"): 0}
assert seeds.relational({(0, "a"): 1}).relations == {}
```

Omit `relations` when no named relation is needed.
A [relation Neighborhood](NEIGHBORHOODS.md) checks its named relation
when it selects addresses. [Execution](EPISODE.md) checks history,
rank, support and Alphabet membership when a program and State meet.
