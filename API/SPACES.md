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
`Boundary = Fixed | Periodic | None`. Both boundary records are exported by `ca`.

| Boundary | Helper | Exterior read |
| --- | --- | --- |
| `Fixed(value)` | `spaces.fixed(value)` | Return `value`, which must belong to the program's Alphabet. |
| `Periodic(normalize=box_wrap)` | `spaces.periodic(normalize=spaces.box_wrap)` | Read the address returned by `normalize(address, state)`. |
| `None` | Default for both Space constructors | Strict. Raise `KeyError`. |

`Periodic()` and `spaces.periodic()` use `spaces.box_wrap(address, state)`,
which wraps each integer component modulo its axis size. A custom normalizer
must return an address present in the State. Custom normalization uses the
[Python backend](EPISODE.md).

## Reads

`spaces.read(space, state, coordinate)` takes a spatial tuple and returns the
value at that address, applying the boundary law for exterior reads. A
wrong-rank address, a missing value inside the enumerated support or an
unresolved periodic target raises `ValueError`.

[Neighborhood](NEIGHBORHOODS.md) selects the addresses. Space resolves the
reads. [Rule](RULES.md) receives the values in the selected order.
