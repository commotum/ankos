# Spaces

## Definition

`Space(axes, boundary, coordinates)` is a frozen record. It defines how to
enumerate spatial coordinates and resolve exterior reads.

- `axes: tuple[str, ...]` has unique names and begins with `"t"`.
- `boundary: Boundary` selects the exterior-read law.
- `coordinates(state)` returns the ordered tuple of realized spatial addresses.

A [State](STATES.md) supplies the concrete shape and stores time once. A
spatial address has rank `len(space.axes) - 1`.

| `space.axes` | Spatial address | Key in `state.spacetime_values()` |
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

`spaces.cartesian` uses `spaces.box_coordinates(state)`. It enumerates the
zero-based box given by `state.shape`, with the last axis varying fastest.

`spaces.relational` uses `spaces.relation_coordinates(state)`. It returns
`(address,)` for each address in the shape tuple or each key in a shape
mapping, in order. Support must be nonempty and unique. Use one spatial
axis for this enumeration.

```python
from ca import Fixed, Periodic, seeds, spaces

line = spaces.cartesian(("t", "x"), boundary=Fixed(0))
ring = spaces.cartesian(("t", "x"), boundary=Periodic())
row = seeds.dense([0, 0, 1])
assert line.coordinates(row) == ((0,), (1,), (2,))
assert spaces.read(line, row, (-1,)) == 0
assert spaces.read(ring, row, (-1,)) == 1

vertices = spaces.relational()
state = seeds.relational({"b": 0, "a": 1}, {})
assert vertices.coordinates(state) == (("b",), ("a",))
```

## Boundary laws

Import `Boundary` from `ca.core` or `ca.core.spaces`. The alias is
`Boundary = Fixed | Periodic | Reflective | Clamp | None`. Both `ca` and
`ca.core` export all four boundary records.

| Boundary | Helper | Default exterior read |
| --- | --- | --- |
| `Fixed(value)` | `spaces.fixed(value)` | Return `value`, which must belong to the program's Alphabet. |
| `Periodic(normalize=box_wrap)` | `spaces.periodic(normalize=spaces.box_wrap)` | Wrap each component modulo its axis size. |
| `Reflective(normalize=box_reflect)` | `spaces.reflective(normalize=spaces.box_reflect)` | Mirror across the edge cell without repeating it. |
| `Clamp(normalize=box_clamp)` | `spaces.clamp(normalize=spaces.box_clamp)` | Repeat the nearest edge cell. |
| `None` | Default for both Space constructors | Strict. Raise `KeyError`. |

The box normalizers apply independently along each axis, including at
corners. They require one integer per axis, excluding booleans. An axis
of size one always maps to index `0`. For size `n > 1`, `spaces.box_reflect`
uses whole-sample reflection with period `2 * n - 2`, matching NumPy's
`mode="reflect"`. `spaces.box_clamp` limits indices to `0` through `n - 1`,
matching `mode="edge"`.

```python
from ca import Clamp, Reflective, seeds, spaces

row = seeds.dense(["a", "b", "c", "d"])

def exterior(boundary):
    space = spaces.cartesian(("t", "x"), boundary=boundary)
    return [spaces.read(space, row, (x,)) for x in (-1, -2, -3, 4, 5, 6)]

assert exterior(Reflective()) == ["b", "c", "d", "c", "b", "a"]
assert exterior(Clamp()) == ["a", "a", "a", "d", "d", "d"]
```

`Periodic`, `Reflective` and `Clamp` also accept a custom callable
`normalize(address, state)`. It must return an address present in the State.
Custom normalization uses the [Python backend](EPISODE.md).

## Reads

`spaces.read(space, state, coordinate)` takes a spatial tuple and returns the
value at that address, applying the boundary law for exterior reads. A
wrong-rank address, a missing value inside the enumerated support or a
normalized address outside the State raises `ValueError`.

[Neighborhood](NEIGHBORHOODS.md) selects the addresses. Space resolves the
reads. [Rule](RULES.md) receives the values in the selected order.
