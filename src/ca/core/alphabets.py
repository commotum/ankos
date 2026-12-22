"""Ordinary Alphabet values and their shared operations."""

from __future__ import annotations

import numpy as np


def accepts(alphabet: object, value: object) -> bool:
    """Return whether a membership container or predicate admits one value."""

    if callable(alphabet):
        return bool(alphabet(value))
    try:
        return value in alphabet  # type: ignore[operator]
    except TypeError as error:
        raise TypeError("Alphabet must be a membership container or callable") from error


def accepts_array(alphabet: object, array: np.ndarray) -> bool:
    """Check every cell, using array operations for finite numeric Alphabets."""

    if isinstance(alphabet, (tuple, list, frozenset)) and array.dtype.kind in "biuf":
        symbols = tuple(alphabet)
        if array.dtype.kind in "biu":
            if symbols == (0, 1):
                return bool(((array == 0) | (array == 1)).all())
            if all(
                isinstance(x, int) and not isinstance(x, bool) for x in symbols
            ) and symbols == tuple(range(len(symbols))):
                return bool((array >= 0).all() and (array < len(symbols)).all())
        if all(isinstance(x, (bool, int, float)) for x in symbols):
            choices = np.asarray(symbols)
            # Mixed numeric types can round adjacent integers to the same float.
            if np.result_type(array, choices).kind == "f" and any(
                abs(x) >= 2**53 for x in symbols
            ):
                choices = np.asarray(symbols, dtype=object)
            return bool(np.isin(array, choices).all())

    return all(
        accepts(alphabet, value.item() if isinstance(value, np.generic) else value)
        for value in array.flat
    )


__all__ = ["accepts", "accepts_array"]
