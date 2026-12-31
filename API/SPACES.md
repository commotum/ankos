# Spaces

## Definition

`Space(axes, boundary, coordinates)` is a frozen record. It defines how to
enumerate spatial sites and resolve exterior reads.

- `axes: tuple[str, ...]` has unique names and begins with `"t"`.
- `boundary: Boundary` selects the exterior-read law.
- `coordinates(state)` returns the ordered spatial tuples for one time slice.

`space.ndim == len(space.axes)` counts all axes. A spatial tuple has
`space.spatial_ndim == space.ndim - 1` components. A [State](STATES.md)
supplies the concrete support and time range.

| `space.axes` | Spatial tuple | State key |
| --- | --- | --- |
| `("t",)` | `()` | `(t,)` |
| `("t", "x")` | `(x,)` | `(t, x)` |
| `("t", "x", "y")` | `(x, y)` | `(t, x, y)` |
| `("t", "v")` | `(v,)` | `(t, v)` |

## Constructors

```text
spaces.cartesian(axes, *, boundary=None) -> Space
spaces.relational(axes=("t", "v"), *, boundary=None) -> Space
```

`spaces.cartesian` uses `spaces.box_coordinates(state)`. It enumerates
the zero-based spatial box with the last axis varying fastest. Dense
dimensions come from `state.shape[1:]`. A mapped box must cover every
spatial point and has the same shape as a dense box. With no spatial
axes the result is `((),)`.

`spaces.relational` requires two axes. It uses
`spaces.relation_coordinates(state)` to return `state.support` in order,
one `(vertex,)` tuple per realized vertex. A custom enumerator must give
unique spatial tuples of rank `space.spatial_ndim` and the same support
on the whole window and each individual slice. Execution checks this for
successors as well as the initial window. It visits points in enumeration
order, preserves the input storage type and stores dense results in box order.

```python
from ca import Constant, Wrap, seeds, spaces

line = spaces.cartesian(("t", "x"), boundary=Constant(0))
ring = spaces.cartesian(("t", "x"), boundary=Wrap())
row = seeds.dense([[0, 0, 1]], start_time=4)
assert line.coordinates(row) == ((0,), (1,), (2,))
assert spaces.read(line, row, (4, -1)) == 0
assert spaces.read(ring, row, (4, -1)) == 1

vertices = spaces.relational()
state = seeds.relational({(0, "b"): 0, (0, "a"): 1})
assert vertices.coordinates(state) == (("b",), ("a",))
```

## Boundary laws

Import `Boundary` from `ca.core` or `ca.core.spaces`. Both `ca` and `ca.core`
export the five frozen records in the union.

```text
Boundary = Constant | Wrap | Edge | Reflect | Symmetric | None
```

The Cartesian defaults match the corresponding `numpy.pad` modes. Both
Space constructors default to `None`, which raises `KeyError` on exterior reads.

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
    space = spaces.cartesian(("t", "x"), boundary=boundary)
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
