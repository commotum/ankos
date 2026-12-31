"""Definite coordinate Spaces and their boundary resolution."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from itertools import product

from .states import Coordinate, State, _box_shape


def box_coordinates(state: State) -> tuple[tuple[int, ...], ...]:
    """Enumerate a finite zero-based Cartesian box supplied by State shape."""

    shape = _box_shape(state.shape)
    return tuple(product(*(range(size) for size in shape)))


def _box_axes(address: Coordinate, state: State) -> Iterator[tuple[int, int]]:
    """Pair each integer address component with its axis size."""

    shape = _box_shape(state.shape)
    if len(address) != len(shape):
        raise ValueError("address rank does not match box State shape")
    for value, size in zip(address, shape):
        if isinstance(value, bool) or not isinstance(value, int):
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


def relation_coordinates(state: State) -> tuple[tuple[object], ...]:
    """Enumerate stable addresses from an ordered State support."""

    if isinstance(state.shape, Mapping):
        support = tuple(state.shape)
    elif isinstance(state.shape, tuple):
        support = state.shape
    else:
        raise ValueError("relational State shape must be a tuple or mapping")
    if not support or len(set(support)) != len(support):
        raise ValueError("relational State support must be nonempty and unique")
    return tuple((address,) for address in support)


def relational(
    axes: tuple[str, ...] = ("t", "v"),
    *,
    boundary: Boundary = None,
) -> Space:
    """Return a Space over the ordered addresses in each State."""

    return Space(axes=axes, boundary=boundary, coordinates=relation_coordinates)


def read(space: Space, state: State, coordinate: Coordinate) -> object:
    """Read one spatial address through a Space's exact boundary law."""

    if not isinstance(coordinate, tuple) or len(coordinate) != len(space.axes) - 1:
        raise ValueError("read coordinate does not match Space axes")
    if coordinate in state:
        return state[coordinate]

    if space.coordinates is not box_coordinates or not state.is_dense:
        if coordinate in set(space.coordinates(state)):
            raise ValueError("current State is incomplete at a realized coordinate")

    boundary = space.boundary
    if isinstance(boundary, Fixed):
        return boundary.value
    if isinstance(boundary, (Periodic, Reflective, Clamp)):
        target = boundary.normalize(coordinate, state)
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
