# ANKoS API

A `SimpleProgram` specifies the dynamics. A `State` supplies one complete
spatial slice at one explicit time. An `Episode` records the program and
the consecutive States of a finite run.

```text
SPACES        -> SPACE
ALPHABETS     -> ALPHABET
NEIGHBORHOODS -> NEIGHBORHOOD
RULES         -> RULE

SPACE + ALPHABET + NEIGHBORHOOD + RULE -> SIMPLEPROGRAM
SEEDS                                  -> STATE (initial time, usually t=0)
step(SIMPLEPROGRAM, STATE)             -> STATE (time + 1)
evolve(SIMPLEPROGRAM, STATE)           -> lazy Iterator[STATE]
rollout(SIMPLEPROGRAM, STATE, limit)   -> EPISODE(program, states)
```

## The three execution records

```text
SimpleProgram(space, alphabet, neighborhood, rule)
State(time, shape, values, relations=...)
Episode(program, states)
```

All three are frozen records. Initial conditions stay separate from
[SimpleProgram](API/SIMPLEPROGRAM.md) so one program can run from different
patterns, compatible shapes and starting times.

```python
from ca import evolve, rollout, seeds, step
from ca.catalog.automata import elementary_ca

program = elementary_ca.program(30)
initial = seeds.dense([0, 0, 1, 0, 0], time=7)
episode = rollout(program, initial, limit=2)

assert episode.program is program
assert [state.time for state in episode.states] == [7, 8, 9]
assert episode.states[1] == step(program, initial)
assert episode.to_array().shape == (3, 5)

stream = evolve(program, initial)
assert next(stream) == initial
assert next(stream) == episode.states[1]
```

## Program values

| Field | Representation | Meaning |
| --- | --- | --- |
| [space](API/SPACES.md) | `Space(axes, boundary, coordinates)` | Axes, spatial enumeration and exterior reads |
| [alphabet](API/ALPHABETS.md) | Membership container or predicate | Values admitted at each coordinate |
| [neighborhood](API/NEIGHBORHOODS.md) | Flat tuple of spatial offsets or callable | Ordered read addresses |
| [rule](API/RULES.md) | Plain callable or named `Rule` | One successor value for the observed tuple |

Space axes begin with `"t"`. `spaces.cartesian` builds a Space over a zero-based
box. `spaces.relational` builds one over ordered addresses. Both accept
`Boundary = Fixed | Periodic | Reflective | Clamp | None`.
`Fixed(value)` supplies a constant exterior. On a box, `Periodic()` wraps,
`Reflective()` mirrors across each edge cell and `Clamp()` repeats the nearest
edge cell. The corresponding helpers are `spaces.fixed(value)`,
`spaces.periodic()`, `spaces.reflective()` and `spaces.clamp()`. The default
`None` raises `KeyError` on exterior reads.

`neighborhoods.resolve(neighborhood, spatial_source, state)` translates
offsets or calls `neighborhood(spatial_source, state)`. Both forms yield
ordered spatial addresses. `spaces.read(space, state, coordinate)` resolves
each read through the boundary law. The scalar Rule receives the values in
that order.

`Rule(name, function, parameters=(), index=None, vectorized=None)` defines
a named transition. Calling `rule(observed)` invokes
`function(observed, *parameters)`. Both
`rules.lookup_table(name, table, alphabet, *, index=None)` and
`elementary_ca.rule(number)` supply scalar and vectorized implementations.

## Initial and successor States

[Seeds](API/SEEDS.md) build [States](API/STATES.md). `seeds.dense` accepts
nested values or an array. `seeds.from_array` preserves an array's shape
and dtype. `seeds.relational` accepts address values and named relations.
All three default to `time=0`.

State stores time once in `state.time`. `state.shape` describes the realized
dimensions or support. `state.values` holds a read-only `np.ndarray` for
dense grids or an immutable `MappingProxyType` keyed by spatial tuples for
general support. `state.relations` holds any named relation data.

Use `state.as_array()` for a complete Cartesian box, `state.as_mapping()` for
spatial keys and `state.spacetime_values()` for explicit `(t, *spatial)` keys.

## Execution

```text
step(program, state, *, backend="auto") -> State
evolve(program, initial, *, backend="auto") -> Iterator[State]
rollout(program, initial, limit, *, backend="auto") -> Episode
```

Each operation checks rank, complete support and Alphabet membership up
front. `step` builds a new slice at `state.time + 1`, preserving shape and
relations. `evolve` yields the initial State first and advances on demand.
`rollout` takes a nonnegative integer step count and records `limit + 1`
States, including the initial State.

NumPy is a core dependency. `backend="auto"` uses NumPy for dense Cartesian
States with a fixed tuple of integer offsets and a boundary of `Fixed(value)`,
`Periodic(spaces.box_wrap)`, `Reflective(spaces.box_reflect)`,
`Clamp(spaces.box_clamp)` or `None`. Custom normalizers and other ineligible
inputs use Python.
`backend="numpy"` requires eligibility or raises `ValueError`.
`backend="python"` always uses scalar reads and Rules. NumPy gathers reads
for the whole grid and uses the Rule's vectorized hook when available.

For NumPy rollouts with `limit >= 2` and a constant non-object dtype, each
State views one slice of a contiguous read-only `(limit + 1, *shape)` buffer.
`episode.to_array()` returns the buffer in O(1) time. Without a shared buffer,
it stacks the Cartesian slices.

See [Episode](API/EPISODE.md) for execution details, [Presets](API/PRESET.md)
for catalog sources and [API/README.md](API/README.md) for the full index.
