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
from ca import Fixed, Periodic, seeds, spaces

line = spaces.cartesian(("t", "x"), boundary=Fixed(0))
ring = spaces.cartesian(("t", "x"), boundary=Periodic())
row = seeds.dense([[0, 0, 1]], start_time=4)
assert line.coordinates(row) == ((0,), (1,), (2,))
assert spaces.read(line, row, (4, -1)) == 0
assert spaces.read(ring, row, (4, -1)) == 1

vertices = spaces.relational()
state = seeds.relational({(0, "b"): 0, (0, "a"): 1})
assert vertices.coordinates(state) == (("b",), ("a",))
```

## Boundary laws

Import `Boundary` from `ca.core` or `ca.core.spaces`. The alias is
`Boundary = Fixed | Periodic | Reflective | Clamp | None`. Both `ca` and
`ca.core` export all four boundary records.

| Boundary | Helper | Default exterior read |
| --- | --- | --- |
| `Fixed(value)` | `spaces.fixed(value)` | Return `value`, which must belong to the program's Alphabet. |
| `Periodic(normalize=box_wrap)` | `spaces.periodic()` | Wrap each spatial component modulo its axis size. |
| `Reflective(normalize=box_reflect)` | `spaces.reflective()` | Mirror across the edge cell without repeating it. |
| `Clamp(normalize=box_clamp)` | `spaces.clamp()` | Repeat the nearest edge cell. |
| `None` | Default for both Space constructors | Raise `KeyError`. |

`Fixed` snapshots and freezes its value using the [State cell rules](STATES.md).
For example, `Fixed(np.int8(127)).value` is the Python integer `127`.
NumPy gathers mixed categories into object arrays so that an exterior
`0.5` leaves interior integers intact.

The box normalizers apply independently along each spatial axis, including
at corners. They require integer components, excluding booleans. An axis
of size one always maps to index `0`. For size `n > 1`, `spaces.box_reflect`
uses whole-sample reflection with period `2 * n - 2`, matching NumPy's
`mode="reflect"`. `spaces.box_clamp` limits indices to `0` through `n - 1`,
matching `mode="edge"`.

```python
from ca import Clamp, Reflective, seeds, spaces

row = seeds.dense([["a", "b", "c", "d"]])

def exterior(boundary):
    space = spaces.cartesian(("t", "x"), boundary=boundary)
    return [spaces.read(space, row, (0, x)) for x in (-1, -2, -3, 4, 5, 6)]

assert exterior(Reflective()) == ["b", "c", "d", "c", "b", "a"]
assert exterior(Clamp()) == ["a", "a", "a", "d", "d", "d"]
```

`Periodic`, `Reflective` and `Clamp` and their helpers also accept a custom
callable `normalize(spatial, state)`. It must return a realized spatial
tuple. The read keeps its original time. Custom normalization uses the
[Python backend](EPISODE.md).

## Reads

`spaces.read(space, state, coordinate)` takes a full `(t, *spatial)`
tuple of rank `space.ndim`. It checks integer time first. A time outside
`state.times` raises `KeyError` under every boundary law. A wrong rank,
invalid time type, missing value at a realized point or failed spatial
normalization raises `ValueError`.

After the time check, Cartesian reads require Python `int` spatial
components on both dense and mapped States. Floats, booleans and NumPy
integers raise `TypeError` before lookup or boundary handling, even for
`Fixed` and `None`.

[Neighborhood](NEIGHBORHOODS.md) selects the addresses. Space resolves the
reads. [Rule](RULES.md) receives the values in the selected order.
