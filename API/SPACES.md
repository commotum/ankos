# Spaces

## Definition

`Space(spatial_ndim, boundary, coordinates)` is a frozen record.

- `spatial_ndim` is a nonnegative Python integer counting the spatial components.
- `boundary` selects the exterior-read law.
- `coordinates(state)` returns the ordered spatial tuples for one time slice.

A full coordinate starts with time, so `space.ndim == 1 + space.spatial_ndim`.
A [State](STATES.md) supplies the concrete support and time range.

| Space | Spatial rank | Spatial address | State key |
| --- | --- | --- | --- |
| `spaces.cartesian(0)` | 0 | `()` | `(t,)` |
| `spaces.cartesian(1)` | 1 | `(i,)` | `(t, i)` |
| `spaces.cartesian(2)` | 2 | `(i, j)` | `(t, i, j)` |
| `spaces.relational()` | 1 | `(vertex,)` | `(t, vertex)` |

## Constructors

```text
spaces.cartesian(spatial_ndim, *, boundary=None) -> Space
spaces.relational(*, boundary=None) -> Space
```

`spaces.cartesian` uses `spaces.box_coordinates(state)`. It enumerates
the zero-based spatial box in row-major order, with the last index varying
fastest. Dense dimensions come from `state.shape[1:]`. A mapped box must
cover every spatial point and has the same shape as a dense box. At
spatial rank zero the result is `((),)`.

`spaces.relational()` uses `spaces.relation_coordinates(state)` to return
`state.support` in order, one `(vertex,)` tuple per realized vertex. It has
the same spatial rank as a line. Its vertices can be arbitrary identifiers
with connectivity supplied through `state.relations`.

A custom enumerator must give unique spatial tuples of rank
`space.spatial_ndim` and the same support on the whole window and each
individual slice. Execution checks this for successors as well as the
initial window. It visits points in enumeration order, preserves the input
storage type and stores dense results in box order.

```python
from ca import Constant, Wrap, seeds, spaces

line = spaces.cartesian(1, boundary=Constant(0))
ring = spaces.cartesian(1, boundary=Wrap())
row = seeds.dense([[0, 0, 1]], start_time=4)
assert line.coordinates(row) == ((0,), (1,), (2,))
assert spaces.read(line, row, (4, -1)) == 0
assert spaces.read(ring, row, (4, -1)) == 1

vertices = spaces.relational()
state = seeds.relational({(0, "b"): 0, (0, "a"): 1})
assert vertices.coordinates(state) == (("b",), ("a",))
```

## Order and optional names

The constructor takes a spatial rank in place of the old axis-name tuple.
For a grid with shape `(T, 9, 15)`, the offset `(0, 1, 0)` advances by 15
entries in a flattened slice. The offset `(0, 0, 1)` advances by one.
Changing display labels leaves the order and program identity unchanged.

Selectors can use indices directly. For a named selector, pass labels in
the order of the tuples it receives. Include time for full coordinates.

```python
from ca import selector, spaces

grid = spaces.cartesian(spatial_ndim=2)
assert grid.ndim == 3
second_row = selector.axis_equal(1, 1)
named = selector.axis_equal("row", 1, axes=("t", "row", "column"))
assert second_row((4, 1, 0)) and named((4, 1, 0))
```

## Boundary laws

Import `Boundary` from `ca.core` or `ca.core.spaces`. Both `ca` and `ca.core`
export the five frozen records in the union.

```text
Boundary = Constant | Wrap | Edge | Reflect | Symmetric | None
```

The Cartesian defaults match the corresponding `numpy.pad` modes. Both
Space constructors default to `None`, which raises `KeyError` on exterior reads.
For vertex addresses, use `None`, a constant, or a custom normalization
that resolves exterior reads to realized vertices.

| Boundary | Helper | NumPy mode | Default exterior read |
| --- | --- | --- | --- |
| `Constant(value)` | `spaces.constant(value)` | `constant` with `constant_values=value` | Return the same value at every exterior address. |
| `Wrap(normalize=box_wrap)` | `spaces.wrap()` | `wrap` | Reduce each index modulo the axis size. |
| `Edge(normalize=box_edge)` | `spaces.edge()` | `edge` | Repeat the nearest edge cell. |
| `Reflect(normalize=box_reflect)` | `spaces.reflect()` | `reflect` | Mirror through the center of the edge cell, excluding it. |
| `Symmetric(normalize=box_symmetric)` | `spaces.symmetric()` | `symmetric` | Mirror across the outer boundary of the edge cell, including it. |

Read two exterior cells on either side of a five-cell row.

```python
from ca import Constant, Edge, Reflect, Symmetric, Wrap, seeds, spaces

row = seeds.dense([list("ABCDE")])

def exterior(boundary):
    space = spaces.cartesian(1, boundary=boundary)
    return [spaces.read(space, row, (0, x)) for x in (-2, -1, 5, 6)]

assert exterior(Constant(0)) == [0, 0, 0, 0]
assert exterior(Wrap()) == ["D", "E", "A", "B"]
assert exterior(Edge()) == ["A", "A", "E", "E"]
assert exterior(Reflect()) == ["C", "B", "D", "C"]
assert exterior(Symmetric()) == ["B", "A", "E", "D"]
```

`Constant` freezes its value using the [State cell rules](STATES.md).
For example, `Constant(np.int8(127)).value` is the Python integer `127`.
[SimpleProgram](SIMPLEPROGRAM.md) checks the frozen value against its
Alphabet. NumPy gathers mixed categories into object arrays so that an
exterior `0.5` leaves interior integers intact.

`spaces.box_wrap`, `spaces.box_edge`, `spaces.box_reflect` and
`spaces.box_symmetric` apply independently to each spatial axis, including
at corners. They map a single-cell axis to index `0` and an empty spatial
tuple to `()`. For an axis of size `n > 1`, both reflections use NumPy's
default even reflection. The period is `2 * n - 2` for `Reflect` and
`2 * n` for `Symmetric`.

`Wrap`, `Edge`, `Reflect`, `Symmetric` and their helpers accept a custom
callable `normalize(spatial, state)`. It must return a realized spatial tuple.
The read keeps its original time. Custom normalization uses the
[Python backend](EPISODE.md#backends).

## Reads

`spaces.read(space, state, coordinate)` takes a full `(t, *spatial)`
tuple of rank `space.ndim`. It checks integer time first. A time outside
`state.times` raises `KeyError` under every boundary law. A wrong rank,
invalid time type, missing value at a realized point or failed spatial
normalization raises `ValueError`.

After the time check, Cartesian reads require Python `int` spatial
components on both dense and mapped States. Floats, booleans and NumPy
integers raise `TypeError` before lookup or boundary handling, even for
`Constant` and `None`.

[Neighborhood](NEIGHBORHOODS.md) selects the addresses. Space resolves the
reads. [Rule](RULES.md) receives the values in the selected order.
