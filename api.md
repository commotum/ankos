# ANKoS API

A [SimpleProgram](API/SIMPLEPROGRAM.md) specifies the dynamics. A
[State](API/STATES.md) stores a block of consecutive times. An
[Episode](API/EPISODE.md) records the program and one State containing
the entire run.

```text
Space(spatial_ndim, boundary, coordinates)
SimpleProgram(space, alphabet, neighborhood, rule)
State(start_time, values, support=None, relations=...)
Episode(program, data)
```

Time is the first axis. Coordinates are `(t, *spatial)` and fixed offsets
are `(dt, *displacement)`. For every fixed offset on a dense Cartesian box,

```text
len(offset) == 1 + space.spatial_ndim == space.ndim == state.values.ndim
```

```python
from ca import evolve, rollout, seeds, step
from ca.catalog.automata import elementary_ca

program = elementary_ca.program(30)
initial = seeds.dense([[0, 0, 1, 0, 0]], start_time=7)
episode = rollout(program, initial, limit=2)

assert program.history == 1
assert episode.program is program
assert episode.times == range(7, 10)
assert episode.shape == (3, 5)
assert (8, 1) in episode and episode[8, 1] == 1
assert episode[:1] == initial
assert episode[1:2] == step(program, initial)

stream = evolve(program, initial)
assert next(stream) is initial
assert next(stream) == episode[1:2]
```

## Program values

| Field | Representation | Meaning |
| --- | --- | --- |
| [space](API/SPACES.md) | `Space(spatial_ndim, boundary, coordinates)` | Spatial rank, enumeration and exterior reads |
| [alphabet](API/ALPHABETS.md) | Membership container or predicate | Values admitted at each coordinate |
| [neighborhood](API/NEIGHBORHOODS.md) | Tuple of spacetime offsets or callable | Ordered read addresses |
| [rule](API/RULES.md) | Plain callable or named `Rule` | One new value for the observed tuple |

`space.spatial_ndim` counts the ordered components after time.
`space.coordinates(state)` enumerates spatial tuples for one slice.
`spaces.cartesian(n)` uses a zero-based box of spatial rank `n`.
`spaces.relational()` uses one component per address, the vertex identifier.
Cartesian reads require Python integers, excluding booleans, on
every axis. Custom Spaces must enumerate unique, rank-matching addresses on
every window and slice.

Both constructors accept `Boundary = Constant | Wrap | Edge | Reflect | Symmetric | None`.
The default `None` raises `KeyError` on exterior reads. The five built-in
[Cartesian boundaries](API/SPACES.md#boundary-laws) follow the corresponding
`numpy.pad` modes. `Reflect()` excludes the edge cell from the reflection.
`Symmetric()` includes it.

At source `(state.time, *spatial)`, `neighborhoods.resolve` adds the offsets
in order or calls `neighborhood(source, state)`. Each `dt` is an integer
at most zero. `dt=0` reads the newest slice. `dt=-1` reads its predecessor.
`spaces.read(space, state, coordinate)` checks time before applying any
spatial boundary. The Rule receives the resulting values in read order.
`Constant.value` and Rule outputs undergo the same scalar conversion and
recursive freezing as [State cells](API/STATES.md) before Alphabet checks.

[`neighborhoods.shell`](API/NEIGHBORHOODS.md#builders) and `selector.on_shell`
select `radius - thickness < distance <= radius` for every metric. The
keyword-only `thickness` defaults to one. For exact-distance selection
use [`selector.at_distance`](API/NEIGHBORHOODS.md#metric-predicates).

`program.history` is the required window length `H`. For fixed offsets it is
one minus the smallest `dt`, or one for an empty tuple. A callable can set
a positive integer `.history` and otherwise uses one.

## Seeds and indexing

```text
seeds.dense(values, *, start_time=0, relations=...) -> State
seeds.relational(values, relations=..., *, vertices=None, start_time=None) -> State
```

[Dense seeds](API/SEEDS.md) take a rectangular sequence or NumPy array of
shape `(T, *spatial)`, oldest first. Pass NumPy arrays directly. Relational
seeds take a mapping keyed by `(t, v)` with the same vertices at each time.
The earliest key supplies the default start time. Both builders default
to empty relations. Named relation rows are ordered, replayable sequences.

`len(state)` counts time slices. `state.time` is the newest absolute time.
Tuple keys use absolute coordinates. Slices use relative positions and
return nonempty States with unit stride. Use `state[t,]` for a 0D cell.
States and Episodes are unhashable and reject bare integer indexing,
iteration and reversal. Iterate over `state.times` or `episode.times`.

Dense and complete mapped boxes share shape `(T, *spatial)`. Non-box
support gives `(T, len(state.support))`. Public inputs are detached, even
read-only arrays. Dense `values` and `as_array()` return fresh read-only
views sharing frozen storage. Mapped boxes materialize an array on demand.
`as_mapping()` returns an immutable mapping with spacetime keys.
Episode delegates these operations, coordinate membership and State
properties to `episode.data`.

## Execution

```text
step(program, state, *, backend="auto") -> State
evolve(program, initial, *, backend="auto") -> Iterator[State]
rollout(program, initial, limit, *, backend="auto") -> Episode
```

Each operation checks for exactly `H` slices, compatible rank and support,
and Alphabet membership. `step` drops the oldest slice and appends one at
`state.time + 1`. `evolve` yields the initial window and advances on demand.
`rollout` records `H + limit` slices. With zero steps, `episode.data is initial`.
Direct `Episode(program, data)` checks the same rank, support and Alphabet
requirements and accepts at least `H` slices.

```python
from ca import SimpleProgram, neighborhoods, rollout, seeds, spaces

program = SimpleProgram(
    spaces.cartesian(0),
    range(97),
    neighborhoods.lags(0, -1),
    lambda observed: sum(observed) % 97,
)
initial = seeds.dense([2, 3], start_time=-1)
episode = rollout(program, initial, 2)

H = program.history
assert H == 2 and episode.as_array().tolist() == [2, 3, 5, 8]
assert episode[-H:].start_time == 1
assert rollout(program, episode[-H:], 1).as_array().tolist() == [5, 8, 13]
```

`backend="auto"` uses NumPy for dense Cartesian arrays with integer offsets
and built-in boundary handling. Other inputs use Python. `"numpy"` requires
eligibility. `"python"` always uses scalar reads and Rules. NumPy gathers
`(K, *spatial)` reads for `K` offsets. A vectorized Rule returns one array of
shape `spatial`. Execution snapshots hook outputs. A timeline widens dtypes
losslessly within a scalar category. Mixed categories such as integers
and floats use object storage so resuming preserves cell types.

See [execution](API/EPISODE.md) for backend details, [presets](API/PRESET.md)
for catalog sources and [API/README.md](API/README.md) for the full index.
