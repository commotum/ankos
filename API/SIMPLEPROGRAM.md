# SimpleProgram

## Definition

`SimpleProgram(space, alphabet, neighborhood, rule)` is a frozen record of
four selected values.

| Field | Type | Responsibility |
| --- | --- | --- |
| `space` | `Space` | [Axes, coordinate enumeration and boundary](SPACES.md) |
| `alphabet` | `object` | [Membership container or predicate](ALPHABETS.md) |
| `neighborhood` | `object` | [Ordered spatial offsets or address function](NEIGHBORHOODS.md) |
| `rule` | `Callable[[tuple[object, ...]], object]` | [One transition from observed values to a successor value](RULES.md) |

A plain callable or a named `Rule` can supply the transition.

```python
from ca import Periodic, SimpleProgram, rollout, seeds, spaces
from ca.catalog.automata import elementary_ca

program = SimpleProgram(
    space=spaces.cartesian(("t", "x"), boundary=Periodic()),
    alphabet=(0, 1),
    neighborhood=((-1,), (0,), (1,)),
    rule=elementary_ca.rule(30),
)

short = rollout(program, seeds.dense([1, 0, 0]), limit=2)
long = rollout(program, seeds.dense([1, 0, 0, 0, 0]), limit=2)
assert short.program is long.program is program
assert short.to_array().shape == (3, 3)
assert long.to_array().shape == (3, 5)
```

## Initialization and compatibility

The initial [State](STATES.md) supplies time, shape, values and relations.
Changing the width or pattern reuses the same program. Changing the boundary
law selects a different Space and therefore a different program.

Construction requires a Space, a tuple or callable Neighborhood and a
callable Rule. Each offset must be a tuple of rank `len(space.axes) - 1`.
A `Fixed` boundary value must belong to the Alphabet.

[Execution](EPISODE.md) checks the starting State against the program.
Callable Neighborhoods must return addresses of the right rank when resolved.
Each Rule output must belong to the Alphabet.
