"""Immutable spatial values and their explicit time."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import product
from math import prod
from types import MappingProxyType

import numpy as np


Coordinate = tuple[object, ...]


def _freeze(value: object) -> object:
    """Detach ordinary mutable containers without inventing semantic nodes."""

    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (tuple, list)):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(_freeze(item) for item in value)
    if isinstance(value, np.ndarray):
        return _freeze(value.tolist())
    return value


def _unfreeze(value: object) -> object:
    """Replace nested mapping proxies with picklable dictionaries."""

    if isinstance(value, Mapping):
        return {key: _unfreeze(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return tuple(_unfreeze(item) for item in value)
    if isinstance(value, np.ndarray) and value.dtype == object:
        array = np.empty(value.shape, dtype=object)
        for index, item in enumerate(value.flat):
            array.flat[index] = _unfreeze(item)
        return array
    return value


def _unwrap(value: object) -> object:
    return value.item() if isinstance(value, np.generic) else value


def _freeze_array(values: np.ndarray) -> np.ndarray:
    """Share read-only storage unless a cell itself needs to be frozen."""

    array = np.array(values, copy=True) if values.flags.writeable else values
    if values.dtype == object:
        # A read-only object array can still hold mutable Python containers.
        for index, item in enumerate(values.flat):
            frozen = _freeze(item)
            if frozen is not item:
                if array is values:
                    array = values.copy()
                array.flat[index] = frozen
    if array is not values:
        array.setflags(write=False)
    return array


def _box_shape(shape: object) -> tuple[int, ...]:
    if not isinstance(shape, tuple) or any(
        isinstance(size, bool) or not isinstance(size, int) or size <= 0
        for size in shape
    ):
        raise ValueError("box State shape must be a tuple of positive integer sizes")
    return shape


def _numeric_cells(
    cells: list[object],
    dtype: np.dtype | None,
) -> np.ndarray | None:
    """Keep a native dtype only when it represents every output exactly."""

    kind = type(cells[0])
    if dtype is None or dtype.kind not in "biufc":
        if kind not in (bool, int, float):
            return None
        dtype = np.dtype(np.int64 if kind is int else kind)
    if type(dtype.type(0).item()) is not kind or any(
        type(cell) is not kind for cell in cells
    ):
        return None
    try:
        with np.errstate(over="raise"):
            array = np.array(cells, dtype=dtype)
    except OverflowError:
        if dtype.kind in "iu" and dtype != np.dtype(np.int64):
            return _numeric_cells(cells, np.dtype(np.int64))
        return None
    except FloatingPointError:
        return None
    if dtype.kind in "fc" and not np.array_equal(array, cells, equal_nan=True):
        return None
    return array


def _cell_array(
    cells: list[object],
    shape: tuple[int, ...],
    *,
    dtype: np.dtype | None = None,
) -> np.ndarray:
    """Pack cells in box order without coercing symbols or expanding tuples."""

    array = _numeric_cells(cells, dtype)
    if array is None:
        array = np.empty(len(cells), dtype=object)
        array[:] = cells
    array.setflags(write=False)
    return array.reshape(shape)


@dataclass(frozen=True, eq=False)
class State:
    """One complete spatial slice with its realized shape and relations."""

    time: int
    shape: object
    values: np.ndarray | Mapping[Coordinate, object]
    relations: Mapping[str, object] = field(default_factory=dict)

    __hash__ = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if isinstance(self.time, bool) or not isinstance(self.time, int):
            raise ValueError("State time must be an integer")
        shape = _freeze(self.shape)
        object.__setattr__(self, "shape", shape)

        values = self.values
        if isinstance(values, np.ndarray):
            if _box_shape(shape) != values.shape:
                raise ValueError("dense State shape must match values.shape")
            values = _freeze_array(values)
        elif isinstance(values, Mapping):
            if not values:
                raise ValueError("a State must contain at least one coordinate")
            if any(not isinstance(key, tuple) for key in values):
                raise ValueError("State coordinates must be tuples")
            values = MappingProxyType(
                {key: _freeze(item) for key, item in values.items()}
            )
        else:
            raise TypeError("State values must be an ndarray or mapping")
        object.__setattr__(self, "values", values)

        if not isinstance(self.relations, Mapping):
            raise TypeError("State relations must be a mapping")
        object.__setattr__(self, "relations", _freeze(self.relations))

    @property
    def is_dense(self) -> bool:
        return isinstance(self.values, np.ndarray)

    def __contains__(self, coordinate: object) -> bool:
        if not isinstance(coordinate, tuple):
            return False
        if isinstance(self.values, np.ndarray):
            return len(coordinate) == self.values.ndim and all(
                isinstance(index, int)
                and not isinstance(index, bool)
                and 0 <= index < size
                for index, size in zip(coordinate, self.values.shape)
            )
        return coordinate in self.values

    def __getitem__(self, coordinate: Coordinate) -> object:
        if isinstance(self.values, np.ndarray):
            if coordinate not in self:
                raise KeyError(coordinate)
            return _unwrap(self.values[coordinate])
        return self.values[coordinate]

    def as_array(self) -> np.ndarray:
        """Return a read-only Cartesian array, materializing it if needed."""

        if isinstance(self.values, np.ndarray):
            return self.values
        shape = _box_shape(self.shape)
        if prod(shape) != len(self.values):
            raise ValueError("State must cover the complete Cartesian box")
        coordinates = product(*(range(size) for size in shape))
        try:
            cells = [self.values[coordinate] for coordinate in coordinates]
        except KeyError as error:
            raise ValueError("State must cover the complete Cartesian box") from error
        return _cell_array(cells, shape)

    def as_mapping(self) -> Mapping[Coordinate, object]:
        """Return the spatial values keyed by coordinate."""

        if isinstance(self.values, Mapping):
            return self.values
        coordinates = product(*(range(size) for size in self.values.shape))
        return MappingProxyType(
            {coordinate: _unwrap(self.values[coordinate]) for coordinate in coordinates}
        )

    def spacetime_values(self) -> Mapping[Coordinate, object]:
        """Return values keyed by explicit time and spatial coordinate."""

        return MappingProxyType(
            {
                (self.time, *coordinate): value
                for coordinate, value in self.as_mapping().items()
            }
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, State):
            return False
        if (
            self.time != other.time
            or self.shape != other.shape
            or self.relations != other.relations
        ):
            return False
        if isinstance(self.values, np.ndarray) and isinstance(other.values, np.ndarray):
            if self.values.shape != other.values.shape:
                return False
            if self.values.dtype == object or other.values.dtype == object:
                return all(
                    _unwrap(left) == _unwrap(right)
                    for left, right in zip(self.values.flat, other.values.flat)
                )
            return np.array_equal(self.values, other.values)
        return self.as_mapping() == other.as_mapping()

    def __reduce__(self) -> tuple[type[State], tuple[object, ...]]:
        return State, (
            self.time,
            _unfreeze(self.shape),
            _unfreeze(self.values),
            _unfreeze(self.relations),
        )


__all__ = ["Coordinate", "State"]
