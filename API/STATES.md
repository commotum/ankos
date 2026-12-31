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
Time must be a Python `int`, excluding booleans. For a block of length
`T = len(state)`, `state.times` is `range(start_time, start_time + T)`
and `state.time` is `start_time + T - 1`.

## Indexing and slicing

Tuple keys use absolute time. Membership tests the full coordinate.
An absent key raises `KeyError`. A slice selects positions along the time
axis, counting from zero or backwards from the end. Empty slices and steps
other than one raise `ValueError`. A bare integer or boolean raises
`TypeError`. Use `state[t,]` for a cell with no spatial axes, `state[i:i+1]`
for one time slice or `state[-1:]` for the newest slice. Iterate over
`state.times` or `reversed(state.times)`. State itself disables iteration
and reversal.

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
  zero-based Python integers with no negative wraparound. Dense support is
  implicit. An explicit support must match box order and normalizes to `None`.
- A mapped State stores a nonempty `MappingProxyType`. All keys have the
  same rank and every time covers the same spatial tuples. Explicit support
  must list them exactly once. The default order follows the keys at
  `start_time`. Complete zero-based integer boxes have shape `(T, *spatial)`
  in either representation. The single spatial address `()` gives shape
  `(T,)`. Graphs with labels and other non-box supports have shape
  `(T, len(state.support))`. Construction determines the shape once.

Cartesian addresses, including explicit support, require Python `int`
components. Booleans, floats and NumPy integers cannot stand in for them,
even when Python dictionary lookup would treat them as equal.

## Immutability

`State(...)` and `seeds.dense(...)` snapshot every external array, including
read-only views whose owner may have writable siblings. Masked arrays and
structured or void dtypes raise `TypeError`.

Dense `state.values` and `state.as_array()` each return a fresh read-only
NumPy view in O(1) time. Changing a view's shape leaves the State's
metadata intact. Dense time slices share frozen storage. Mapped slices
keep the selected keys, support and relations.

```python
import numpy as np
from ca import seeds

source = np.arange(6).reshape(2, 3).copy()
sibling = source.view()
source.setflags(write=False)
state = seeds.dense(source)
sibling[0, 0] = 99
view = state.as_array()
view.shape = (6,)
assert state[0, 0] == 0 and state.shape == (2, 3)
assert not np.shares_memory(source, state.values)
assert np.shares_memory(view, state[-1:].values)
assert not view.flags.writeable
```

Object cells, mapped values, relations, [`Constant.value`](SPACES.md#boundary-laws)
and [Rule outputs](RULES.md) use the same recursive conversions.

| Input | Stored value |
| --- | --- |
| Mapping, including a mapping proxy | Read-only proxy over a fresh dictionary |
| List, tuple or other non-string sequence | Tuple |
| Set or frozenset | Frozenset |
| `bytearray` | `bytes` |
| Nested array in a cell | Nested tuples, or the cell itself for a 0D array |
| NumPy boolean, integer, floating, complex, text or bytes scalar | Corresponding Python scalar |

Scalar reads use these same Python types. NumPy temporal scalars retain
their units and `NaT`. Extended-precision numbers stay in NumPy when a
Python scalar would lose precision. Supply immutable custom objects.
Deliberately changing array owners, using `setflags(write=True)` or
`ctypes` to bypass protection, and mutating opaque objects are unsupported.

## Conversions and equality

`state.as_array()` returns a view for dense storage. For a mapping it builds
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
types, independent of support order. It compares tuples, mappings and
frozensets recursively. NaNs match other NaNs, and complex numbers compare
real and imaginary parts separately. A missing temporal value matches
`NaT` of the same kind. States are unhashable. Their repr summarizes the
time range, shape and storage. Pickling restores the complete read-only
block for picklable cells and relations.

[Seeds](SEEDS.md) build initial States. [Execution](EPISODE.md) requires
exactly `program.history` slices.
