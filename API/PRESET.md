# Presets

A preset is an ordinary Python module. Constants hold fixed choices.
Functions and iterables supply the choices that vary.

A program source combines selected Spaces, Alphabets, Neighborhoods and
Rules into [SimplePrograms](SIMPLEPROGRAM.md). An independent source of
initial [States](STATES.md) can vary shape and pattern. Pass a compatible
pair directly to [rollout](EPISODE.md).

## Elementary cellular automata

`ca.catalog.automata.elementary_ca` supplies three constants.

| Name | Value |
| --- | --- |
| `ALPHABET` | `(0, 1)` |
| `NEIGHBORHOOD` | `((0, -1), (0, 0), (0, 1))` in left/self/right order |
| `DEFAULT_SPACE` | `spaces.cartesian(("t", "x"), boundary=Fixed(0))` |

```text
rule(number) -> Rule
rules(numbers=range(256)) -> Iterator[Rule]
program(number, *, space=DEFAULT_SPACE) -> SimpleProgram
programs(numbers=range(256), spaces=(DEFAULT_SPACE,)) -> Iterator[SimpleProgram]
centered_seed(width) -> State
centered_seeds(widths) -> Iterator[State]
```

`rule(number)` selects a [vectorized Rule](RULES.md) with a Wolfram index
from 0 through 255. `program` requires a Cartesian Space with one spatial
axis of any name. Its history is one. For each number in order, `programs`
yields one program per selected Space.

`centered_seed(width)` uses [seeds.dense](SEEDS.md) to place a single
`1` in the center of a row of zeros at time zero. Width must be a positive
odd integer. The State has shape `(1, width)`. The Space supplies the
boundary law for this finite row.

## Combining sources

```python
from ca import rollout, spaces
from ca.catalog.automata import elementary_ca

periodic = spaces.cartesian(("t", "x"), boundary=spaces.periodic())
programs = elementary_ca.programs(
    numbers=(30, 90, 110),
    spaces=(elementary_ca.DEFAULT_SPACE, periodic),
)

episodes = [
    rollout(program, initial, limit=8)
    for program in programs
    for initial in elementary_ca.centered_seeds((7, 11))
]
assert len(episodes) == 12
assert episodes[0].as_array().shape == (9, 7)
```

This sweep runs three Rules under two boundary laws at two widths. Only
the Rule and boundary choices change the program.
