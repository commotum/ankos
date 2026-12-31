"""Definite coordinate Spaces and their boundary resolution."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import product

from .states import Coordinate, State, _freeze, _is_int, _spatial_box_shape, _unfreeze


def box_coordinates(state: State) -> tuple[tuple[int, ...], ...]:
    """Enumerate the spatial box for one time slice."""

    return tuple(product(*map(range, _spatial_box_shape(state))))


def _box_axes(address: Coordinate, state: State) -> Iterator[tuple[int, int]]:
    """Pair each integer address component with its axis size."""

    shape = _spatial_box_shape(state)
    if len(address) != len(shape):
        raise ValueError("address rank does not match box State shape")
    for value, size in zip(address, shape):
        if not _is_int(value):
            raise TypeError("box addresses must contain integers")
        yield value, size


def box_wrap(address: Coordinate, state: State) -> Coordinate:
    """Wrap one Cartesian spatial address through State dimensions."""

    return tuple(value % size for value, size in _box_axes(address, state))


def box_reflect(address: Coordinate, state: State) -> Coordinate:
    """Mirror each component across the edge cells without repeating them."""

    reflected: list[int] = []
    for value, size in _box_axes(address, state):
        if size == 1:
            reflected.append(0)
            continue
        period = 2 * size - 2
        pos = value % period
        reflected.append(pos if pos < size else period - pos)
    return tuple(reflected)


def box_clamp(address: Coordinate, state: State) -> Coordinate:
    """Clamp each component to the nearest coordinate on its axis."""

    return tuple(
        max(0, min(size - 1, value)) for value, size in _box_axes(address, state)
    )


@dataclass(frozen=True)
class Fixed:
    """One constant value for every exterior read."""

    value: object

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", _freeze(self.value))

    def __reduce__(self) -> tuple[type[Fixed], tuple[object]]:
        return Fixed, (_unfreeze(self.value),)


@dataclass(frozen=True)
class Periodic:
    """Normalize exterior addresses into realized support."""

    normalize: Callable[[Coordinate, State], Coordinate] = box_wrap

    def __post_init__(self) -> None:
        if not callable(self.normalize):
            raise TypeError("Periodic normalization must be callable")


@dataclass(frozen=True)
class Reflective:
    """Reflect exterior addresses across State edges into realized support."""

    normalize: Callable[[Coordinate, State], Coordinate] = box_reflect

    def __post_init__(self) -> None:
        if not callable(self.normalize):
            raise TypeError("Reflective normalization must be callable")


@dataclass(frozen=True)
class Clamp:
    """Clamp exterior addresses to the nearest realized edge coordinate."""

    normalize: Callable[[Coordinate, State], Coordinate] = box_clamp

    def __post_init__(self) -> None:
        if not callable(self.normalize):
            raise TypeError("Clamp normalization must be callable")


Boundary = Fixed | Periodic | Reflective | Clamp | None


@dataclass(frozen=True)
class Space:
    """One definite coordinate-support and boundary law."""

    axes: tuple[str, ...]
    boundary: Boundary
    coordinates: Callable[[State], tuple[Coordinate, ...]]

    def __post_init__(self) -> None:
        axes = tuple(self.axes)
        object.__setattr__(self, "axes", axes)
        if not axes or axes[0] != "t":
            raise ValueError("Space axes must begin with explicit time axis 't'")
        if len(set(axes)) != len(axes):
            raise ValueError("Space axes must be unique")
        if self.boundary is not None and not isinstance(
            self.boundary, (Fixed, Periodic, Reflective, Clamp)
        ):
            raise TypeError(
                "Space boundary must be Fixed, Periodic, Reflective, Clamp, or None"
            )
        if not callable(self.coordinates):
            raise TypeError("Space coordinates must be callable")

    @property
    def ndim(self) -> int:
        return len(self.axes)

    @property
    def spatial_ndim(self) -> int:
        return self.ndim - 1


def fixed(value: object) -> Fixed:
    """Return a fixed exterior boundary."""

    return Fixed(value)


def periodic(
    normalize: Callable[[Coordinate, State], Coordinate] = box_wrap,
) -> Periodic:
    """Return a periodic boundary using the supplied normalization."""

    return Periodic(normalize)


def reflective(
    normalize: Callable[[Coordinate, State], Coordinate] = box_reflect,
) -> Reflective:
    """Return a reflective boundary using the supplied normalization."""

    return Reflective(normalize)


def clamp(
    normalize: Callable[[Coordinate, State], Coordinate] = box_clamp,
) -> Clamp:
    """Return a clamped boundary using the supplied normalization."""

    return Clamp(normalize)


def cartesian(
    axes: tuple[str, ...],
    *,
    boundary: Boundary = None,
) -> Space:
    """Return a Cartesian Space sized by each State."""

    return Space(axes=axes, boundary=boundary, coordinates=box_coordinates)


def relation_coordinates(state: State) -> tuple[Coordinate, ...]:
    """Enumerate stable addresses from an ordered State support."""

    support = state.support
    if not support or any(len(point) != 1 for point in support):
        raise ValueError("relational State support must contain (vertex,) tuples")
    return support


def relational(
    axes: tuple[str, ...] = ("t", "v"),
    *,
    boundary: Boundary = None,
) -> Space:
    """Return a Space over the ordered addresses in each State."""

    if len(axes) != 2:
        raise ValueError("relational Space requires time and one vertex axis")
    return Space(axes=axes, boundary=boundary, coordinates=relation_coordinates)


def read(space: Space, state: State, coordinate: Coordinate) -> object:
    """Check absolute time before applying a boundary to the spatial address."""

    if not isinstance(coordinate, tuple) or len(coordinate) != space.ndim:
        raise ValueError("read coordinate does not match Space axes")
    t = coordinate[0]
    if not _is_int(t):
        raise ValueError("read time must be an integer")
    if t < state.start_time or t > state.time:
        raise KeyError(f"time {t!r} is outside State history")
    spatial = coordinate[1:]
    if space.coordinates is box_coordinates:
        if not all(map(_is_int, spatial)):
            raise TypeError("box addresses must contain integers")
        if len(_spatial_box_shape(state)) != space.spatial_ndim:
            raise ValueError("State rank does not match Space axes")
    if coordinate in state:
        return state[coordinate]

    if space.coordinates is not box_coordinates:
        if spatial in set(space.coordinates(state)):
            raise ValueError("State is incomplete at a realized coordinate")

    boundary = space.boundary
    if isinstance(boundary, Fixed):
        return boundary.value
    if isinstance(boundary, (Periodic, Reflective, Clamp)):
        target = (t, *boundary.normalize(spatial, state))
        if target not in state:
            raise ValueError("Space normalization did not resolve to realized support")
        return state[target]
    raise KeyError(f"coordinate {coordinate!r} is outside realized support")


__all__ = [
    "Boundary",
    "Clamp",
    "Fixed",
    "Periodic",
    "Reflective",
    "Space",
    "box_clamp",
    "box_coordinates",
    "box_reflect",
    "box_wrap",
    "cartesian",
    "clamp",
    "fixed",
    "periodic",
    "read",
    "reflective",
    "relation_coordinates",
    "relational",
]
