# Episode

## Definition

`Episode(program, data)` is a frozen record of a finite run. It stores
the [SimpleProgram](SIMPLEPROGRAM.md) and one [State](STATES.md) spanning
the initial history and all new time slices. Direct construction requires
at least `program.history` slices, compatible rank and spatial support,
and Alphabet membership throughout. It does not replay the program.
Rollouts check the input and new cells once as they run.

`episode.values`, `start_time`, `time`, `times`, `shape`, `is_dense`,
`support` and `relations` expose the corresponding properties of
`episode.data`. `len(episode)` counts time slices. Tuple lookup and
`(t, *spatial) in episode` use absolute spacetime coordinates. A slice
returns a State using positions relative to the timeline. Use `episode[t,]`
for a 0D cell and `episode[-1:]` for the last slice. Bare integers, direct
iteration, reversal and hashing raise `TypeError`. Iterate over `episode.times`.

## Execution

```text
step(program, state, *, backend="auto") -> State
evolve(program, initial, *, backend="auto") -> Iterator[State]
rollout(program, initial, limit, *, backend="auto") -> Episode
```

Each operation requires exactly `H = program.history` slices. It checks
rank, complete spatial support and Alphabet membership immediately.
For a separate check, import `validate_state` from `ca.rollout` and call
`validate_state(program, state)`. Execution checks Rule outputs as it goes.

- `step` computes one spatial slice at `state.time + 1`, drops the oldest
  slice and returns an immutable window of length `H`.
- `evolve` yields `initial` first and advances one step on demand. It
  retains only the current history window between steps.
- `rollout` accepts a nonnegative integer `limit`, excluding booleans.
  It records `H + limit` slices. With zero steps, `episode.data is initial`.

For `0 <= i <= limit`, the window after `i` steps is `episode[i:i+H]`.
Use `episode[-H:]` to resume from the last window.

```python
from itertools import islice
from ca import SimpleProgram, evolve, neighborhoods, rollout, seeds, spaces, step

program = SimpleProgram(
    spaces.cartesian(("t",)),
    range(97),
    neighborhoods.lags(0, -1),
    lambda observed: sum(observed) % 97,
)
initial = seeds.dense([2, 3], start_time=-1)
H = program.history
episode = rollout(program, initial, limit=3)
assert len(episode) == H + 3
assert episode.times == range(-1, 4) and (1,) in episode
assert episode[:H] == initial
assert episode[1:H+1] == step(program, initial)
assert episode[1,] == 5
assert tuple(islice(evolve(program, initial), 4)) == tuple(
    episode[i:i+H] for i in range(4)
)
resumed = rollout(program, episode[-H:], limit=2)
assert resumed.data == rollout(program, initial, 5)[3:]
```

## Backends

NumPy is a core dependency. The keyword-only `backend` selects how to advance.

| `backend` | Behavior |
| --- | --- |
| `"auto"` | Use NumPy when eligible, otherwise use Python. |
| `"numpy"` | Require NumPy eligibility or raise `ValueError`. |
| `"python"` | Resolve each address and call the scalar Rule, bypassing the vectorized hook. |

The NumPy backend requires all four conditions.

- The Space uses `spaces.box_coordinates`, as in `spaces.cartesian`.
- The State is dense.
- The Neighborhood is a tuple of spacetime offsets with integer
  components of type `int`, excluding booleans.
- The boundary is `Constant(value)`, `Wrap()`, `Edge()`, `Reflect()`,
  `Symmetric()` or `None`.

For `Wrap`, `Edge`, `Reflect` and `Symmetric`, NumPy requires the corresponding
[default normalizer](SPACES.md#boundary-laws). Custom normalizers require
Python. Both backends raise `KeyError` on an exterior read with `None`.
The size of the grid determines the storage needed per offset, even for
displacements many times the width of the grid.

NumPy gathers each lag from `window[-1 + dt]` and preserves offset order
and duplicates. A [vectorized Rule](RULES.md) receives a detached array of
shape `(K, *spatial)` once per step and returns one spatial frame. Without
a hook, NumPy calls the scalar Rule per cell in box order.

## Arrays and storage

`episode.as_array()` delegates to `episode.data.as_array()`. Dense episodes
return a fresh read-only view of shape `(H + limit, *spatial)` in O(1) time.
Dense slices share the underlying buffer. Each view has its own metadata.

```python
import numpy as np
from ca import rollout
from ca.catalog.automata import elementary_ca

program = elementary_ca.program(30)
initial = elementary_ca.centered_seed(7)
episode = rollout(program, initial, limit=2, backend="numpy")
array = episode.as_array()
assert array.shape == (3, 7) and not array.flags.writeable
assert np.shares_memory(array, episode.values)
assert np.shares_memory(episode[1:2].values, array[1])
```

For a positive limit and one non-object dtype, NumPy fills a single
C-contiguous buffer. If the dtype changes, execution keeps the completed
prefix and continues without replaying any step. A timeline widens within
one scalar category when lossless. Signed and unsigned integers share an
integer dtype when possible. Combining `int64` with `uint64` requires object
storage. Floats, complex numbers, Unicode and bytes can each widen within
their own category. Mixed categories, including booleans with integers or
integers with floats, use object storage to preserve the types a resumed
Rule observes.

Mapped Cartesian episodes have the same shape as dense ones and materialize
an array on request. For labeled graphs use `episode.as_mapping()`, which
delegates to `episode.data.as_mapping()`.
