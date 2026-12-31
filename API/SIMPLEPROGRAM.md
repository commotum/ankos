# SimpleProgram

## Definition

`SimpleProgram(space, alphabet, neighborhood, rule)` is a frozen record of
four selected values.

| Field | Type | Responsibility |
| --- | --- | --- |
| `space` | `Space` | [Axes, coordinate enumeration and boundary](SPACES.md) |
| `alphabet` | `object` | [Membership container or predicate](ALPHABETS.md) |
| `neighborhood` | `object` | [Ordered spacetime offsets or address function](NEIGHBORHOODS.md) |
| `rule` | `Callable[[tuple[object, ...]], object]` | [One transition from observed values to a successor value](RULES.md) |

A plain callable or a named `Rule` can supply the transition.

```python
from ca import Periodic, SimpleProgram, rollout, seeds, spaces
from ca.catalog.automata import elementary_ca

program = SimpleProgram(
    space=spaces.cartesian(("t", "x"), boundary=Periodic()),
    alphabet=(0, 1),
    neighborhood=((0, -1), (0, 0), (0, 1)),
    rule=elementary_ca.rule(30),
)

short = rollout(program, seeds.dense([[1, 0, 0]]), limit=2)
long = rollout(program, seeds.dense([[1, 0, 0, 0, 0]]), limit=2)
assert program.history == 1
assert short.program is long.program is program
assert short.as_array().shape == (3, 3)
assert long.as_array().shape == (3, 5)
```

## Initialization and compatibility

The initial [State](STATES.md) supplies a time range, values and relations.
Changing the width or pattern reuses the same program. Changing the boundary
law selects a different Space and therefore a different program.

Construction requires a Space, a tuple or callable Neighborhood and a
callable Rule. Each offset must be a tuple of rank `space.ndim`, beginning
with a nonpositive integer `dt`. A `Fixed` boundary freezes its value before
the program checks it against the Alphabet.

`program.history` gives the exact number of slices needed for one step.
It equals `neighborhoods.history_depth(program.neighborhood)`. The deepest
lag determines the window for offsets. A callable can declare a positive
integer `.history` and otherwise requires one slice.

[Execution](EPISODE.md) checks length, rank, support and Alphabet membership.
Callable Neighborhoods must return full spacetime addresses within the
window. Each frozen Rule output must belong to the Alphabet. Direct
Episode construction accepts a compatible timeline of at least
`program.history` slices. To step again, pass `episode[-program.history:]`.
