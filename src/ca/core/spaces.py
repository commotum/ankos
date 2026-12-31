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


def box_edge(address: Coordinate, state: State) -> Coordinate:
    """Limit each component to the nearest coordinate on its axis."""

    return tuple(
        max(0, min(size - 1, value)) for value, size in _box_axes(address, state)
    )


def box_reflect(address: Coordinate, state: State) -> Coordinate:
    """Mirror through the centers of the edge cells, excluding them."""

    reflected: list[int] = []
    for value, size in _box_axes(address, state):
        if size == 1:
            reflected.append(0)
            continue
        period = 2 * size - 2
        pos = value % period
        reflected.append(pos if pos < size else period - pos)
    return tuple(reflected)


def box_symmetric(address: Coordinate, state: State) -> Coordinate:
    """Mirror across the outer boundaries of the edge cells, repeating them."""

    reflected: list[int] = []
    for value, size in _box_axes(address, state):
        period = 2 * size
        pos = value % period
        reflected.append(pos if pos < size else period - 1 - pos)
    return tuple(reflected)


@dataclass(frozen=True)
class Constant:
    """One constant value for every exterior read."""

    value: object

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", _freeze(self.value))

    def __reduce__(self) -> tuple[type[Constant], tuple[object]]:
        return Constant, (_unfreeze(self.value),)


@dataclass(frozen=True)
class Wrap:
    """Wrap exterior addresses around to the opposite side."""

    normalize: Callable[[Coordinate, State], Coordinate] = box_wrap

    def __post_init__(self) -> None:
        if not callable(self.normalize):
            raise TypeError("Wrap normalization must be callable")


@dataclass(frozen=True)
class Edge:
    """Repeat the nearest edge cell for exterior reads."""

    normalize: Callable[[Coordinate, State], Coordinate] = box_edge

    def __post_init__(self) -> None:
        if not callable(self.normalize):
            raise TypeError("Edge normalization must be callable")


@dataclass(frozen=True)
class Reflect:
    """Reflect exterior addresses without repeating the edge cells."""

    normalize: Callable[[Coordinate, State], Coordinate] = box_reflect

    def __post_init__(self) -> None:
        if not callable(self.normalize):
            raise TypeError("Reflect normalization must be callable")


@dataclass(frozen=True)
class Symmetric:
    """Reflect exterior addresses with the edge cells repeated."""

    normalize: Callable[[Coordinate, State], Coordinate] = box_symmetric

    def __post_init__(self) -> None:
        if not callable(self.normalize):
            raise TypeError("Symmetric normalization must be callable")


Boundary = Constant | Wrap | Edge | Reflect | Symmetric | None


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
        if not isinstance(self.boundary, Boundary):
            raise TypeError(
                "Space boundary must be Constant, Wrap, Edge, Reflect, Symmetric, or None"
            )
        if not callable(self.coordinates):
            raise TypeError("Space coordinates must be callable")

    @property
    def ndim(self) -> int:
        return len(self.axes)

    @property
    def spatial_ndim(self) -> int:
        return self.ndim - 1


def constant(value: object) -> Constant:
    """Return a constant exterior boundary."""

    return Constant(value)


def wrap(
    normalize: Callable[[Coordinate, State], Coordinate] = box_wrap,
) -> Wrap:
    """Return a wrapping boundary using the supplied normalization."""

    return Wrap(normalize)


def edge(
    normalize: Callable[[Coordinate, State], Coordinate] = box_edge,
) -> Edge:
    """Return an edge boundary using the supplied normalization."""

    return Edge(normalize)


def reflect(
    normalize: Callable[[Coordinate, State], Coordinate] = box_reflect,
) -> Reflect:
    """Return a reflection boundary that excludes the edge cells by default."""

    return Reflect(normalize)


def symmetric(
    normalize: Callable[[Coordinate, State], Coordinate] = box_symmetric,
) -> Symmetric:
    """Return a reflection boundary that includes the edge cells by default."""

    return Symmetric(normalize)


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
    if boundary is None:
        raise KeyError(f"coordinate {coordinate!r} is outside realized support")
    if isinstance(boundary, Constant):
        return boundary.value
    target = (t, *boundary.normalize(spatial, state))
    if target not in state:
        raise ValueError("Space normalization did not resolve to realized support")
    return state[target]


__all__ = [
    "Boundary",
    "Constant",
    "Edge",
    "Reflect",
    "Space",
    "Symmetric",
    "Wrap",
    "box_coordinates",
    "box_edge",
    "box_reflect",
    "box_symmetric",
    "box_wrap",
    "cartesian",
    "constant",
    "edge",
    "read",
    "reflect",
    "relation_coordinates",
    "relational",
    "symmetric",
    "wrap",
]
