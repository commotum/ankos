"""Ordinary values and functions for resolving Neighborhood addresses."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from itertools import product
from math import ceil

from ..utils import selector
from .states import Coordinate, State


def current(source: Coordinate, state: State) -> tuple[Coordinate, ...]:
    """Return the spatial source as a one-address Neighborhood."""

    del state
    return (source,)


@dataclass(frozen=True)
class _Relation:
    """A named selector that can travel with a pickled SimpleProgram."""

    name: str

    @property
    def __name__(self) -> str:
        return f"select_{self.name}"

    def __call__(self, source: Coordinate, state: State) -> tuple[Coordinate, ...]:
        if len(source) != 1:
            raise ValueError(
                "relation Neighborhoods require spatial coordinates shaped as (address,)"
            )
        relation_data = state.relations.get(self.name)
        if not isinstance(relation_data, Mapping):
            raise ValueError(f"State does not supply relation {self.name!r}")

        vertices = {
            coordinate[0] for coordinate in state.as_mapping() if len(coordinate) == 1
        }
        if set(relation_data) != vertices:
            raise ValueError(
                f"relation {self.name!r} must define every realized address exactly once"
            )

        selected = selector.follow_relation(source, relation_data)
        missing = tuple(
            coordinate[0]
            for coordinate in selected
            if coordinate[0] not in vertices
        )
        if missing:
            raise ValueError(
                f"relation {self.name!r} targets {len(missing)} address(es) "
                "outside State support"
            )
        return selected


def relation(
    name: str,
) -> Callable[[Coordinate, State], tuple[Coordinate, ...]]:
    """Return a Neighborhood that follows one ordered State relation."""

    if not isinstance(name, str) or not name:
        raise ValueError("relation name must be a nonempty string")
    return _Relation(name)


adjacent = relation("adjacent")


def ball(
    spatial_rank: int,
    radius: float,
    *,
    metric: Callable[[tuple[float, ...]], float] = selector.taxicab,
) -> tuple[Coordinate, ...]:
    """Return a lattice ball of spatial offsets."""

    if spatial_rank < 0:
        raise ValueError("spatial rank must be nonnegative")
    bound = ceil(radius)
    candidates = product(range(-bound, bound + 1), repeat=spatial_rank)
    selected = selector.select(
        candidates,
        selector.within_radius(radius, metric=metric),
    )
    return tuple(selected)


def shell(
    spatial_rank: int,
    radius: float,
    *,
    metric: Callable[[tuple[float, ...]], float] = selector.taxicab,
) -> tuple[Coordinate, ...]:
    """Return a lattice shell of spatial offsets."""

    if spatial_rank < 0:
        raise ValueError("spatial rank must be nonnegative")
    bound = ceil(radius)
    candidates = product(range(-bound, bound + 1), repeat=spatial_rank)
    selected = selector.select(
        candidates,
        selector.on_shell(radius, metric=metric),
    )
    return tuple(selected)


def resolve(
    neighborhood: object,
    spatial_source: Coordinate,
    state: State,
) -> tuple[Coordinate, ...]:
    """Resolve one definite Neighborhood into ordered read addresses."""

    if callable(neighborhood):
        spatial = tuple(neighborhood(spatial_source, state))
    elif isinstance(neighborhood, tuple):
        spatial = selector.translate(spatial_source, neighborhood)
    else:
        raise TypeError("Neighborhood must be an offset tuple or callable")

    if any(
        not isinstance(address, tuple) or len(address) != len(spatial_source)
        for address in spatial
    ):
        raise ValueError("Neighborhood returned a spatial address with the wrong rank")
    return spatial


__all__ = ["adjacent", "ball", "current", "relation", "resolve", "shell"]
