"""Builders for initial spacetime blocks."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from .states import Coordinate, State, _NO_RELATIONS, _cell_array, _is_int, _unwrap


def dense(
    values: object,
    *,
    start_time: int = 0,
    relations: Mapping[str, object] = _NO_RELATIONS,
) -> State:
    """Build a rectangular State with time on the first axis.

    Each nested sequence describes an axis. For tuple-valued cells, supply
    an object array with the desired spacetime shape.
    """

    if isinstance(values, np.ndarray):
        return State(start_time, values, relations=relations)
    if not isinstance(values, (list, tuple)):
        raise ValueError("dense State requires a time axis")

    cells: list[object] = []

    def visit(value: object) -> tuple[int, ...]:
        if isinstance(value, np.ndarray):
            raise TypeError(
                "nested ndarray found, pass an ndarray directly or use an object "
                "array for tuple-valued cells"
            )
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
    return State(start_time, _cell_array(cells, shape), relations=relations)


def relational(
    values: Mapping[Coordinate, object],
    relations: Mapping[str, object] = _NO_RELATIONS,
    *,
    vertices: Sequence[object] | None = None,
    start_time: int | None = None,
) -> State:
    """Build a State keyed by (time, vertex) with ordered vertex support."""

    if not isinstance(values, Mapping):
        raise TypeError("relational values must be a mapping")
    if not values:
        raise ValueError("relational values must be nonempty")
    if any(
        not isinstance(key, tuple) or len(key) != 2 or not _is_int(key[0])
        for key in values
    ):
        raise ValueError("relational keys must be (t, v) pairs with integer time")
    if start_time is None:
        start_time = min(t for t, _ in values)
    support = None if vertices is None else tuple((v,) for v in vertices)
    return State(start_time, values, support, relations)


__all__ = ["dense", "relational"]
