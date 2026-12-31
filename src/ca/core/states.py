"""Immutable blocks of values indexed by spacetime coordinates."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import product
from math import prod
from types import MappingProxyType
from typing import TypeGuard, overload

import numpy as np


Coordinate = tuple[object, ...]


def _is_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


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


def _is_frozen(value: object) -> bool:
    if isinstance(value, MappingProxyType):
        return all(map(_is_frozen, value.values()))
    if isinstance(value, (tuple, frozenset)):
        return all(map(_is_frozen, value))
    return not isinstance(value, (Mapping, list, set, np.ndarray))


def _read_only(values: np.ndarray) -> bool:
    """A read-only view can still have a writable owner."""

    base = values
    while isinstance(base, np.ndarray):
        if base.flags.writeable:
            return False
        base = base.base
    return base is None or isinstance(base, bytes)


def _freeze_array(values: np.ndarray) -> np.ndarray:
    """Share read-only storage only when the cells are immutable too."""

    if _read_only(values) and (
        values.dtype != object or all(map(_is_frozen, values.flat))
    ):
        return values
    array = np.array(values, copy=True)
    if array.dtype == object:
        for index, item in enumerate(values.flat):
            array.flat[index] = _freeze(item)
    array.setflags(write=False)
    return array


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


def _stack_dtype(frames: Sequence[np.ndarray]) -> np.dtype:
    """Choose a common dtype without rounding integers or coercing symbols."""

    dtypes = {frame.dtype for frame in frames}
    if len(dtypes) == 1:
        return dtypes.pop()
    kinds = {dtype.kind for dtype in dtypes}
    if not kinds <= set("iufc") and kinds not in ({"U"}, {"S"}):
        return np.dtype(object)

    dtype = np.result_type(*dtypes)
    if dtype.kind in "fc" and kinds.intersection("iu"):
        # NumPy promotes int64 and uint64 together to float64.
        if {"i", "u"} <= kinds:
            return np.dtype(object)
        for frame in frames:
            if frame.dtype.kind in "iu" and frame.dtype.itemsize >= 8:
                if frame.max().item() > 2**53 or frame.min().item() < -(2**53):
                    return np.dtype(object)
    return dtype


def _stack_arrays(frames: Sequence[np.ndarray]) -> np.ndarray:
    """Pack spatial frames in order into a read-only spacetime block."""

    first = frames[0].dtype
    if all(frame.dtype == first for frame in frames):
        array = np.stack(frames)
    else:
        array = np.stack(frames, dtype=_stack_dtype(frames))
    array.setflags(write=False)
    return array


def _frames(array: np.ndarray) -> list[np.ndarray]:
    # The ellipsis keeps a 0D frame an array, even for tuple-valued cells.
    return [array[i, ...] for i in range(len(array))]


def _shift_window(window: np.ndarray, frame: np.ndarray) -> np.ndarray:
    """Drop the oldest frame and append one new spatial slice."""

    if len(window) == 1:
        return frame[np.newaxis]
    if window.dtype != frame.dtype:
        return _stack_arrays([*_frames(window[1:]), frame])
    array = np.concatenate((window[1:], frame[np.newaxis]), dtype=window.dtype)
    array.setflags(write=False)
    return array


def _mapping_support(
    start_time: int,
    values: Mapping[Coordinate, object],
    support: tuple[Coordinate, ...] | None,
) -> tuple[Coordinate, ...]:
    """Require the same realized coordinates at each consecutive time."""

    if not values:
        raise ValueError("a State must contain at least one coordinate")
    slices: dict[int, set[Coordinate]] = {}
    rank = None
    for key in values:
        if not isinstance(key, tuple) or not key:
            raise ValueError("State coordinates must be nonempty tuples")
        if not _is_int(key[0]):
            raise ValueError("State coordinate time must be an integer")
        if rank is None:
            rank = len(key)
        elif len(key) != rank:
            raise ValueError("State coordinates must have identical spatial rank")
        slices.setdefault(key[0], set()).add(key[1:])
    if min(slices) != start_time or max(slices) != start_time + len(slices) - 1:
        raise ValueError("State times must be consecutive beginning at start_time")

    if support is None:
        support = tuple(key[1:] for key in values if key[0] == start_time)
    else:
        support = tuple(support)
        if not support or any(not isinstance(point, tuple) for point in support):
            raise ValueError("State support must be a nonempty sequence of tuples")
    expected = set(support)
    if len(expected) != len(support):
        raise ValueError("State support must be unique")
    if any(points != expected for points in slices.values()):
        raise ValueError("State must have exactly the same support at every time")
    return support


def _spatial_box_shape(state: State) -> tuple[int, ...]:
    """Infer a complete, zero-based spatial box without expanding its volume."""

    if isinstance(state.values, np.ndarray):
        return state.values.shape[1:]
    assert state.support is not None
    if any(not _is_int(x) or x < 0 for point in state.support for x in point):
        raise ValueError("Cartesian box coordinates must be nonnegative integers")
    shape = tuple(max(axis) + 1 for axis in zip(*state.support))
    if prod(shape) != len(state.support):
        raise ValueError("State must cover the complete Cartesian box")
    return shape


@dataclass(frozen=True, eq=False)
class State:
    """A nonempty block of consecutive times with stable spatial support."""

    start_time: int
    values: np.ndarray | Mapping[Coordinate, object]
    support: tuple[Coordinate, ...] | None = None
    relations: Mapping[str, object] = field(default_factory=dict)

    __hash__ = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if not _is_int(self.start_time):
            raise ValueError("State start_time must be an integer")
        values = self.values
        if isinstance(values, np.ndarray):
            if values.ndim == 0 or not all(values.shape):
                raise ValueError("dense State requires a time axis and positive sizes")
            if self.support is not None and tuple(self.support) != tuple(
                product(*map(range, values.shape[1:]))
            ):
                raise ValueError("dense State support must match the spatial box")
            support = None
            values = _freeze_array(values)
        elif isinstance(values, Mapping):
            support = _mapping_support(self.start_time, values, self.support)
            values = MappingProxyType(
                {key: _freeze(_unwrap(item)) for key, item in values.items()}
            )
        else:
            raise TypeError("State values must be an ndarray or mapping")
        object.__setattr__(self, "values", values)
        object.__setattr__(self, "support", support)

        if not isinstance(self.relations, Mapping):
            raise TypeError("State relations must be a mapping")
        object.__setattr__(self, "relations", _freeze(self.relations))

    @property
    def is_dense(self) -> bool:
        return isinstance(self.values, np.ndarray)

    def __len__(self) -> int:
        if isinstance(self.values, np.ndarray):
            return self.values.shape[0]
        assert self.support is not None
        return len(self.values) // len(self.support)

    @property
    def time(self) -> int:
        """The newest absolute time in this block."""

        return self.start_time + len(self) - 1

    @property
    def times(self) -> range:
        return range(self.start_time, self.start_time + len(self))

    @property
    def shape(self) -> tuple[int, ...]:
        if isinstance(self.values, np.ndarray):
            return self.values.shape
        assert self.support is not None
        return (len(self), len(self.support))

    def __contains__(self, coordinate: object) -> bool:
        if (
            not isinstance(coordinate, tuple)
            or not coordinate
            or not _is_int(coordinate[0])
        ):
            return False
        if isinstance(self.values, np.ndarray):
            return (
                len(coordinate) == self.values.ndim
                and self.start_time <= coordinate[0] <= self.time
                and all(
                    _is_int(index) and 0 <= index < size
                    for index, size in zip(coordinate[1:], self.values.shape[1:])
                )
            )
        try:
            return coordinate in self.values
        except TypeError:
            return False  # An unhashable address cannot be a mapping key.

    @overload
    def __getitem__(self, key: slice) -> State: ...

    @overload
    def __getitem__(self, key: Coordinate) -> object: ...

    def __getitem__(self, key: Coordinate | slice) -> object:
        if isinstance(key, slice):
            if key.step not in (None, 1):
                raise ValueError("State slices require a unit step")
            start, stop, _ = key.indices(len(self))
            if stop <= start:
                raise ValueError("State slices cannot be empty")
            first = self.start_time + start
            values: np.ndarray | Mapping[Coordinate, object]
            if isinstance(self.values, np.ndarray):
                values = self.values[start:stop]
            else:
                times = range(first, self.start_time + stop)
                values = {k: v for k, v in self.values.items() if k[0] in times}
            return State(first, values, self.support, self.relations)

        if key not in self:
            raise KeyError(key)
        if isinstance(self.values, np.ndarray):
            return _unwrap(self.values[(key[0] - self.start_time, *key[1:])])
        return self.values[key]

    def as_array(self) -> np.ndarray:
        """Return a read-only Cartesian array, materializing it if needed."""

        if isinstance(self.values, np.ndarray):
            return self.values
        shape = _spatial_box_shape(self)
        coordinates = product(self.times, *map(range, shape))
        return _cell_array(
            [self.values[key] for key in coordinates], (len(self), *shape)
        )

    def as_mapping(self) -> Mapping[Coordinate, object]:
        """Return the values keyed by absolute spacetime coordinate."""

        if isinstance(self.values, Mapping):
            return self.values
        coordinates = product(self.times, *map(range, self.values.shape[1:]))
        return MappingProxyType({key: self[key] for key in coordinates})

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, State):
            return False
        if (
            self.start_time != other.start_time
            or len(self) != len(other)
            or self.relations != other.relations
        ):
            return False
        if isinstance(self.values, np.ndarray) and isinstance(other.values, np.ndarray):
            if self.values.shape != other.values.shape:
                return False
            if self.values.dtype == other.values.dtype and self.values.dtype != object:
                return np.array_equal(self.values, other.values)
            return all(
                _unwrap(left) == _unwrap(right)
                for left, right in zip(self.values.flat, other.values.flat)
            )
        return self.as_mapping() == other.as_mapping()

    def __reduce__(self) -> tuple[type[State], tuple[object, ...]]:
        return State, (
            self.start_time,
            _unfreeze(self.values),
            self.support,
            _unfreeze(self.relations),
        )


__all__ = ["Coordinate", "State"]
