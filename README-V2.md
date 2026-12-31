# ANKoS

ANKoS is a small coordinate-first kernel for defining and executing simple
programs. It requires Python 3.10 or later and NumPy 2.2.6 or later.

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

## Quick example

Run elementary cellular automaton Rule 30 for two steps on a finite row.
The default Space reads zero beyond either edge.

```python
from ca import rollout
from ca.catalog.automata import elementary_ca

program = elementary_ca.program(30)
initial = elementary_ca.centered_seed(7)
episode = rollout(program, initial, limit=2)

assert episode.program is program
assert [state.time for state in episode.states] == [0, 1, 2]
assert episode.to_array().tolist() == [
    [0, 0, 0, 1, 0, 0, 0],
    [0, 0, 1, 1, 1, 0, 0],
    [0, 1, 1, 0, 0, 1, 0],
]
```

`Episode(program, states)` retains the program and a tuple of consecutive
States. The first row is the initial State, so a rollout of `limit` steps
contains `limit + 1` States.

## Define a program

`SimpleProgram(space, alphabet, neighborhood, rule)` combines four values.

| Value | Responsibility |
| --- | --- |
| [Space](API/SPACES.md) | Name the axes, enumerate spatial coordinates and resolve exterior reads. |
| [Alphabet](API/ALPHABETS.md) | Specify which values a cell can hold. |
| [Neighborhood](API/NEIGHBORHOODS.md) | Select read addresses in order. |
| [Rule](API/RULES.md) | Map the observed values to one successor value. |

Here a cell becomes `1` if any of the left, center and right cells is `1`.

```python
from ca import Fixed, Rule, SimpleProgram, seeds, spaces, step

def any_observed_value(observed):
    return int(any(observed))

program = SimpleProgram(
    space=spaces.cartesian(("t", "x"), boundary=Fixed(0)),
    alphabet=(0, 1),
    neighborhood=((-1,), (0,), (1,)),
    rule=Rule("any_observed_value", any_observed_value),
)
initial = seeds.dense([0, 0, 1, 0, 0], time=7)
later = step(program, initial)

assert later.time == 8
assert later.as_array().tolist() == [0, 1, 1, 1, 0]
assert initial[(1,)] == 0
assert later.spacetime_values()[(8, 1)] == 1
```

Space axes begin with `"t"`. The Neighborhood offsets have one component
per spatial axis. A `Fixed(value)` boundary supplies one exterior value.
`Periodic()` wraps around the box, `Reflective()` mirrors across the edge
cell and `Clamp()` repeats that cell. On a row `[a, b, c, d]`, a read at
`-1` returns `d`, `b` and `a` respectively. The default boundary for
`spaces.cartesian` and `spaces.relational` is `None`, so an exterior read
raises `KeyError`.

## Choose an initial State

`State(time, shape, values, relations=...)` holds a complete immutable slice.
Time appears once in `state.time`. Use spatial tuples to index a State.
`state.spacetime_values()` adds time to each key when needed.

The [seed builders](API/SEEDS.md) return States at `time=0` by default.
Changing the starting time, pattern or width leaves the program reusable.

- `seeds.dense` builds a dense State from rectangular values or an array.
  `seeds.from_array` preserves a NumPy array's shape and dtype. Both store
  a read-only `np.ndarray`, available through `state.as_array()`.
- `seeds.relational` builds a State with ordered addresses and named
  relations. Its values are an immutable spatial mapping, available through
  `state.as_mapping()`.

For a relational Space, a callable Neighborhood receives the spatial source
and the current State. Here each address copies its single neighbor's value.

```python
from ca import SimpleProgram, neighborhoods, seeds, spaces, step

initial = seeds.relational(
    values={"a": 1, "b": 0},
    relations={"adjacent": {"a": ("b",), "b": ("a",)}},
)
program = SimpleProgram(
    space=spaces.relational(),
    alphabet=(0, 1),
    neighborhood=neighborhoods.adjacent,
    rule=lambda observed: observed[0],
)
assert step(program, initial).as_mapping() == {("a",): 0, ("b",): 1}
```

## Advance or resume

`step` constructs one complete successor without changing the source.
`evolve` validates immediately, yields the initial State first and computes
successors on demand. `rollout` records a finite run. Any compatible State
can start another run.

```python
from ca import evolve, rollout
from ca.catalog.automata import elementary_ca

program = elementary_ca.program(30)
initial = elementary_ca.centered_seed(11)
stream = evolve(program, initial)
assert next(stream) is initial
second = next(stream)

episode = rollout(program, second, limit=3)
assert [state.time for state in episode.states] == [1, 2, 3, 4]
resumed = rollout(episode.program, episode.states[-1], limit=2)
assert resumed.states[-1].time == 6
```

## Execution backends

`step`, `evolve` and `rollout` accept a keyword-only `backend`.

- `"auto"` uses NumPy for dense Cartesian States with a fixed tuple of integer
  offsets and a boundary of `Fixed(value)`, `Periodic()`, `Reflective()`,
  `Clamp()` or `None`. It falls back to Python for custom normalizers and
  other ineligible inputs.
- `"numpy"` requires those conditions and raises `ValueError` otherwise.
- `"python"` resolves each spatial address and calls the scalar Rule.

NumPy gathers the reads for the whole grid. It uses a Rule's vectorized
hook when available and otherwise calls the scalar Rule per cell.
`rules.lookup_table` and `elementary_ca.rule` provide both forms.

For a NumPy rollout of at least two steps with one non-object dtype,
each State views a slice of the same contiguous read-only array of shape
`(limit + 1, *shape)`. `episode.to_array()` returns that array in O(1)
time. Without shared storage it stacks the Cartesian slices.

## Documentation

See [api.md](api.md) for the concise contract and [API/README.md](API/README.md)
for the reference, including [States](API/STATES.md),
[execution](API/EPISODE.md) and [catalog presets](API/PRESET.md).
