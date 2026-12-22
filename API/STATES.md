# States

## Definition

A `State` is one complete, immutable spatial slice at one explicit time.

```text
State(time, shape, values, relations=...)
```

| Field | Type | Meaning |
| --- | --- | --- |
| `time` | `int` | The time of this slice |
| `shape` | `object` | Dimensions or support interpreted by Space |
| `values` | `np.ndarray` or `Mapping[Coordinate, object]` | One value per spatial coordinate |
| `relations` | `Mapping[str, object]` | Named relation data, empty by default |

`Coordinate` is `tuple[object, ...]`. State stores time once in `state.time`.
Both `state[coordinate]` and `coordinate in state` use spatial tuples. Time
may be negative. Boolean times are invalid.

```python
from ca import seeds

state = seeds.dense([0, 1, 0], time=7)
assert state.shape == (3,)
assert (1,) in state and state[(1,)] == 1
assert state.as_mapping() == {(0,): 0, (1,): 1, (2,): 0}
assert state.spacetime_values() == {(7, 0): 0, (7, 1): 1, (7, 2): 0}
```

## Storage

- **Dense.** `state.is_dense` is true. `values` is a read-only NumPy array.
  Its shape must match the tuple of positive integer dimensions in `shape`.
  A scalar has shape `()` and one address `()`. Dense indexing requires one
  in-bounds, zero-based integer per axis. Negative indices raise `KeyError`.
- **Mapping.** `state.is_dense` is false. State copies a nonempty mapping
  with tuple keys into an immutable `MappingProxyType`. This works for
  relational and custom Spaces as well as Cartesian boxes. Execution checks
  the keys against the support enumerated by Space.

State copies writable arrays and can reuse read-only arrays. It freezes
ordinary containers in shape, relations, mapping values and object-array
cells. Mappings become read-only proxies, lists and tuples become tuples,
and sets become frozensets. Freezing cells can require a copy even when the
object array is read-only.

## Conversions

- `state.as_array()` returns the dense array directly. For a mapping it
  builds a read-only array in box order. The shape must describe a Cartesian
  box and the keys must cover it exactly, or this raises `ValueError`.
- `state.as_mapping()` returns the backing mapping directly or builds a
  read-only spatial mapping from the dense array.
- `state.spacetime_values()` builds a read-only mapping with keys
  `(state.time, *spatial)`.

Equality compares time, shape, relations and cell values across both
representations. States are unhashable.

```python
from ca import State, seeds

mapped = State(time=2, shape=(2,), values={(0,): 1, (1,): 0})
assert mapped == seeds.dense([1, 0], time=2)
assert mapped.as_mapping() is mapped.values
assert mapped.as_array().tolist() == [1, 0]
```

[Seeds](SEEDS.md) build initial States. [Execution](EPISODE.md) can resume
from any compatible State.
