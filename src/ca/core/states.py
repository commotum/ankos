"""Immutable blocks of values indexed by spacetime coordinates."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import product
from math import isnan, prod
from types import MappingProxyType
from typing import TypeGuard, overload

import numpy as np


Coordinate = tuple[object, ...]
_NO_RELATIONS: Mapping[str, object] = MappingProxyType({})


def _is_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_array(values: np.ndarray) -> None:
    if isinstance(values, np.ma.MaskedArray):
        raise TypeError("MaskedArray values are unsupported, supply an unmasked array")
    if values.dtype.fields is not None or values.dtype.kind == "V":
        raise TypeError("structured and void dtypes are unsupported")


def _unwrap(value: object) -> object:
    if isinstance(value, np.void):
        raise TypeError("structured and void cells are unsupported")
    # item() would turn NaT into None and nanosecond timestamps into integers.
    if not isinstance(value, np.generic) or value.dtype.kind in "mM":
        return value
    scalar = value.item()
    # NumPy keeps extended precision when item() has no Python equivalent.
    if isinstance(scalar, (np.longdouble, np.clongdouble)):
        native = complex(scalar) if value.dtype.kind == "c" else float(scalar)
        if _native_equal(np.asarray(scalar), np.asarray(native)):
            return native
    return scalar


def _for_object_storage(array: np.ndarray) -> np.ndarray:
    """Handle dtypes whose implicit object cast disagrees with scalar reads."""

    if array.dtype.kind in "mM" or array.dtype.type in (np.longdouble, np.clongdouble):
        return np.fromiter(map(_unwrap, array.flat), object, array.size).reshape(
            array.shape
        )
    return array


def _freeze(value: object) -> object:
    """Canonicalize a cell or relation, detaching even read-only proxies."""

    value = _unwrap(value)
    if isinstance(value, Mapping):
        return MappingProxyType(
            {_freeze(key): _freeze(item) for key, item in value.items()}
        )
    if isinstance(value, bytearray):
        return bytes(value)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return tuple(map(_freeze, value))
    if isinstance(value, (set, frozenset)):
        return frozenset(map(_freeze, value))
    if isinstance(value, np.ndarray):
        _check_array(value)
        array = np.asarray(value)
        return tuple(map(_freeze, array)) if array.ndim else _freeze(array[()])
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


def _freeze_array(values: np.ndarray) -> np.ndarray:
    """Snapshot external storage. A read-only owner can have writable siblings."""

    _check_array(values)
    array = np.array(values, copy=True)
    if array.dtype == object:
        for index, item in enumerate(array.flat):
            array.flat[index] = _freeze(item)
    array.setflags(write=False)
    return array


def _native_equal(left: np.ndarray, right: np.ndarray) -> bool:
    """Compare native arrays of the same category without hiding a component."""

    if left.dtype.kind == "c":
        return np.array_equal(left.real, right.real, equal_nan=True) and np.array_equal(
            left.imag, right.imag, equal_nan=True
        )
    return np.array_equal(left, right, equal_nan=left.dtype.kind in "fmM")


def _numeric_cells(
    cells: list[object],
    dtype: np.dtype | None,
) -> np.ndarray | None:
    """Keep a native dtype only when it represents every output exactly."""

    kind = type(cells[0])
    if kind not in (bool, int, float, complex) or any(
        type(cell) is not kind for cell in cells
    ):
        return None
    wide = np.dtype(np.int64 if kind is int else kind)
    if dtype is None or dtype.kind not in "biufc":
        dtype = wide
    elif type(dtype.type(0).item()) is not kind:
        return None
    try:
        with np.errstate(over="raise"):
            array = np.array(cells, dtype=dtype)
    except (OverflowError, FloatingPointError):
        return None if dtype == wide else _numeric_cells(cells, wide)
    if dtype.kind in "fc" and dtype.itemsize < wide.itemsize:
        exact = np.asarray(cells, dtype=wide)
        if not _native_equal(array, exact):
            return exact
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
    if kinds <= {"i", "u"}:
        dtype = np.result_type(*dtypes)
        # int64 and uint64 have no common native integer dtype.
        return dtype if dtype.kind in "iu" else np.dtype(object)
    if len(kinds) == 1 and kinds <= set("bfcUS"):
        return np.result_type(*dtypes)
    return np.dtype(object)


def _stack_arrays(frames: Sequence[np.ndarray]) -> np.ndarray:
    """Pack spatial frames in order into a read-only spacetime block."""

    dtype = _stack_dtype(frames)
    if dtype.kind == "O":
        frames = [_for_object_storage(frame) for frame in frames]
    array = np.stack(frames, dtype=dtype)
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

    # Python considers (0,), (False,) and (0.0,) interchangeable dictionary
    # keys. They cannot stand in for one another across Cartesian slices.
    def address(point: Coordinate) -> tuple[Coordinate, tuple[bool, ...]]:
        return point, tuple(map(_is_int, point))

    slices: dict[int, set[tuple[Coordinate, tuple[bool, ...]]]] = {}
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
        slices.setdefault(key[0], set()).add(address(key[1:]))
    if min(slices) != start_time or max(slices) != start_time + len(slices) - 1:
        raise ValueError("State times must be consecutive beginning at start_time")

    if support is None:
        support = tuple(key[1:] for key in values if key[0] == start_time)
    else:
        support = tuple(support)
        if not support or any(not isinstance(point, tuple) for point in support):
            raise ValueError("State support must be a nonempty sequence of tuples")
    if len(set(support)) != len(support):
        raise ValueError("State support must be unique")
    expected = set(map(address, support))
    if any(points != expected for points in slices.values()):
        raise ValueError("State must have exactly the same support at every time")
    return support


def _mapped_box_shape(support: tuple[Coordinate, ...]) -> tuple[int, ...] | None:
    """Infer a complete, zero-based spatial box without expanding its volume."""

    if any(not _is_int(x) or x < 0 for point in support for x in point):
        return None
    shape = tuple(max(axis) + 1 for axis in zip(*support))
    return shape if prod(shape) == len(support) else None


def _spatial_box_shape(state: State) -> tuple[int, ...]:
    if state._box_shape is None:
        raise ValueError(
            "State must cover the complete Cartesian box of integer points"
        )
    return state._box_shape


def _has_missing_key_part(key: object) -> bool:
    """NaN and NaT need value comparison even when nested in hashable keys."""

    if isinstance(key, (tuple, frozenset)):
        return any(map(_has_missing_key_part, key))
    return key != key


def _value_equal(left: object, right: object) -> bool:
    """Compare canonical cells and relations, including nested missing values."""

    if left is right:
        return True
    if isinstance(left, np.ndarray) and isinstance(right, np.ndarray):
        if left.shape != right.shape:
            return False
        if left.dtype == right.dtype and left.dtype != object:
            return _native_equal(left, right)
        return all(
            _value_equal(_unwrap(a), _unwrap(b)) for a, b in zip(left.flat, right.flat)
        )
    if isinstance(left, tuple) and isinstance(right, tuple):
        return len(left) == len(right) and all(
            _value_equal(a, b) for a, b in zip(left, right)
        )
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        if len(left) != len(right):
            return False
        # Look up ordinary keys directly. Distinct NaN keys need matching
        # by both key and value, including when the same NaNs were reordered.
        unmatched = []
        for key, value in left.items():
            if _has_missing_key_part(key):
                unmatched.append((key, value))
            elif key not in right or not _value_equal(value, right[key]):
                return False
        if not unmatched:
            return True
        left = unmatched
        right = [(k, v) for k, v in right.items() if _has_missing_key_part(k)]
    elif isinstance(left, frozenset) and isinstance(right, frozenset):
        if left == right:
            return True
    else:
        temporal = (np.datetime64, np.timedelta64)
        if isinstance(left, temporal) or isinstance(right, temporal):
            return type(left) is type(right) and bool(
                left == right or (np.isnat(left) and np.isnat(right))
            )
        if isinstance(left, (complex, np.complexfloating)) and isinstance(
            right, (complex, np.complexfloating)
        ):
            return _value_equal(left.real, right.real) and _value_equal(
                left.imag, right.imag
            )
        if isinstance(left, (float, np.floating)) and isinstance(
            right, (float, np.floating)
        ):
            return bool(left == right or (isnan(left) and isnan(right)))
        return bool(left == right)

    # Match each unordered item once, even for distinct NaNs in the same set.
    remaining = list(right)
    for item in left:
        for i, candidate in enumerate(remaining):
            if _value_equal(item, candidate):
                remaining.pop(i)
                break
        else:
            return False
    return not remaining


@dataclass(frozen=True, eq=False, init=False)
class State:
    """A nonempty block of consecutive times with stable spatial support."""

    __slots__ = (
        "start_time",
        "_values",
        "support",
        "relations",
        "_box_shape",
        "_shape",
    )

    start_time: int
    values: np.ndarray | Mapping[Coordinate, object]
    support: tuple[Coordinate, ...] | None
    relations: Mapping[str, object]

    __hash__ = None  # type: ignore[assignment]
    __iter__ = None
    __reversed__ = None

    def __init__(
        self,
        start_time: int,
        values: np.ndarray | Mapping[Coordinate, object],
        support: tuple[Coordinate, ...] | None = None,
        relations: Mapping[str, object] = _NO_RELATIONS,
    ) -> None:
        if not _is_int(start_time):
            raise ValueError("State start_time must be an integer")
        if not isinstance(relations, Mapping):
            raise TypeError("State relations must be a mapping")
        if isinstance(values, np.ndarray):
            if values.ndim == 0 or not all(values.shape):
                raise ValueError("dense State requires a time axis and positive sizes")
            box = values.shape[1:]
            if support is not None:
                support = tuple(support)
                if support != tuple(product(*map(range, box))) or any(
                    not _is_int(x) for point in support for x in point
                ):
                    raise ValueError("dense State support must match the spatial box")
            support = None
            values = _freeze_array(values)
        elif isinstance(values, Mapping):
            support = _mapping_support(start_time, values, support)
            box = _mapped_box_shape(support)
            values = MappingProxyType({k: _freeze(v) for k, v in values.items()})
        else:
            raise TypeError("State values must be an ndarray or mapping")
        self._set_storage(start_time, values, support, _freeze(relations), box)

    def _set_storage(
        self,
        start_time: int,
        values: np.ndarray | Mapping[Coordinate, object],
        support: tuple[Coordinate, ...] | None,
        relations: Mapping[str, object],
        box: tuple[int, ...] | None,
    ) -> None:
        object.__setattr__(self, "start_time", start_time)
        object.__setattr__(self, "_values", values)
        object.__setattr__(self, "support", support)
        object.__setattr__(self, "relations", relations)
        object.__setattr__(self, "_box_shape", box)
        if isinstance(values, np.ndarray):
            shape = values.shape
        else:
            assert support is not None
            spatial = box if box is not None else (len(support),)
            shape = (len(values) // len(support), *spatial)
        object.__setattr__(self, "_shape", shape)

    def _with_values(
        self, start_time: int, values: np.ndarray | dict[Coordinate, object]
    ) -> State:
        """Reuse support and relations with owned, already frozen cells only."""

        state = object.__new__(State)
        if isinstance(values, np.ndarray):
            assert not values.flags.writeable and values.shape[1:] == self._box_shape
        else:
            assert self.support is not None
            values = MappingProxyType(values)
        state._set_storage(
            start_time, values, self.support, self.relations, self._box_shape
        )
        return state

    def __repr__(self) -> str:
        storage = f"dense={self._values.dtype}" if self.is_dense else "mapped"
        return f"State(times={self.times}, shape={self.shape}, {storage})"

    @property
    def values(self) -> np.ndarray | Mapping[Coordinate, object]:
        if self.is_dense:
            return self.as_array()
        return self._values

    @property
    def is_dense(self) -> bool:
        return self.support is None

    def __len__(self) -> int:
        return self._shape[0]

    @property
    def time(self) -> int:
        """The newest absolute time in this block."""

        return self.start_time + len(self) - 1

    @property
    def times(self) -> range:
        return range(self.start_time, self.start_time + len(self))

    @property
    def shape(self) -> tuple[int, ...]:
        return self._shape

    def __contains__(self, coordinate: object) -> bool:
        if (
            not isinstance(coordinate, tuple)
            or not coordinate
            or not _is_int(coordinate[0])
        ):
            return False
        if self._box_shape is not None:
            return (
                len(coordinate) == len(self.shape)
                and self.start_time <= coordinate[0] <= self.time
                and all(
                    _is_int(index) and 0 <= index < size
                    for index, size in zip(coordinate[1:], self._box_shape)
                )
            )
        try:
            return coordinate in self._values
        except TypeError:
            return False  # An unhashable address cannot be a mapping key.

    @overload
    def __getitem__(self, key: slice) -> State: ...

    @overload
    def __getitem__(self, key: Coordinate) -> object: ...

    def __getitem__(self, key: Coordinate | slice) -> object:
        if isinstance(key, int):
            raise TypeError(
                "use state[t,] for a 0D coordinate or state[i:i+1] / state[-1:] "
                "for a positional time slice"
            )
        if isinstance(key, slice):
            if key.step not in (None, 1):
                raise ValueError("State slices require a unit step")
            start, stop, _ = key.indices(len(self))
            if stop <= start:
                raise ValueError("State slices cannot be empty")
            first = self.start_time + start
            if self.is_dense:
                values = self._values[start:stop]
            else:
                times = range(first, self.start_time + stop)
                values = {k: v for k, v in self._values.items() if k[0] in times}
            return self._with_values(first, values)

        if key not in self:
            raise KeyError(key)
        if self.is_dense:
            return _unwrap(self._values[(key[0] - self.start_time, *key[1:])])
        return self._values[key]

    def as_array(self) -> np.ndarray:
        """Return a read-only Cartesian array, materializing it if needed."""

        if self.is_dense:
            view = self._values.view()
            view.setflags(write=False)
            return view
        shape = _spatial_box_shape(self)
        coordinates = product(self.times, *map(range, shape))
        return _cell_array([self._values[key] for key in coordinates], self.shape)

    def as_mapping(self) -> Mapping[Coordinate, object]:
        """Return the values keyed by absolute spacetime coordinate."""

        if not self.is_dense:
            return self._values
        coordinates = product(self.times, *map(range, self.shape[1:]))
        return MappingProxyType({key: self[key] for key in coordinates})

    def __eq__(self, other: object) -> bool:
        if self is other:
            return True
        if not isinstance(other, State):
            return False
        if (
            self.start_time != other.start_time
            or self.shape != other.shape
            or self._box_shape != other._box_shape
            or not _value_equal(self.relations, other.relations)
        ):
            return False
        if self.is_dense == other.is_dense:
            return _value_equal(self._values, other._values)
        dense, mapped = (self, other) if self.is_dense else (other, self)
        return all(_value_equal(dense[k], v) for k, v in mapped._values.items())

    def __reduce__(self) -> tuple[type[State], tuple[object, ...]]:
        return State, (
            self.start_time,
            _unfreeze(self._values),
            self.support,
            _unfreeze(self.relations),
        )


__all__ = ["Coordinate", "State"]
