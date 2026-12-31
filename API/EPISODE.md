# Episode

## Definition

`Episode(program, states)` is a frozen record of a finite run.

- `program` is the [SimpleProgram](SIMPLEPROGRAM.md) that produced the run.
- `states` is a nonempty `tuple[State, ...]` in consecutive time order.
  Each State after the first has time one greater than its predecessor.

A rollout keeps the initial [State](STATES.md) and exactly `limit` successors.
For `0 <= i <= limit`, `episode.states[i].time == initial.time + i`.

## Execution

```text
step(program, state, *, backend="auto") -> State
evolve(program, initial, *, backend="auto") -> Iterator[State]
rollout(program, initial, limit, *, backend="auto") -> Episode
```

- `step` constructs one complete successor at `state.time + 1`. It preserves
  shape and relations and leaves the source State untouched.
- `evolve` validates immediately and returns a lazy iterator. The first
  `next` yields `initial`. Each later `next` advances one step.
- `rollout` takes a nonnegative integer `limit`, excluding booleans.
  `len(episode.states) == limit + 1`. A zero limit still validates the input.

All three check the starting State's rank, support and Alphabet membership.
For a separate check, import `validate_state` from `ca.rollout` and call
`validate_state(program, state)`. Execution checks Rule outputs as it goes.

```python
from ca import evolve, rollout, seeds, step
from ca.catalog.automata import elementary_ca

program = elementary_ca.program(30)
initial = seeds.dense([0, 0, 1, 0, 0], time=7)
episode = rollout(program, initial, limit=3)
assert episode.program is program
assert [state.time for state in episode.states] == [7, 8, 9, 10]

stream = evolve(program, initial)
assert next(stream) is initial
assert next(stream) == step(program, initial) == episode.states[1]

resumed = rollout(episode.program, episode.states[1], limit=2)
assert resumed.states == episode.states[1:]
```

## Backends

NumPy is a core dependency. The keyword-only `backend` selects how to advance.

| `backend` | Behavior |
| --- | --- |
| `"auto"` | Use NumPy when eligible, otherwise use Python. |
| `"numpy"` | Require NumPy eligibility or raise `ValueError`. |
| `"python"` | Resolve each coordinate and call the scalar Rule, bypassing the vectorized hook. |

The NumPy backend requires all four conditions.

- The Space uses `spaces.box_coordinates`, as in `spaces.cartesian`.
- The State is dense.
- The Neighborhood is a fixed tuple of spatial offsets with integer
  components of type `int`, excluding booleans.
- The boundary is `Fixed(value)`, `Periodic(spaces.box_wrap)`,
  `Reflective(spaces.box_reflect)`, `Clamp(spaces.box_clamp)` or `None`.

`Periodic()`, `Reflective()` and `Clamp()` use the [box normalizers](SPACES.md)
shown above by default. With a custom normalizer, `backend="auto"` uses
Python and `backend="numpy"` raises `ValueError`.

NumPy gathers the ordered reads for the whole grid. For reflection and
clamping it builds one index vector per axis, so large offsets do not
require padding the grid. When a [Rule](RULES.md) has a `vectorized` hook,
NumPy calls it once per step. Otherwise it calls the scalar Rule for each
cell in box order. Both backends enforce the boundary law. An exterior
read with `None` raises `KeyError`.

## Arrays and shared storage

`episode.to_array()` returns a read-only `np.ndarray` with time on the first
axis. For a Cartesian rollout its shape is `(limit + 1, *initial.shape)`.

NumPy rollouts share one C-contiguous, read-only buffer when `limit >= 2`
and every State has the same non-object dtype. This includes homogeneous
numeric runs. Each `state.values` is a zero-copy view of its slice, including
slice zero. The first State equals the input but can be a different object.
`Episode.to_array()` returns that buffer in O(1) time.

```python
import numpy as np
from ca import rollout
from ca.catalog.automata import elementary_ca

program = elementary_ca.program(30)
initial = elementary_ca.centered_seed(7)
episode = rollout(program, initial, limit=2, backend="numpy")
array = episode.to_array()
assert array.shape == (3, 7) and not array.flags.writeable
assert array is episode.to_array()
assert np.shares_memory(episode.states[1].values, array[1])
```

Without a shared buffer, `to_array()` stacks the results of
`state.as_array()`. This covers short runs, Python execution, object arrays
and dtype changes. Each State must describe a complete Cartesian box of the
same shape, or conversion raises `ValueError`. For labeled relational
support, use `state.as_mapping()`.
