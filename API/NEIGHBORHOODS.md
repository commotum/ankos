# Neighborhoods

## Definition

A Neighborhood selects ordered spacetime addresses for one successor
value. Use a tuple of relative offsets or a callable
`(source, state) -> tuple[Coordinate, ...]`.

`neighborhoods.resolve(neighborhood, source, state)` starts from
`(state.time, *spatial)`. Each result has the same rank as the source.
[Space](SPACES.md) resolves exterior spatial reads. The [Rule](RULES.md)
receives values in address order, including duplicates.

## Offsets and history

Each offset has `space.ndim` components. Its first component `dt` is an
integer at most zero, excluding booleans. Adding `dt=0` reads the newest
time, and `dt=-1` reads the previous time. Both `history_depth` and
`resolve` check every `dt` even when called outside a SimpleProgram.

```python
from ca import neighborhoods, seeds

state = seeds.dense([[1, 0, 0], [0, 1, 0]], start_time=3)
offsets = ((0, -1), (0, 0), (0, 1), (-1, 0))
reads = neighborhoods.resolve(offsets, (4, 0), state)
assert reads == ((4, -1), (4, 0), (4, 1), (3, 0))
assert neighborhoods.history_depth(offsets) == 2
```

`neighborhoods.history_depth(neighborhood)` gives `program.history`.
For offsets it returns `1 - min(dt)`. An empty tuple selects no reads and
requires one slice. For a callable the default is one. An explicit
`.history` must be a positive integer, excluding booleans.

## Builders

```text
neighborhoods.ball(spatial_ndim, radius, *, dt=0, metric=selector.taxicab)
neighborhoods.shell(spatial_ndim, radius, *, dt=0, metric=selector.taxicab, thickness=1)
neighborhoods.lags(*dts, spatial_ndim=0)
```

Both lattice builders emit spatial offsets in lexicographic order and
prepend `dt` to each one. Only spatial components contribute to distance.
`spatial_ndim` is a nonnegative integer. `lags` supplies zero spatial
displacement for each relative time in order.

A ball includes every offset with `distance <= radius`. A shell uses
`radius - thickness < distance <= radius` for every metric. The default
thickness is one distance unit. The center belongs to the shell when
`thickness > radius`, including at radius zero. Both sizes must be finite
real numbers, excluding booleans. The radius must be nonnegative and the
thickness must be positive.

```python
from ca import neighborhoods, selector

current = neighborhoods.ball(1, 1)
previous = neighborhoods.ball(1, 0, dt=-1)
assert current == ((0, -1), (0, 0), (0, 1))
assert previous == neighborhoods.lags(-1, spatial_ndim=1) == ((-1, 0),)
assert neighborhoods.history_depth(current + previous) == 2
assert neighborhoods.lags(0, -1, -2) == ((0,), (-1,), (-2,))
assert neighborhoods.shell(1, 1, dt=-2) == ((-2, -1), (-2, 1))
assert len(neighborhoods.ball(2, 1, metric=selector.chebyshev)) == 9
assert neighborhoods.shell(2, 0, dt=-1) == ((-1, 0, 0),)

ring = neighborhoods.shell(2, 2, metric=selector.euclidean)
assert len(ring) == 8 and (0, 1, 1) in ring
assert len(neighborhoods.shell(2, 3, metric=selector.euclidean)) == 16
assert len(neighborhoods.shell(2, 3, metric=selector.euclidean, thickness=2)) == 24
```

## Metric predicates

```text
selector.within_radius(radius, *, metric=selector.taxicab, center=None)
selector.on_shell(radius, *, metric=selector.taxicab, center=None, thickness=1)
selector.at_distance(radius, *, metric=selector.taxicab, center=None)
```

`within_radius` and `on_shell` use the same bounds as the builders.
Each predicate measures the displacement from `center`, which defaults
to the origin. Supply coordinates of the same rank as the center.
`selector.select` preserves input order and duplicates.

For the previous exact-distance behavior, use `selector.at_distance`.
It compares the distance to the requested radius with `math.isclose`.
For example, only four lattice sites lie exactly two Euclidean units
from the center. The other four sites in the shell lie at distance √2.

```python
from ca import selector

points = ((2, 2), (1, 2), (3, 1))
ring = selector.on_shell(2, metric=selector.euclidean, center=(1, 1))
exact = selector.at_distance(2, metric=selector.euclidean, center=(1, 1))
assert selector.select(points, ring) == ((2, 2), (3, 1))
assert selector.select(points, exact) == ((3, 1),)
```

## Address functions

A callable receives the full source and [State](STATES.md). It returns
absolute spacetime tuples. Each time must be an integer in the inclusive
range from `state.start_time` through `source[0]`.
`neighborhoods.current(source, state)` returns `(source,)`.

`neighborhoods.relation(name)` follows an ordered relation from `(t, v)`
at the same time. The name is a nonempty string. The mapping in
`state.relations` must define every realized vertex exactly once and all
targets must be realized vertices. Each row must be an ordered, replayable
sequence of targets. State freezes rows such as lists and ranges to tuples
and preserves duplicates. Use an empty tuple for a vertex with no targets.
Sets, frozensets, mappings, `None` and one-shot iterators raise `TypeError`
when the relation is used. A step validates the full relation once, then
reads each row in order. `neighborhoods.adjacent` selects the relation
named `"adjacent"` and has history one.

```python
from ca import neighborhoods, seeds, selector

def previous_neighbors(source, state):
    t, v = source
    return selector.follow_relation((t - 1, v), state.relations["adjacent"])

previous_neighbors.history = 2
state = seeds.relational(
    {(3, "a"): 0, (3, "b"): 1, (4, "a"): 1, (4, "b"): 0},
    {"adjacent": {"a": ("b",), "b": ("a", "b")}},
)
source = (4, "b")
assert neighborhoods.resolve(neighborhoods.adjacent, source, state) == ((4, "a"), (4, "b"))
assert neighborhoods.resolve(previous_neighbors, source, state) == ((3, "a"), (3, "b"))
```
