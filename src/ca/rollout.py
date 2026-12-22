"""Construct complete immutable States and record finite Episodes."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from itertools import islice

import numpy as np

from .core import alphabets, neighborhoods, spaces
from .core.states import Coordinate, State, _cell_array, _unwrap
from .simpleprograms import SimpleProgram


@dataclass(frozen=True)
class Episode:
    """One SimpleProgram and the consecutive States produced by its rollout."""

    program: SimpleProgram
    states: tuple[State, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.program, SimpleProgram):
            raise TypeError("Episode.program must be a SimpleProgram")
        if not isinstance(self.states, tuple) or not all(
            isinstance(state, State) for state in self.states
        ):
            raise TypeError("Episode.states must be a tuple of States")
        if not self.states:
            raise ValueError("Episode must contain at least its initial State")
        if any(
            later.time != earlier.time + 1
            for earlier, later in zip(self.states, self.states[1:])
        ):
            raise ValueError("Episode States must have consecutive explicit times")

    def to_array(self) -> np.ndarray:
        """Stack the spatial slices along a leading time axis."""

        array = np.stack([state.as_array() for state in self.states])
        array.setflags(write=False)
        return array


def validate_state(program: SimpleProgram, state: State) -> None:
    """Require exactly the realized support and values admitted by a program."""

    if not isinstance(program, SimpleProgram):
        raise TypeError("program must be a SimpleProgram")
    if not isinstance(state, State):
        raise TypeError("state must be a State")

    spatial_rank = len(program.space.axes) - 1
    values: Iterable[object]
    if program.space.coordinates is spaces.box_coordinates and state.is_dense:
        array = state.as_array()
        if array.ndim != spatial_rank:
            raise ValueError("dense State rank does not match Space axes")
        if state.shape != array.shape:
            raise ValueError("dense State shape must match values.shape")
        values = (_unwrap(value) for value in array.flat)
    else:
        spatial = tuple(program.space.coordinates(state))
        if any(
            not isinstance(item, tuple) or len(item) != spatial_rank
            for item in spatial
        ):
            raise ValueError("realized coordinates do not match Space axes")
        expected = set(spatial)
        if len(expected) != len(spatial):
            raise ValueError("Space produced duplicate realized coordinates")
        mapping = state.as_mapping()
        actual = set(mapping)
        if actual != expected:
            missing = len(expected - actual)
            extra = len(actual - expected)
            raise ValueError(
                "State must cover the complete realized Space support "
                f"(missing={missing}, extra={extra})"
            )
        values = mapping.values()

    invalid = sum(not alphabets.accepts(program.alphabet, value) for value in values)
    if invalid:
        raise ValueError(f"State values outside Alphabet at {invalid} coordinate(s)")


def step(program: SimpleProgram, state: State) -> State:
    """Construct one complete new State without altering the source State."""

    validate_state(program, state)
    coordinates = tuple(program.space.coordinates(state))
    dense = program.space.coordinates is spaces.box_coordinates and state.is_dense
    cells: list[object] = []
    for spatial in coordinates:
        addresses = neighborhoods.resolve(program.neighborhood, spatial, state)
        observed = tuple(
            spaces.read(program.space, state, address) for address in addresses
        )
        value = program.rule(observed)
        if not alphabets.accepts(program.alphabet, value):
            raise ValueError(f"Rule output at {spatial!r} is outside Alphabet")
        cells.append(_unwrap(value) if dense else value)

    values: np.ndarray | Mapping[Coordinate, object]
    if dense:
        array = state.as_array()
        values = _cell_array(cells, array.shape, dtype=array.dtype)
    else:
        values = dict(zip(coordinates, cells))
    return State(
        time=state.time + 1,
        shape=state.shape,
        values=values,
        relations=state.relations,
    )


def evolve(program: SimpleProgram, initial: State) -> Iterator[State]:
    """Validate immediately, then yield the initial State and lazy successors."""

    validate_state(program, initial)

    def states() -> Iterator[State]:
        state = initial
        while True:
            yield state
            state = step(program, state)

    return states()


def rollout(program: SimpleProgram, initial: State, limit: int) -> Episode:
    """Return the initial State followed by exactly ``limit`` complete successors."""

    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        raise ValueError("rollout limit must be a nonnegative integer")
    states = tuple(islice(evolve(program, initial), limit + 1))
    return Episode(program=program, states=states)


__all__ = ["Episode", "evolve", "rollout", "step", "validate_state"]
