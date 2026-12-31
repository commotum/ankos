# States

## Definition

A `State` is an immutable block of consecutive times with the same spatial
support at every time.

```text
State(start_time, values, support=None, relations=...)
```

| Field | Type | Meaning |
| --- | --- | --- |
| `start_time` | `int` | Oldest absolute time, possibly negative |
| `values` | `np.ndarray` or `Mapping[Coordinate, object]` | One value per spacetime coordinate |
| `support` | `tuple[Coordinate, ...]` or `None` | Ordered spatial tuples for mapped values |
| `relations` | `Mapping[str, object]` | Named relation data, empty by default |

`Coordinate` is `tuple[object, ...]`. A State key is `(t, *spatial)`.
Time must be an integer, excluding booleans. For a block of length
`T = len(state)`, `state.times` is `range(start_time, start_time + T)`
and `state.time` is `start_time + T - 1`.

## Indexing and slicing

Tuple keys use absolute time. Membership tests the full coordinate.
An absent key raises `KeyError`. A slice selects positions along the time
axis, counting from zero or backwards from the end. Empty slices and steps
other than one raise `ValueError`.

```python
from ca import seeds

state = seeds.dense([[0, 1], [1, 0], [1, 1]], start_time=-1)
assert state.shape == (3, 2) and len(state) == 3
assert state.times == range(-1, 2) and state.time == 1
assert (-1, 0) in state and state[-1, 0] == 0
assert (0, -1) not in state
assert state[-1:].as_mapping() == {(1, 0): 1, (1, 1): 1}
assert state[1:].start_time == 0
```

## Storage

- A dense State has `state.is_dense == True`. Its read-only array has
  `state.shape == (T, *spatial)`. All sizes are positive. A system with no
  spatial axes has shape `(T,)` and keys `(t,)`. Spatial indices are
  zero-based integers with no negative wraparound. Dense support is
  implicit. An explicit support must match box order and normalizes to `None`.
- A mapped State stores a nonempty `MappingProxyType`. All keys have the
  same rank and every time covers the same spatial tuples. Explicit support
  must list them exactly once. The default order follows the keys at
  `start_time`. The shape is `(T, len(state.support))`.

State copies writable arrays and views with a writable base. It can reuse
read-only storage when every cell is frozen. Mappings become read-only
proxies, lists and tuples become tuples, and sets become frozensets. This
also applies inside relations and object-array cells. Dense time slices
are read-only views. Mapped slices keep the selected keys, support and
relations.

## Conversions and equality

`state.as_array()` returns the dense array directly. For a mapping it builds
a read-only array in Cartesian order. The spatial coordinates must cover a
complete zero-based box, or it raises `ValueError`. `state.as_mapping()`
returns the backing mapping directly or builds a read-only mapping from a
dense array. Array row zero corresponds to the absolute time
`state.start_time` in the mapping.

```python
from ca import State, seeds

mapped = State(2, {(2, 1): 0, (2, 0): 1, (3, 0): 0, (3, 1): 1})
assert mapped == seeds.dense([[1, 0], [0, 1]], start_time=2)
assert mapped.as_mapping() is mapped.values
assert mapped.as_array().tolist() == [[1, 0], [0, 1]]
```

Equality compares times, relations, coordinates and values across storage
types. States are unhashable. Pickling preserves the complete block and
restores read-only storage for picklable cells and relations.

[Seeds](SEEDS.md) build initial States. [Execution](EPISODE.md) requires
exactly `program.history` slices.
