# Episode

## Definition

`Episode(program, data)` is a frozen record of a finite run. It stores
the [SimpleProgram](SIMPLEPROGRAM.md) and one [State](STATES.md) spanning
the initial history and all new time slices.

`episode.values`, `start_time`, `time`, `shape` and `relations` expose the
corresponding properties of `episode.data`. `len(episode)` counts time
slices. A tuple key reads a value at an absolute spacetime coordinate.
A slice returns a State using positions relative to the timeline.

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
- The boundary is `Fixed(value)`, `Periodic(spaces.box_wrap)`,
  `Reflective(spaces.box_reflect)`, `Clamp(spaces.box_clamp)` or `None`.

`Periodic()`, `Reflective()` and `Clamp()` use the [box normalizers](SPACES.md)
above. Custom normalizers require Python. Both backends raise `KeyError`
on an exterior read with `None`.

NumPy gathers each lag from `window[-1 + dt]` and preserves offset order
and duplicates. A [vectorized Rule](RULES.md) receives a detached array of
shape `(K, *spatial)` once per step and returns one spatial frame. Without
a hook, NumPy calls the scalar Rule per cell in box order.

## Arrays and storage

`episode.to_array()` delegates to `episode.data.as_array()`. Dense episodes
return their read-only array of shape `(H + limit, *spatial)` in O(1) time.
Slicing returns a read-only view of the selected times.

```python
import numpy as np
from ca import rollout
from ca.catalog.automata import elementary_ca

program = elementary_ca.program(30)
initial = elementary_ca.centered_seed(7)
episode = rollout(program, initial, limit=2, backend="numpy")
array = episode.to_array()
assert array.shape == (3, 7) and not array.flags.writeable
assert array is episode.values
assert np.shares_memory(episode[1:2].values, array[1])
```

For a positive limit and one non-object dtype, NumPy fills a single
C-contiguous buffer. If the dtype changes, execution keeps the completed
prefix and continues without replaying any step. Stacking uses object
storage when numeric promotion would lose precision.

Mapped episodes materialize an array only for complete Cartesian boxes.
For labeled graphs use `episode.data.as_mapping()`.
