"""Small stable values and helpers for exact transition Rules."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from .states import _cell_array


@dataclass(frozen=True)
class Rule:
    """One named callable with stable identity and ordinary parameters."""

    name: str
    function: Callable[..., object]
    parameters: tuple[object, ...] = ()
    index: object | None = None
    vectorized: Callable[..., np.ndarray] | None = None

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("Rule name must be nonempty")
        if not callable(self.function):
            raise TypeError("Rule function must be callable")
        if self.vectorized is not None and not callable(self.vectorized):
            raise TypeError("Rule vectorized hook must be callable")
        object.__setattr__(self, "parameters", tuple(self.parameters))

    @property
    def __name__(self) -> str:
        """Expose the familiar function-name attribute."""

        return self.name

    def __call__(self, observed: tuple[object, ...]) -> object:
        return self.function(observed, *self.parameters)


def _lookup(
    observed: tuple[object, ...],
    table: tuple[object, ...],
    alphabet: tuple[object, ...],
) -> object:
    base = len(alphabet)
    if base ** len(observed) != len(table):
        raise ValueError("observation arity does not match lookup table")
    pattern = 0
    for value in observed:
        pattern = pattern * base + alphabet.index(value)
    return table[pattern]


def _lookup_vectorized(
    neighbors: np.ndarray,
    table: tuple[object, ...],
    alphabet: tuple[object, ...],
) -> np.ndarray:
    base = len(alphabet)
    if base ** len(neighbors) != len(table):
        raise ValueError("observation arity does not match lookup table")
    if neighbors.dtype.kind in "biu" and alphabet == tuple(range(base)):
        if (neighbors < 0).any() or (neighbors >= base).any():
            raise ValueError("observation outside lookup table alphabet")
        digits = neighbors.astype(np.intp, copy=False)
    else:
        digits = np.full(neighbors.shape, -1, dtype=np.intp)
        # A 0D object holds even a tuple-valued symbol as a single operand.
        symbol = np.empty((), dtype=object)
        for index, value in enumerate(alphabet):
            symbol[()] = value
            digits[neighbors == symbol] = index
        if (digits < 0).any():
            raise ValueError("observation outside lookup table alphabet")

    pattern = np.zeros(neighbors.shape[1:], dtype=np.intp)
    for digit in digits:
        pattern *= base
        pattern += digit
    outputs = _cell_array(list(table), (len(table),))
    return outputs[pattern.ravel()].reshape(pattern.shape)


def lookup_table(
    name: str,
    table: Sequence[object],
    alphabet: tuple[object, ...],
    *,
    index: object | None = None,
) -> Rule:
    """Index a table by the observed symbols in big-endian Alphabet order."""

    if not isinstance(alphabet, tuple) or not alphabet:
        raise ValueError("lookup table alphabet must be a nonempty tuple")
    try:
        unique = len(set(alphabet)) == len(alphabet)
    except TypeError:
        # Membership-based Alphabets can also contain unhashable symbols.
        unique = all(value not in alphabet[:i] for i, value in enumerate(alphabet))
    if not unique:
        raise ValueError("lookup table alphabet must contain unique values")
    base = len(alphabet)
    size = 1
    while base > 1 and size < len(table):
        size *= base
    if len(table) != size:
        raise ValueError("lookup table length must be a power of the alphabet size")
    return Rule(
        name=name,
        function=_lookup,
        parameters=(tuple(table), alphabet),
        index=index,
        vectorized=_lookup_vectorized,
    )


__all__ = ["Rule", "lookup_table"]
