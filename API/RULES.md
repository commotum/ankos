# Rules

## Definition

A Rule maps one ordered tuple of observed values to one successor value.
[Neighborhood](NEIGHBORHOODS.md) determines the order. The output must
belong to the program's [Alphabet](ALPHABETS.md).

A [SimpleProgram](SIMPLEPROGRAM.md) accepts a plain callable or a frozen,
named `Rule`.

```text
Rule(name, function, parameters=(), index=None, vectorized=None)
```

- `name` is a nonempty string, also available as `rule.__name__`.
- `function` is the scalar transition. Calling `rule(observed)` invokes
  `rule.function(observed, *rule.parameters)`.
- `parameters` holds the selected arguments as a tuple.
- `index` can identify a selected Rule within a family.
- `vectorized` is an optional callable for NumPy execution.

```python
from ca import Rule

def threshold(observed, minimum):
    return int(sum(observed) >= minimum)

majority = Rule("majority", threshold, parameters=(2,))
assert majority((0, 1, 1)) == 1
assert majority((0, 0, 1)) == 0
```

## Vectorized execution

The [NumPy backend](EPISODE.md) calls
`rule.vectorized(neighbors, *rule.parameters)` when supplied. The input is
an array of shape `(len(program.neighborhood), *state.shape)`. The leading
axis follows offset order. The hook must return an `np.ndarray` of shape
`state.shape` with the same cell results as the scalar function.

Without a hook, NumPy gathers the reads and calls the scalar Rule per cell.
The Python backend always uses the scalar Rule.

## Lookup tables

`rules.lookup_table(name, table, alphabet, *, index=None)` returns a `Rule`
with scalar and vectorized implementations. The Alphabet must be a nonempty
tuple of unique symbols. For `k` reads the table must have
`len(alphabet) ** k` entries.

Each symbol's position in the Alphabet gives one digit. The first observed
value is the most significant digit. With `(0, 1)`, left/self/right indexes
the table by `4 * left + 2 * center + right`.

```python
from ca import rules
from ca.catalog.automata import elementary_ca

table = (0, 1, 1, 1, 1, 0, 0, 0)
rule = rules.lookup_table("rule_30", table, (0, 1), index=30)
assert rule((1, 0, 0)) == table[4] == 1
assert rule((1, 0, 1)) == table[5] == 0

selected = elementary_ca.rule(30)
assert selected.parameters == (table,)
assert selected.index == 30 and selected.vectorized is not None
```

[The elementary CA preset](PRESET.md) supplies `elementary_ca.rule(number)`
for integer Wolfram numbers from 0 through 255. Bit `i` of the number gives
entry `i` of the eight-element table.
