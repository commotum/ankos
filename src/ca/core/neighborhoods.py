"""Ordinary values and functions for resolving spacetime Neighborhoods."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from itertools import product
from math import ceil
from typing import ClassVar

from ..utils import selector
from .spaces import relation_coordinates
from .states import Coordinate, State, _is_int


def history_depth(neighborhood: object) -> int:
    """Return the number of consecutive slices required for one step."""

    if isinstance(neighborhood, tuple):
        oldest = 0
        for offset in neighborhood:
            if not isinstance(offset, tuple) or not offset:
                raise ValueError("Neighborhood offsets must be tuples starting with dt")
            _validate_dt(offset[0])
            oldest = min(oldest, offset[0])
        return 1 - oldest
    if not callable(neighborhood):
        raise TypeError("Neighborhood must be an offset tuple or callable")
    history = getattr(neighborhood, "history", 1)
    if not _is_int(history) or history < 1:
        raise ValueError("Neighborhood history must be a positive integer")
    return history


def current(source: Coordinate, state: State) -> tuple[Coordinate, ...]:
    """Return the spacetime source as a one-address Neighborhood."""

    del state
    return (source,)


@dataclass(frozen=True)
class _Relation:
    """A named selector that can travel with a pickled SimpleProgram."""

    name: str
    history: ClassVar[int] = 1

    @property
    def __name__(self) -> str:
        return f"select_{self.name}"

    def __call__(self, source: Coordinate, state: State) -> tuple[Coordinate, ...]:
        if len(source) != 2:
            raise ValueError("relation Neighborhoods require a (t, v) source")
        return selector.follow_relation(source, self._validated_rows(state))

    def _validated_rows(self, state: State) -> Mapping[object, tuple[object, ...]]:
        """Check the whole relation once before visiting its sources."""

        relation_data = state.relations.get(self.name)
        if not isinstance(relation_data, Mapping):
            raise ValueError(f"State does not supply relation {self.name!r}")

        vertices = {v for (v,) in relation_coordinates(state)}
        if set(relation_data) != vertices:
            raise ValueError(
                f"relation {self.name!r} must define every realized address exactly once"
            )
        for source, row in relation_data.items():
            if not isinstance(row, tuple):
                raise TypeError(
                    f"relation {self.name!r} row for {source!r} must be an "
                    "ordered replayable sequence of targets"
                )
            if any(v not in vertices for v in row):
                raise ValueError(
                    f"relation {self.name!r} targets outside State support"
                )
        return relation_data


def relation(name: str) -> _Relation:
    """Return a Neighborhood that follows one ordered State relation."""

    if not isinstance(name, str) or not name:
        raise ValueError("relation name must be a nonempty string")
    return _Relation(name)


adjacent = relation("adjacent")


def _validate_spatial_ndim(spatial_ndim: int) -> None:
    if not _is_int(spatial_ndim) or spatial_ndim < 0:
        raise ValueError("spatial_ndim must be a nonnegative integer")


def _validate_dt(dt: object) -> None:
    if not _is_int(dt) or dt > 0:
        raise ValueError("Neighborhood dt must be a nonpositive integer")


def lags(*dts: int, spatial_ndim: int = 0) -> tuple[Coordinate, ...]:
    """Read the same spatial site at the supplied relative times, in order."""

    _validate_spatial_ndim(spatial_ndim)
    for dt in dts:
        _validate_dt(dt)
    zeros = (0,) * spatial_ndim
    return tuple((dt, *zeros) for dt in dts)


def _lattice(
    spatial_ndim: int,
    radius: float,
    dt: int,
    predicate: selector.Predicate,
) -> tuple[Coordinate, ...]:
    _validate_spatial_ndim(spatial_ndim)
    _validate_dt(dt)
    bound = ceil(radius)
    candidates = product(range(-bound, bound + 1), repeat=spatial_ndim)
    return tuple((dt, *point) for point in selector.select(candidates, predicate))


def ball(
    spatial_ndim: int,
    radius: float,
    *,
    dt: int = 0,
    metric: Callable[[tuple[float, ...]], float] = selector.taxicab,
) -> tuple[Coordinate, ...]:
    """Return a spatial lattice ball at relative time dt."""

    return _lattice(
        spatial_ndim, radius, dt, selector.within_radius(radius, metric=metric)
    )


def shell(
    spatial_ndim: int,
    radius: float,
    *,
    dt: int = 0,
    metric: Callable[[tuple[float, ...]], float] = selector.taxicab,
) -> tuple[Coordinate, ...]:
    """Return a spatial lattice shell at relative time dt."""

    return _lattice(spatial_ndim, radius, dt, selector.on_shell(radius, metric=metric))


def resolve(
    neighborhood: object,
    source: Coordinate,
    state: State,
) -> tuple[Coordinate, ...]:
    """Resolve one definite Neighborhood into ordered spacetime addresses."""

    if isinstance(neighborhood, tuple):
        history_depth(neighborhood)
        return selector.translate(source, neighborhood)
    if not callable(neighborhood):
        raise TypeError("Neighborhood must be an offset tuple or callable")

    addresses = tuple(neighborhood(source, state))
    for address in addresses:
        if not isinstance(address, tuple) or len(address) != len(source):
            raise ValueError("Neighborhood returned an address with the wrong rank")
        t = address[0]
        if not _is_int(t):
            raise ValueError("Neighborhood address time must be an integer")
        if not state.start_time <= t <= source[0]:
            raise ValueError("Neighborhood address is outside the available history")
    return addresses


__all__ = [
    "adjacent",
    "ball",
    "current",
    "history_depth",
    "lags",
    "relation",
    "resolve",
    "shell",
]
