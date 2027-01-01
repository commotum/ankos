# ANKoS

ANKoS is a small spacetime-first kernel for defining and executing simple
programs. It requires Python 3.10 or later and NumPy 2.2.6 or later.

```text
SPACE + ALPHABET + NEIGHBORHOOD + RULE -> SIMPLEPROGRAM
SEEDS                                  -> STATE with H time slices
step(SIMPLEPROGRAM, STATE)             -> STATE shifted by one slice
evolve(SIMPLEPROGRAM, STATE)           -> lazy Iterator[STATE]
rollout(SIMPLEPROGRAM, STATE, limit)   -> EPISODE(program, data)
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

assert initial.shape == (1, 7)
assert episode.program is program
assert episode[:1] == initial
assert (1, 2) in episode and episode[1, 2] == 1
assert episode.as_array().tolist() == [
    [0, 0, 0, 1, 0, 0, 0],
    [0, 0, 1, 1, 1, 0, 0],
    [0, 1, 1, 0, 0, 1, 0],
]
```

`Episode(program, data)` holds one immutable [State](API/STATES.md) for the
whole timeline. The first axis is time. Tuple keys such as `episode[1, 2]`
identify a cell by its absolute time and spatial position. A slice such as
`episode[:1]` selects a block by position and returns a State.
Use `episode[t,]` for a cell with no spatial axes. Iterate over
`episode.times`. State and Episode reject bare integer indexing, iteration
and reversal. Direct Episode construction checks that the timeline has at
least one complete history window, matching support, rank and valid cells.

## Define a program

`SimpleProgram(space, alphabet, neighborhood, rule)` combines four values.

| Value | Responsibility |
| --- | --- |
| [Space](API/SPACES.md) | Set the spatial rank, enumerate sites and resolve exterior reads. |
| [Alphabet](API/ALPHABETS.md) | Specify which values a cell can hold. |
| [Neighborhood](API/NEIGHBORHOODS.md) | Select spacetime coordinates in read order. |
| [Rule](API/RULES.md) | Map the observed values to one successor value. |

Here a cell becomes `1` if any of the left, center and right cells is `1`.

```python
from ca import Constant, SimpleProgram, neighborhoods, seeds, spaces, step

program = SimpleProgram(
    space=spaces.cartesian(1, boundary=Constant(0)),
    alphabet=(0, 1),
    neighborhood=neighborhoods.ball(1, 1),
    rule=lambda observed: int(any(observed)),
)
initial = seeds.dense([[0, 0, 1, 0, 0]], start_time=7)
later = step(program, initial)

assert program.neighborhood == ((0, -1), (0, 0), (0, 1))
assert later.time == 8
assert later.as_array().tolist() == [[0, 1, 1, 1, 0]]
assert initial[7, 1] == 0 and later[8, 1] == 1
```

`spaces.cartesian(1)` defines a line. The initial State supplies its length.
For a grid, use `spaces.cartesian(2)` and a State of shape `(T, rows, columns)`.
The last spatial index varies fastest.

Each offset starts with a time displacement `dt <= 0`. A zero reads the
newest time. The other components displace the spatial position. For
dense Cartesian execution,

```text
len(offset) == 1 + space.spatial_ndim == space.ndim == state.values.ndim
```

[Boundaries](API/SPACES.md#boundary-laws) apply only to space. The Cartesian
defaults follow `numpy.pad`. `Constant(value)` supplies one exterior value,
`Wrap()` wraps to the opposite side and `Edge()` repeats the nearest cell.
`Reflect()` mirrors the row without repeating the edge cell. `Symmetric()`
repeats that cell in the reflection.

The default boundary for `spaces.cartesian` and `spaces.relational` is `None`,
which raises `KeyError` on exterior reads. Cartesian addresses require Python
`int` components, excluding booleans. `Constant.value` and Rule outputs use the
same [cell conversions](API/STATES.md) as seeds before the program checks
Alphabet membership.

## Advance and resume a history

`program.history` gives the exact number of time slices required to step.
[Dense seeds](API/SEEDS.md) take rectangular lists, tuples or NumPy arrays
of shape `(T, *spatial)`, oldest first. A system with no spatial axes has
shape `(T,)`. Here the Rule reads the current value first and the previous
value second.

```python
from ca import SimpleProgram, evolve, neighborhoods, rollout, seeds, spaces

program = SimpleProgram(
    space=spaces.cartesian(0),
    alphabet=range(97),
    neighborhood=neighborhoods.lags(0, -1),
    rule=lambda observed: sum(observed) % 97,
)
initial = seeds.dense([2, 3], start_time=-1)
stream = evolve(program, initial)
assert program.history == 2
assert next(stream) is initial
assert next(stream).values.tolist() == [3, 5]
assert next(stream).values.tolist() == [5, 8]

episode = rollout(program, initial, limit=2)
assert len(episode) == program.history + 2
assert episode.times == range(-1, 3)
assert episode[-1,] == 2
resumed = rollout(program, episode[-2:], limit=1)
assert resumed.as_array().tolist() == [5, 8, 13]
assert resumed.data == rollout(program, initial, limit=3)[2:]
```

`step` slides the window by one time slice. `evolve` yields successive
windows on demand. `rollout` records the initial history and each new
slice once. To continue any run, use `episode[-program.history:]`.

## Use a graph

`seeds.relational` takes values keyed by `(t, vertex)`. Named relations
default to an empty mapping. Each relation row is an ordered, replayable
sequence. Every time has the same vertices. Here each vertex copies its
neighbor.

```python
from ca import SimpleProgram, neighborhoods, seeds, spaces, step

initial = seeds.relational(
    values={(4, "a"): 1, (4, "b"): 0},
    relations={"adjacent": {"a": ("b",), "b": ("a",)}},
)
program = SimpleProgram(
    space=spaces.relational(),
    alphabet=(0, 1),
    neighborhood=neighborhoods.adjacent,
    rule=lambda observed: observed[0],
)
assert step(program, initial).as_mapping() == {(5, "a"): 0, (5, "b"): 1}
```

A callable Neighborhood receives `(source, state)` with the full spacetime
source. Set its `.history` to read earlier times.

Dense and mapped Cartesian boxes have shape `(T, *spatial)`. Other
supports have shape `(T, len(support))`. Use `episode.as_mapping()` to
read a graph timeline by spacetime key.

## Execution backends

`step`, `evolve` and `rollout` accept a keyword-only `backend`.

- `"auto"` uses NumPy for dense Cartesian States with integer offsets and
  built-in boundaries. It falls back to Python for custom normalizers,
  callable Neighborhoods and other ineligible inputs.
- `"numpy"` requires those conditions and raises `ValueError` otherwise.
- `"python"` resolves each read and calls the scalar Rule.

NumPy gathers all reads in offset order. It uses a Rule's vectorized hook
when available and otherwise calls the scalar Rule per cell.
`rules.lookup_table` and `elementary_ca.rule` provide both forms.

State snapshots external arrays, including read-only views. Execution
also snapshots vectorized results. Dense `values`, `as_array()` and time
slices share frozen storage through fresh read-only views. A timeline
widens numeric storage losslessly within a scalar category. Mixing
categories such as integers and floats uses object storage so resumed
programs observe the original cell types.

## Documentation

See [api.md](api.md) for the concise contract and [API/README.md](API/README.md)
for the reference, including [execution](API/EPISODE.md) and
[catalog presets](API/PRESET.md).
