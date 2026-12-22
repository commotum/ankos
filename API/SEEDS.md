# Seeds

The `ca.seeds` functions build initial [States](STATES.md). Each returns a
complete `State` with an explicit integer time, normally `0`.

```text
seeds.dense(values, *, time=0, relations=...) -> State
seeds.from_array(array, *, time=0, relations=...) -> State
seeds.relational(values, relations, *, shape=None, time=0) -> State
```

## Dense values

`seeds.dense` infers the spatial shape from rectangular nested lists or
tuples. Each level supplies one axis. Axes must be nonempty. A scalar gives
shape `()`. Mixed symbols can use object storage.

```python
from ca import seeds

row = seeds.dense((0, 0, 1, 0, 0))
grid = seeds.dense([[0, 1, 0], [1, 0, 1]], time=4)
assert row.shape == (5,) and row.time == 0
assert grid.shape == (2, 3) and grid[(1, 2)] == 1
```

## NumPy arrays

`seeds.from_array` takes an `np.ndarray` and preserves its shape and dtype.
`seeds.dense` uses the same path for array inputs. Both builders default
`relations` to an empty mapping.

```python
import numpy as np
from ca import seeds

array = np.array([0, 1, 0], dtype=np.uint8)
initial = seeds.from_array(array, time=7)
array[1] = 0
assert initial[(1,)] == 1
assert initial.values.dtype == np.uint8
assert not initial.values.flags.writeable
```

State copies writable arrays and can reuse read-only storage. For tuple-valued
cells, fill an object array of the desired spatial shape so the tuples each
occupy one cell.

## Relational values

`seeds.relational` takes a value mapping and a relation mapping. It normalizes
each address to a one-component spatial tuple. Keys `"a"` and `("a",)`
denote the same coordinate. Duplicates after normalization are invalid.

```python
from ca import seeds

initial = seeds.relational(
    values={"a": 1, ("b",): 0},
    relations={"adjacent": {"a": ("b",), "b": ("a",)}},
    time=4,
)
assert initial.shape == ("a", "b")
assert initial.as_mapping() == {("a",): 1, ("b",): 0}
```

By default, `shape` lists the addresses in input order. Supply an explicit
tuple to choose their enumeration order. Pass `{}` for `relations` when no
named relation is needed.

## Why initialization stays separate

One [SimpleProgram](SIMPLEPROGRAM.md) can run on rows of different widths,
different patterns or different starting times. The initial State supplies
the concrete shape, values and relations. The program supplies the dynamics.

`step`, `evolve` and `rollout` check rank, complete support and Alphabet
membership when the program and State meet. A [relation Neighborhood](NEIGHBORHOODS.md)
checks its named relation when it selects addresses.
