# Neighborhoods

## Definition

A Neighborhood selects the ordered spatial addresses read for one successor
value. Use a flat tuple of spatial offsets or a callable
`(spatial, state) -> tuple[spatial_address, ...]`.

`neighborhoods.resolve(neighborhood, spatial_source, state)` returns a tuple
of addresses with the same rank as `spatial_source`. Resolution is entirely
spatial. The current time is available as `state.time`.

## Relative offsets

Each offset has `len(space.axes) - 1` components. The resolver adds each
offset to the source in order. Left, self and right on a t+1D Space give
three one-component addresses.

```python
from ca import neighborhoods, seeds

state = seeds.dense([0, 1, 0], time=4)
offsets = ((-1,), (0,), (1,))
reads = neighborhoods.resolve(offsets, (0,), state)
assert reads == ((-1,), (0,), (1,))
```

The first address above is exterior. [Space](SPACES.md) resolves that read
through its boundary law. The [Rule](RULES.md) receives the resulting values
in Neighborhood order. An empty offset tuple selects no reads.

## Metric neighborhoods

```text
neighborhoods.ball(spatial_rank, radius, *, metric=selector.taxicab)
neighborhoods.shell(spatial_rank, radius, *, metric=selector.taxicab)
```

Both return ordered tuples of lattice offsets. A ball includes offsets
within the radius. A shell selects offsets at the radius using
`math.isclose`. Rank and radius must be nonnegative.

```python
from ca import neighborhoods, selector

assert neighborhoods.shell(2, 1) == ((-1, 0), (0, -1), (0, 1), (1, 0))
assert len(neighborhoods.ball(2, 1, metric=selector.chebyshev)) == 9
```

`ca.selector` supplies taxicab, Euclidean and Chebyshev metrics, predicates,
filtering, translation, relation following and ordering.

## Address functions

A callable receives the spatial source and the current [State](STATES.md).
It returns absolute spatial addresses. `neighborhoods.current(source, state)`
returns `(source,)`.

`neighborhoods.relation(name)` builds a callable for a nonempty relation
name. `neighborhoods.adjacent` is `neighborhoods.relation("adjacent")`.

```python
from ca import neighborhoods, seeds

state = seeds.relational(
    {"a": 0, "b": 1, "c": 0},
    {"adjacent": {"a": ("b",), "b": ("c", "a"), "c": ("b",)}},
)
reads = neighborhoods.resolve(neighborhoods.adjacent, ("b",), state)
assert reads == (("c",), ("a",))
```

For a source `(address,)`, the named mapping in `state.relations` must
define every realized address exactly once. The selector follows the
source's targets in order and rejects targets outside the State's support.
These checks run when the relation is used.
