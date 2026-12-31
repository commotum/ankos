# Alphabets

## Definition

An Alphabet specifies the values admitted at one spacetime coordinate. Use
a membership container or a predicate. An ordered tuple gives finite
[lookup tables](RULES.md) a definite symbol order.

```python
import numpy as np
from ca import alphabets

binary = (0, 1)

def unit_interval(value):
    return isinstance(value, float) and 0.0 <= value <= 1.0

assert alphabets.accepts(binary, 1)
assert not alphabets.accepts(binary, 2)
assert alphabets.accepts(unit_interval, 0.5)
assert alphabets.accepts_array(binary, np.array([[0, 1], [1, 0]]))
```

## Membership

- `alphabets.accepts(alphabet, value) -> bool` calls a predicate and takes
  the truth value of its result. Otherwise it tests `value in alphabet`.
- `alphabets.accepts_array(alphabet, array) -> bool` checks every cell of
  an `np.ndarray`. It uses NumPy operations for common finite numeric
  Alphabets and falls back to individual membership checks.

[SimpleProgram](SIMPLEPROGRAM.md) checks a fixed boundary value at
construction. [Execution](EPISODE.md) checks every slice of the initial
history and each new value produced by the Rule. These checks use the
[canonical cell value](STATES.md) that a scalar Rule will observe. For
example, a predicate sees a Python `int` for `np.int8(1)` and a tuple for
a list. Direct `Episode(program, data)` construction checks all stored cells.

## One selected Alphabet

Each program uses one Alphabet. A family with a fixed Alphabet can expose it
as a constant, as in `elementary_ca.ALPHABET == (0, 1)`.

A symbol can encode activity along with a cell value. The Rule can then
move an activity tag through ordinary successor values. Constraints across
several cells, such as exactly one active site, depend on initialization
and Rule behavior.
