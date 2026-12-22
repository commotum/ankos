"""Builders for initial States."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

import numpy as np

from .states import Coordinate, State, _cell_array, _unwrap


_NO_RELATIONS: Mapping[str, object] = MappingProxyType({})


def dense(
    values: object,
    *,
    time: int = 0,
    relations: Mapping[str, object] = _NO_RELATIONS,
) -> State:
    """Build a rectangular State from nested lists, tuples, or an array.

    Each nested sequence describes an axis. For tuple-valued cells, supply
    an object array with the desired spatial shape.
    """

    if isinstance(values, np.ndarray):
        return from_array(values, time=time, relations=relations)

    cells: list[object] = []

    def visit(value: object) -> tuple[int, ...]:
        if isinstance(value, (list, tuple)):
            if not value:
                raise ValueError("dense State axes must be nonempty")
            child_shapes = tuple(visit(child) for child in value)
            if len(set(child_shapes)) != 1:
                raise ValueError("dense State values must form a rectangular shape")
            return (len(value), *child_shapes[0])
        cells.append(_unwrap(value))
        return ()

    shape = visit(values)
    array = _cell_array(cells, shape)
    return State(time=time, shape=shape, values=array, relations=relations)


def from_array(
    array: np.ndarray,
    *,
    time: int = 0,
    relations: Mapping[str, object] = _NO_RELATIONS,
) -> State:
    """Build a dense State with the array's shape and dtype."""

    if not isinstance(array, np.ndarray):
        raise TypeError("from_array requires a NumPy array")
    return State(time=time, shape=array.shape, values=array, relations=relations)


def relational(
    values: Mapping[object, object],
    relations: Mapping[str, object],
    *,
    shape: tuple[object, ...] | None = None,
    time: int = 0,
) -> State:
    """Build a State with one spatial axis of ordered addresses."""

    if not isinstance(values, Mapping):
        raise TypeError("relational values must be a mapping")
    normalized: dict[Coordinate, object] = {}
    for address, value in values.items():
        if isinstance(address, tuple) and len(address) == 1:
            address = address[0]
        if (address,) in normalized:
            raise ValueError("relational addresses must be unique")
        normalized[(address,)] = value
    if shape is None:
        shape = tuple(coordinate[0] for coordinate in normalized)
    return State(time=time, shape=shape, values=normalized, relations=relations)


__all__ = ["dense", "from_array", "relational"]
